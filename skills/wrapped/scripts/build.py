#!/usr/bin/env python3
"""Build the Claude Wrapped story from summary.json and copy.json.

  python3 build.py --dir OUT [--png] [--reel] [--safe]

Writes OUT/wrapped.html, a self-contained page that needs no network.
--png  saves the share set (the best 10 cards) as 1080x1920 PNGs in OUT/cards/ (needs Chrome, Chromium or Edge).
--all  also saves every card in OUT/cards-all/.  --clean-words shows swear words as f***.
--carousel also saves 1080x1440 (3:4) cards in OUT/cards-3x4/, laid out for Instagram carousel posts.
--reel joins the PNGs into OUT/wrapped-reel.mp4 (needs ffmpeg).
--safe hides project names and prompt text in the PNGs and the reel.
Standard library only.
"""
import argparse, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading

REEL_MAX = 58.0   # seconds. Instagram Reels and Stories cap at 60 s
REEL_PER_CARD = 3.0   # seconds per card, fades overlap, so 10 cards play for about 26 s

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "template.html"


def find_chrome():
    c = [os.environ.get("CHROME_PATH", ""),
         "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
         "/Applications/Chromium.app/Contents/MacOS/Chromium",
         "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
         "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
         r"C:\Program Files\Google\Chrome\Application\chrome.exe",
         r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
         r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
    c += [shutil.which(n) or "" for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge")]
    return next((p for p in c if p and pathlib.Path(p).exists()), None)


NUM_RE = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def _numbers(o, acc):
    if isinstance(o, bool):
        return
    if isinstance(o, (int, float)):
        acc.add(float(o))
    elif isinstance(o, dict):
        for v in o.values():
            _numbers(v, acc)
    elif isinstance(o, (list, tuple)):
        for v in o:
            _numbers(v, acc)


def check_copy(summary, copy):
    """Return the numbers in copy.json lines that no number in summary.json explains.

    A copy number matches when a summary number rounds to it, is the same in thousands or millions,
    or is a share of the totals (percentages). Numbers under 100 and years are skipped: the writer may spell them out.
    """
    have = set()
    _numbers(summary, have)
    base = set(have)
    for h in base:
        have.update((round(h), round(h, 1), round(h / 1000, 1), round(h / 1e6, 1), round(h / 1e9, 1), round(h / 24, 1)))
    models = [m[1] for m in ((summary.get("code") or {}).get("models") or []) if len(m) > 1]
    tot = sum(models) or 1
    have.update(round(m / tot * 100) for m in models)
    t = (summary.get("totals") or {})
    words = (summary.get("words") or {})
    have.add(float(sum((words.get("laughs") or {}).values())))
    have.add(float(sum((words.get("swears") or {}).values())))
    have.add(float(sum((words.get("politeness") or {}).values())))
    lines = []

    def walk(o, path):
        if isinstance(o, str):
            lines.append((path, o))
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(v, path + "." + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, "%s[%d]" % (path, i))
    walk(copy, "copy")
    bad = []
    for path, text in lines:
        for m in NUM_RE.finditer(text):
            raw = m.group(0).rstrip(",")
            try:
                v = float(raw.replace(",", ""))
            except ValueError:
                continue
            if v < 100 or 1990 <= v <= 2100 and "," not in raw:
                continue
            tol = max(0.5, v * 0.005)
            if not any(abs(h - v) <= tol for h in have):
                bad.append((path, raw))
    return bad


def render_html(out):
    """Return the self-contained story HTML for the summary.json and copy.json in OUT."""
    out = pathlib.Path(out)
    summary = json.loads((out / "summary.json").read_text())
    copy_p = out / "copy.json"
    copy = json.loads(copy_p.read_text()) if copy_p.exists() else {}
    if not copy:
        print("note: no copy.json, so personality, twin, book, lies and letter cards are skipped", file=sys.stderr)
    else:
        bad = check_copy(summary, copy)
        if bad:
            print("WARNING: %d number(s) in copy.json do not match summary.json. The copy may have been written for older data:" % len(bad), file=sys.stderr)
            for path, raw in bad:
                print("  %s: %s" % (path, raw), file=sys.stderr)
            print("Rewrite those lines from the current summary.json, then build again.", file=sys.stderr)
    import base64, mimetypes
    for pr in ((summary.get("git") or {}).get("projects") or []):   # inline project art so wrapped.html is one self-contained file
        art = pr.get("art")
        if art and not str(art).startswith("data:") and (out / art).is_file():
            mt = mimetypes.guess_type(str(out / art))[0] or "image/jpeg"
            pr["art"] = f"data:{mt};base64," + base64.b64encode((out / art).read_bytes()).decode()
    dump = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE.read_text().replace("__SUMMARY__", dump(summary)).replace("__COPY__", dump(copy))


def shoot(chrome, page, idx, fmt, safe, dest, prof, clean_words=False):
    """Screenshot one card. fmt is '9x16' or '3x4'. Returns True when the PNG exists."""
    size = "1080,1440" if fmt == "3x4" else "1080,1920"
    url = page.as_uri() + "?card=%d" % idx + ("&safe=1" if safe else "") + ("&clean=1" if clean_words else "") + ("&fmt=3x4" if fmt == "3x4" else "")
    try:
        subprocess.run([chrome, "--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--no-first-run", "--disable-extensions", "--user-data-dir=" + prof,
                        "--window-size=" + size, "--virtual-time-budget=3000", "--screenshot=" + str(dest), url],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except subprocess.TimeoutExpired:
        return False
    return pathlib.Path(dest).exists()


def count_cards(chrome, page, safe, prof, clean_words=False):
    """Ask the page how many cards it has and which ones are the share set (it writes data-n and data-share on <body>)."""
    url = page.as_uri() + "?card=0" + ("&safe=1" if safe else "") + ("&clean=1" if clean_words else "")
    try:
        r = subprocess.run([chrome, "--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-first-run",
                            "--user-data-dir=" + prof, "--window-size=1080,1920", "--virtual-time-budget=2500", "--dump-dom", url],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
        dom = r.stdout.decode("utf-8", "replace")
        m = re.search(r'data-n="(\d+)"', dom)
        sh = re.search(r'data-share="([\d,]*)"', dom)
        n = int(m.group(1)) if m else None
        share = [int(x) for x in sh.group(1).split(",") if x] if sh else None
        return n, share
    except Exception:
        return None, None


def render_cards(chrome, page, folder, fmt, safe, max_cards, tag, which="share", clean_words=False):
    import concurrent.futures
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    profs = []

    def mkprof():
        d = tempfile.mkdtemp(prefix="wrapped-chrome-")
        profs.append(d)
        return d
    total, share = count_cards(chrome, page, safe, mkprof(), clean_words)
    if not total:
        sys.exit("Could not read the card count from the page. Open wrapped.html and check it loads.")
    idxs = list(range(total)) if which == "all" or not share else share
    idxs = idxs[:max_cards]
    n = len(idxs)
    done = [0]
    lock = threading.Lock()

    def one(i):
        f = folder / ("card-%02d.png" % (i + 1))
        ok = shoot(chrome, page, idxs[i], fmt, safe, f, mkprof(), clean_words)
        if not ok:
            ok = shoot(chrome, page, idxs[i], fmt, safe, f, mkprof(), clean_words)    # one retry
        with lock:
            if ok:
                done[0] += 1
                print("%s %d" % (tag, done[0]), flush=True)
        return ok
    workers = max(1, min(4, (os.cpu_count() or 2)))
    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, range(n)))
    for d in profs:
        shutil.rmtree(d, ignore_errors=True)
    if not all(res):
        sys.exit("Chrome did not write every card (%d of %d). Try again, or screenshot the story by hand." % (sum(res), n))
    return n


def make_reel(cards, out):
    ff = shutil.which("ffmpeg")
    if not ff:
        print("ffmpeg not found, so no reel. The PNGs are ready to post as a carousel.", file=sys.stderr)
        return None
    imgs = sorted(cards.glob("card-*.png"))
    if not imgs:
        return None
    fade = 0.4
    dur = min(REEL_PER_CARD, (REEL_MAX - fade) / len(imgs) + fade)     # keep the reel under the 60 second limit
    cmd = [ff, "-v", "error", "-y"]
    for p in imgs:
        cmd += ["-loop", "1", "-t", "%.3f" % dur, "-i", str(p)]
    fl, last, off = [], "0:v", 0.0
    for k in range(1, len(imgs)):
        off += dur - fade
        fl.append("[%s][%d:v]xfade=transition=fade:duration=%s:offset=%.2f[x%d]" % (last, k, fade, off, k))
        last = "x%d" % k
    filt = ";".join(fl) + (";[%s]format=yuv420p[v]" % last if fl else "[0:v]format=yuv420p[v]")
    reel = out / "wrapped-reel.mp4"
    r = subprocess.run(cmd + ["-filter_complex", filt, "-map", "[v]", "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                              "-crf", "18", "-movflags", "+faststart", str(reel)])
    if r.returncode != 0:
        print("ffmpeg failed, so no reel. The PNGs are still fine.", file=sys.stderr)
        reel.unlink(missing_ok=True)
        return None
    return reel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="folder holding summary.json (and copy.json)")
    ap.add_argument("--png", action="store_true", help="save every card as a 1080x1920 PNG in cards/")
    ap.add_argument("--carousel", action="store_true", help="also save 1080x1440 (3:4) cards in cards-3x4/ for Instagram carousel posts")
    ap.add_argument("--reel", action="store_true", help="join the share set into wrapped-reel.mp4 (about 26 s)")
    ap.add_argument("--all", action="store_true", help="also export every card into cards-all/ (and cards-all-3x4/ with --carousel)")
    ap.add_argument("--only-all", action="store_true", help="export only the every-card folders, skip the share set and the reel")
    ap.add_argument("--clean-words", action="store_true", help="show swear words as f*** on the cards (default: as typed)")
    ap.add_argument("--safe", action="store_true")
    ap.add_argument("--max-cards", type=int, default=30)
    ap.add_argument("--clean", action="store_true", help="after building, delete summary.json, copy.json and art/, keeping only the finished story, cards and reel")
    a = ap.parse_args()
    out = pathlib.Path(a.dir).expanduser().resolve()
    if not (out / "summary.json").is_file():
        sys.exit("No summary.json in %s. Run extract.py first." % out)
    try:
        html = render_html(out)
    except (ValueError, OSError) as ex:
        sys.exit("Could not read summary.json or copy.json: %s" % ex)
    for flag, name in ((a.safe, "wrapped-cards-safe"), (a.clean_words, "wrapped-cards-clean")):
        if flag:
            html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="%s" content="1">' % name, 1)
    page = out / "wrapped.html"
    page.write_text(html, encoding="utf-8")
    print("story: %s" % page)
    if not (a.png or a.reel or a.carousel or a.all or a.only_all):
        return clean(out, a.clean)
    chrome = find_chrome()
    if not chrome:
        sys.exit("No Chrome, Chromium or Edge found. Open wrapped.html and screenshot the cards instead, or set CHROME_PATH.")
    cards = out / "cards"
    cw = a.clean_words
    if not a.only_all:
        n = render_cards(chrome, page, cards, "9x16", a.safe, a.max_cards, "card", "share", cw)
        print("cards: %d PNGs in %s" % (n, cards), flush=True)
        if a.carousel:
            n2 = render_cards(chrome, page, out / "cards-3x4", "3x4", a.safe, a.max_cards, "card34", "share", cw)
            print("cards-3x4: %d PNGs in %s" % (n2, out / "cards-3x4"), flush=True)
        if a.reel:
            reel = make_reel(cards, out)
            if reel:
                print("reel: %s (silent, add a sound in the app you post from)" % reel, flush=True)
    if a.all or a.only_all:
        n3 = render_cards(chrome, page, out / "cards-all", "9x16", a.safe, 60, "cardall", "all", cw)
        print("cards-all: %d PNGs in %s" % (n3, out / "cards-all"), flush=True)
        if a.carousel:
            n4 = render_cards(chrome, page, out / "cards-all-3x4", "3x4", a.safe, 60, "cardall34", "all", cw)
            print("cards-all-3x4: %d PNGs in %s" % (n4, out / "cards-all-3x4"), flush=True)
    clean(out, a.clean)


def clean(out, on):
    if not on:
        return
    for f in ("summary.json", "copy.json"):
        (out / f).unlink(missing_ok=True)
    shutil.rmtree(out / "art", ignore_errors=True)
    print("cleaned: deleted summary.json, copy.json and art/. Kept wrapped.html, cards/ and the reel.")


if __name__ == "__main__":
    main()
