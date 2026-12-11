#!/usr/bin/env python3
"""Zero-step Claude Wrapped: open the browser first, read the history while the user watches.

  python3 serve.py [--year 2026] [--out ~/claude-wrapped] [--export auto|PATH|none] [--git --git-roots DIR ...] [--safe]

What happens:
  1. Starts a tiny web server on 127.0.0.1 (random port) and opens the default browser on a loading screen.
  2. Runs extract.py in a thread. The page polls /progress every 300 ms for files read, prompts found, hours counted.
  3. When OUT/summary.json exists the server prints "summary ready: PATH". Claude reads it and writes OUT/copy.json.
     The page shows "Claude is reading your year..." while it waits (up to --copy-timeout seconds, then it shows the story without copy cards).
  4. Builds the story, the page moves to /story, and build.py --png --reel runs in the background.
     /cards/card-NN.png, /cards.zip and /wrapped-reel.mp4 are served for sharing.
  5. Keeps summary.json and copy.json while the page is open, so the share sheet's "Hide names" can rebuild safe cards.
     On exit it deletes summary.json, copy.json and art/ (keeps wrapped.html, cards/, cards-3x4/ and the reel).
     It stops itself 10 minutes after the last request, or shortly after the page sends /done.

Privacy: standard library only, no network calls. The server listens on 127.0.0.1 only and checks the Host header.
The page's Content-Security-Policy allows connections to this one 127.0.0.1 origin and nothing else.
A dropped claude.ai zip is written to a temp folder, read by extract.py, and deleted straight after.
"""
import argparse
import collections
import datetime as dt
import http.server
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "template.html"
sys.path.insert(0, str(HERE))
import build  # noqa: E402  (same folder, standard library only)


def say(msg):
    print(msg, flush=True)


class App:
    def __init__(self, a):
        self.a = a
        self.out = pathlib.Path(a.out).expanduser().resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        self.prog_file = self.out / ".progress.json"
        self.lock = threading.Lock()
        self.phase = "extract"      # extract | copy | build | ready | error
        self.error = None
        self.upload_msg = ""
        self.pending_export = None
        self.extract_proc = None
        self.build_proc = None
        self.last_req = time.time()
        self.done_at = None
        self.stop = threading.Event()
        self.origin = ""
        self.story_html = None
        self.loading_html = None
        self.cards = {"ready": False, "finished": False, "n": 0, "done": 0, "reel": False, "failed": False, "safe": bool(a.safe), "clean": bool(a.clean_words), "carousel": False,
                      "all_ready": False, "all_carousel": False, "all_n": 0, "all_finished": False}
        self.cards_lock = threading.Lock()
        self.summary_count = 0

    # ---------------------------------------------------------------- pages
    def page(self, mode, summary="{}", copy="{}"):
        html = TEMPLATE.read_text().replace("__SUMMARY__", summary).replace("__COPY__", copy)
        html = html.replace("connect-src 'none'", "connect-src " + self.origin, 1)
        return html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="wrapped-mode" content="%s">' % mode, 1)

    def progress(self):
        d = {"stage": "starting", "files_done": 0, "files_total": 0, "prompts": 0, "hours": 0}
        try:
            d.update(json.loads(self.prog_file.read_text()))
        except Exception:
            pass
        d["phase"] = self.phase
        d["error"] = self.error
        d["upload_msg"] = self.upload_msg
        d["cards"] = dict(self.cards)
        return d

    # ---------------------------------------------------------------- pipeline
    def run(self):
        try:
            self.pipeline()
        except Exception as ex:  # never leave the page spinning
            self.phase, self.error = "error", "%s: %s" % (type(ex).__name__, ex)
            say("error: " + self.error)

    def pipeline(self):
        a, out = self.a, self.out
        for f in ("summary.json", "copy.json"):          # never pick up a stale file from an earlier run
            (out / f).unlink(missing_ok=True)
        export = None if a.export == "none" else a.export
        while True:
            self.phase = "extract"
            r = self.run_extract(export)
            if r == "restart":
                export = self.pending_export
                self.pending_export = None
                continue
            if r != "ok":
                return
            self.summary_count += 1
            say("summary ready: %s" % (out / "summary.json") if self.summary_count == 1 else
                "summary updated with chats, read it again: %s" % (out / "summary.json"))
            self.phase = "copy"
            r = self.wait_copy()
            if r == "restart":
                export = self.pending_export
                self.pending_export = None
                (out / "copy.json").unlink(missing_ok=True)
                continue
            break
        if self.stop.is_set():
            return
        self.build_story()

    def run_extract(self, export):
        a = self.a
        cmd = [sys.executable, "-u", str(HERE / "extract.py"), "--year", str(a.year), "--out", str(self.out),
               "--progress", str(self.prog_file)]
        if export:
            cmd += ["--export", export]
        if a.git:
            cmd += ["--git"]
            if a.git_roots:
                cmd += ["--git-roots"] + a.git_roots
        if a.safe:
            cmd += ["--safe"]
        if a.tz:
            cmd += ["--tz", a.tz]
        tail = collections.deque(maxlen=12)
        tmp_export = export if export and export.startswith(tempfile.gettempdir()) and "wrapped-upload-" in export else None
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            self.extract_proc = p
            for line in p.stdout:
                tail.append(line.rstrip())
                if self.pending_export and p.poll() is None:
                    p.kill()
            p.wait()
        finally:
            self.extract_proc = None
            if tmp_export:
                shutil.rmtree(os.path.dirname(tmp_export), ignore_errors=True)
        if self.stop.is_set():
            return "stopped"
        if self.pending_export:
            return "restart"
        if p.returncode != 0 or not (self.out / "summary.json").exists():
            self.phase = "error"
            self.error = "extract.py failed: " + (" | ".join(list(tail)[-3:]) or "no output")
            say("error: " + self.error)
            return "fail"
        return "ok"

    def read_copy(self):
        cp = self.out / "copy.json"
        try:
            if time.time() - cp.stat().st_mtime < 0.5:     # still being written
                return None
            d = json.loads(cp.read_text())
            return d if isinstance(d, dict) and d else None
        except Exception:
            return None

    def wait_copy(self):
        t0 = time.time()
        while not self.stop.is_set():
            if self.pending_export:
                return "restart"
            if self.read_copy() is not None:
                say("copy.json found")
                try:
                    bad = build.check_copy(json.loads((self.out / "summary.json").read_text()), self.read_copy() or {})
                    if bad:
                        say("WARNING: copy.json has numbers that do not match summary.json (written for older data?): " +
                            ", ".join("%s=%s" % b for b in bad[:12]))
                except Exception:
                    pass
                return "ok"
            if time.time() - t0 > self.a.copy_timeout:
                say("copy.json did not arrive within %ds, showing the story without the copy cards" % self.a.copy_timeout)
                return "timeout"
            time.sleep(0.3)
        return "stopped"

    def build_story(self):
        out = self.out
        self.phase = "build"
        shutil.rmtree(out / "cards", ignore_errors=True)
        (out / "wrapped-reel.mp4").unlink(missing_ok=True)
        html = build.render_html(out)
        (out / "wrapped.html").write_text(html)
        # served copy: same page, flagged so the share sheet talks to this server
        m = re.search(r'<script id="summary" type="application/json">(.*?)</script>\s*<script id="copy" type="application/json">(.*?)</script>', html, re.S)
        self.story_html = self.page("served", m.group(1), m.group(2))
        say("story ready: %s/story" % self.origin)
        self.phase = "ready"
        self.make_cards()

    def run_build(self, extra, safe, clean_words):
        cmd = [sys.executable, "-u", str(HERE / "build.py"), "--dir", str(self.out)] + extra
        if safe:
            cmd += ["--safe"]
        if clean_words:
            cmd += ["--clean-words"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        self.build_proc = p
        tail = collections.deque(maxlen=6)
        for line in p.stdout:
            line = line.strip()
            tail.append(line)
            c = self.cards
            mm = re.match(r"card (\d+)$", line)
            if mm:
                c["done"] = int(mm.group(1))
            mm = re.match(r"cards: (\d+) PNGs", line)
            if mm:
                c["n"] = c["done"] = int(mm.group(1))
                c["ready"] = True
                say("cards ready: %s" % mm.group(1))
            if re.match(r"cards-3x4: (\d+) PNGs", line):
                c["carousel"] = True
                say("carousel cards ready")
            mm = re.match(r"cards-all: (\d+) PNGs", line)
            if mm:
                c["all_n"] = int(mm.group(1))
                c["all_ready"] = True
                say("all cards ready: %s" % mm.group(1))
            if re.match(r"cards-all-3x4: (\d+) PNGs", line):
                c["all_carousel"] = True
        p.wait()
        self.build_proc = None
        return p.returncode, list(tail)

    def make_cards(self, safe=None, clean_words=None):
        """Build the best-10 PNGs (9:16 and 3:4), the reel, then every card. Also used to rebuild with names hidden or words cleaned."""
        out = self.out
        safe = self.a.safe if safe is None else safe
        cw = self.a.clean_words if clean_words is None else clean_words
        with self.cards_lock:
            self.cards.update({"ready": False, "finished": False, "n": 0, "done": 0, "reel": False, "failed": False,
                               "safe": bool(safe), "clean": bool(cw), "carousel": False, "all_ready": False,
                               "all_carousel": False, "all_n": 0, "all_finished": False})
            (out / "wrapped-reel.mp4").unlink(missing_ok=True)
            rc, tail = self.run_build(["--png", "--carousel", "--reel"], safe, cw)
            self.cards["reel"] = (out / "wrapped-reel.mp4").exists()
            if not self.cards["ready"]:
                self.cards["failed"] = True
                say("cards not made: " + " | ".join(tail))
            elif self.cards["reel"]:
                say("reel ready")
            self.cards["finished"] = True
            if self.cards["ready"] and not self.stop.is_set():
                self.run_build(["--only-all", "--carousel"], safe, cw)
            self.cards["all_finished"] = True
        # summary.json and copy.json stay until the server stops, so "Hide names" can rebuild the cards safely

    def rebuild(self, safe, clean_words=False):
        if self.phase != "ready" or not self.cards.get("all_finished"):
            return False
        if not (self.out / "summary.json").exists():
            return False
        self.cards.update({"finished": False, "all_finished": False, "ready": False, "safe": bool(safe), "clean": bool(clean_words), "done": 0})
        threading.Thread(target=self.make_cards, args=(safe, clean_words), daemon=True).start()
        return True

    def clean(self):
        if self.a.keep:
            return
        for f in ("summary.json", "copy.json", ".progress.json"):
            (self.out / f).unlink(missing_ok=True)
        shutil.rmtree(self.out / "art", ignore_errors=True)
        say("cleaned: deleted summary.json, copy.json and art/. Kept wrapped.html, cards/, cards-3x4/ and the reel in %s" % self.out)

    # ---------------------------------------------------------------- upload
    def take_upload(self, rfile, length):
        if self.phase not in ("extract", "copy"):
            return False, "too late"
        d = tempfile.mkdtemp(prefix="wrapped-upload-")
        path = os.path.join(d, "claude-ai-export.zip")
        left = length
        with open(path, "wb") as fh:
            while left > 0:
                b = rfile.read(min(1 << 20, left))
                if not b:
                    break
                fh.write(b)
                left -= len(b)
        if left > 0 or not zipfile.is_zipfile(path):
            shutil.rmtree(d, ignore_errors=True)
            return False, "not a zip"
        self.pending_export = path
        self.upload_msg = ""
        say("claude.ai export received, reading chats")
        proc = self.extract_proc
        if proc and proc.poll() is None:
            proc.kill()
        return True, "ok"


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):   # a closed tab or a cancelled download is not an error
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def make_handler(app):
    class H(http.server.BaseHTTPRequestHandler):
        server_version = "Wrapped"
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _ok_host(self):
            h = (self.headers.get("Host") or "").lower()
            return h in (app.origin[7:], "localhost:" + app.origin.rsplit(":", 1)[1])

        def _send(self, code, body=b"", ctype="text/html; charset=utf-8", extra=None):
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _redirect(self, to):
            self._send(302, b"", extra={"Location": to})

        def _file(self, path, ctype, name=None):
            try:
                size = os.path.getsize(path)
                fh = open(path, "rb")
            except OSError:
                return self._send(404, "not found", "text/plain")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            if name:
                self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
            self.end_headers()
            with fh:
                shutil.copyfileobj(fh, self.wfile)

        def do_GET(self):
            app.last_req = time.time()
            app.done_at = None
            if not self._ok_host():
                return self._send(403, "forbidden", "text/plain")
            path = self.path.split("?")[0]
            if path == "/":
                return self._redirect("/story") if app.phase == "ready" else self._send(200, app.loading_html)
            if path == "/story":
                return self._send(200, app.story_html) if app.story_html else self._redirect("/")
            if path == "/progress":
                return self._send(200, json.dumps(app.progress()), "application/json")
            if app.phase != "ready":
                return self._send(404, "not ready", "text/plain")
            m = re.fullmatch(r"/(cards|cards-3x4|cards-all|cards-all-3x4)/(card-\d\d\.png)", path)
            if m:
                ok = {"cards": app.cards["ready"], "cards-3x4": app.cards["carousel"], "cards-all": app.cards["all_ready"],
                      "cards-all-3x4": app.cards["all_carousel"]}[m.group(1)]
                return self._file(app.out / m.group(1) / m.group(2), "image/png") if ok else self._send(404, "not ready", "text/plain")
            if path == "/cards.zip" and app.cards["ready"]:
                q = self.path.partition("?")[2]
                folder = ("cards-all" if "set=all" in q else "cards") + ("-3x4" if "fmt=3x4" in q else "")
                tag = ("all-" if "set=all" in q else "") + ("3x4-" if "fmt=3x4" in q else "")
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
                    for p in sorted((app.out / folder).glob("card-*.png")):
                        z.write(p, "claude-wrapped-" + tag + p.name[5:])
                return self._send(200, buf.getvalue(), "application/zip",
                                  {"Content-Disposition": 'attachment; filename="claude-wrapped-%scards.zip"' % tag})
            if path == "/wrapped-reel.mp4" and app.cards["reel"]:
                return self._file(app.out / "wrapped-reel.mp4", "video/mp4", "claude-wrapped-reel.mp4")
            return self._send(404, "not found", "text/plain")

        def do_POST(self):
            app.last_req = time.time()
            if not self._ok_host():
                return self._send(403, "forbidden", "text/plain")
            path = self.path.split("?")[0]
            if path == "/done":                       # sendBeacon cannot set custom headers
                app.done_at = time.time()
                return self._send(204)
            if self.headers.get("X-Wrapped") != "1":
                return self._send(403, "forbidden", "text/plain")
            if path == "/rebuild":
                q = self.path.partition("?")[2]
                ok = app.rebuild("safe=1" in q, "clean=1" in q)
                return self._send(200 if ok else 409, json.dumps({"ok": ok}), "application/json")
            if path == "/upload":
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if n <= 0 or n > 8 << 30:
                    return self._send(400, '{"ok":false}', "application/json")
                ok, why = app.take_upload(self.rfile, n)
                if not ok:
                    app.upload_msg = "That zip could not be used (%s)." % why
                return self._send(200 if ok else 400, json.dumps({"ok": ok, "why": why}), "application/json")
            return self._send(404, "not found", "text/plain")

        do_HEAD = do_GET

    return H


def main():
    ap = argparse.ArgumentParser(description="Open Claude Wrapped in the browser and build it live.")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--out", default="~/claude-wrapped")
    ap.add_argument("--export", default="auto", help="claude.ai zip, 'auto' (newest ~/Downloads/data-*.zip, default) or 'none'")
    ap.add_argument("--git", action="store_true")
    ap.add_argument("--git-roots", nargs="*", default=None)
    ap.add_argument("--safe", action="store_true")
    ap.add_argument("--clean-words", action="store_true", help="show swear words as f*** on the cards (also a toggle in the share sheet)")
    ap.add_argument("--tz")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser (for tests)")
    ap.add_argument("--copy-timeout", type=int, default=180, help="seconds to wait for copy.json before showing the story without it")
    ap.add_argument("--idle", type=int, default=600, help="seconds after the last request before the server stops")
    ap.add_argument("--keep", action="store_true", help="keep summary.json, copy.json and art/ at the end")
    a = ap.parse_args()

    app = App(a)
    srv = Server(("127.0.0.1", 0), make_handler(app))
    app.origin = "http://127.0.0.1:%d" % srv.server_address[1]
    app.loading_html = app.page("loading")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    say("wrapped: %s" % app.origin)
    say("out: %s" % app.out)
    worker = threading.Thread(target=app.run, daemon=True)
    worker.start()
    if not a.no_open:
        webbrowser.open(app.origin + "/")
    try:
        while True:
            time.sleep(0.5)
            now = time.time()
            if now - app.last_req > a.idle:
                say("no requests for %ds, stopping" % a.idle)
                break
            if app.done_at and now - app.done_at > 20:
                say("page closed, stopping")
                break
            if app.phase == "error" and now - app.last_req > 60:
                break
    except KeyboardInterrupt:
        app.stop.set()
    bp = app.build_proc
    if bp and bp.poll() is None and not app.stop.is_set():     # let the cards finish if the tab closed early
        try:
            bp.wait(timeout=240)
        except subprocess.TimeoutExpired:
            pass
    app.stop.set()
    for p in (app.extract_proc, app.build_proc):
        if p and p.poll() is None:
            p.kill()
    worker.join(timeout=5)
    srv.shutdown()
    app.clean()
    say("server stopped")


if __name__ == "__main__":
    main()
