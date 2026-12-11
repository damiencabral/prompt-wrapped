#!/usr/bin/env python3
"""Claude Wrapped extractor.

Reads local Claude history (Claude Code, Cowork, optional claude.ai export,
optional git) and writes summary.json. Local only: nothing is uploaded and
prompt text is never printed.

Usage:
  python3 extract.py --year 2026 --out DIR [--export PATH] [--git]
                     [--git-roots DIR ...] [--safe] [--tz Area/City]

Python 3.9+, standard library only.
"""
import argparse
import calendar
import collections
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from array import array

GAP_CAP = 300  # seconds
W_IN = [0.1, 0.2, 0.3]
W_CACHE = [0.001, 0.005, 0.025]
E_WH = [0.15, 0.4, 1.0]
LITRES = [1.1, 3, 5]
CO2 = [0.125, 0.4, 0.7]
# Impact methods. Sources in references/impact-methods.md.
GOOGLE_WH = 0.24    # Wh per median Gemini Apps text prompt, full serving stack (Google, Aug 2025, arXiv 2508.15734)
GOOGLE_ML = 0.26    # mL on-site water per median prompt (same paper)
WUE_ONSITE = 0.55   # L/kWh, U.S. average on-site WUE (Li et al. 2025, arXiv 2304.03271v5, Table 1)
PUE = 1.17          # U.S. average PUE (same table)
EWIF = 3.14         # L/kWh consumed making U.S. electricity (same paper, citing WRI 2020)
KETTLE_KWH = 0.1    # one 1 L kettle boil: 4.186 kJ/kg/K x 80 K = 0.093 kWh, plus losses

STOP = set("""
a about above after again against all also am an and any are aren't as at be because been before being below between
both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from
further get got had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him himself
his how how's i i'd i'll i'm i've if in into is isn't it it's its itself just let's like me more most mustn't my
myself no nor not of off on once only or other ought our ours ourselves out over own same shan't she she'd she'll
she's should shouldn't so some such than that that's the their theirs them themselves then there there's these they
they'd they'll they're they've this those through to too under until up very was wasn't we we'd we'll we're we've
were weren't what what's when when's where where's which while who who's whom why why's will with won't would
wouldn't you you'd you'll you're you've your yours yourself yourselves
yeah yep yes ok okay oh um uh hmm also now one two want need make use using used going gonna gotta really
actually maybe still even way thing things something anything lot much many let lets put see look say
http https www com org net html
""".split())
LAUGH_RE = {
    "lol": re.compile(r"\blol+\b"),
    "lmao": re.compile(r"\blmao+\b"),
    "haha": re.compile(r"\bh(?:a+h)+a*\b"),
    "lmfao": re.compile(r"\blmfao+\b"),
    "rofl": re.compile(r"\brofl+\b"),
    "hehe": re.compile(r"\bhe(?:he)+h?\b"),
}
SWEARS = ["fuck", "fucking", "fkn", "shit", "damn", "crap", "wtf", "bloody", "bitch", "ass"]
POLITE_RE = {
    "please": re.compile(r"\bplease\b"),
    "thanks": re.compile(r"\bthanks\b"),
    "thank you": re.compile(r"\bthank you\b"),
    "cheers": re.compile(r"\bcheers\b"),
    "ty": re.compile(r"\bty\b"),
}
CORR_RE = {
    "no": re.compile(r"^\W*no\b"),
    "again": re.compile(r"\bagain\b"),
    "shorter": re.compile(r"\bshorter\b"),
    "wrong": re.compile(r"\bwrong\b"),
    "undo": re.compile(r"\bundo\b"),
    "stop": re.compile(r"\bstop\b"),
}
WORD_RE = re.compile(r"[a-z]+(?:'[a-z]+)*")
URL_RE = re.compile(r"https?://\S+|www\.\S+")
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
PAIRTAG_RE = re.compile(r"<([A-Za-z]+[_-][A-Za-z_-]*)(?:\s[^>]*)?>.*?</\1>", re.S)
ANYTAG_RE = re.compile(r"</?[A-Za-z][^>]{0,200}>")
TS_RE = re.compile(r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?")

LANG = {
    "py": "Python", "pyw": "Python", "js": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript", "jsx": "JavaScript",
    "ts": "TypeScript", "tsx": "TypeScript", "html": "HTML", "htm": "HTML", "css": "CSS", "scss": "CSS", "sass": "CSS",
    "less": "CSS", "liquid": "Liquid", "md": "Markdown", "mdx": "Markdown", "json": "JSON", "yml": "YAML", "yaml": "YAML",
    "toml": "TOML", "sh": "Shell", "bash": "Shell", "zsh": "Shell", "ps1": "PowerShell", "bat": "Batch", "rs": "Rust",
    "go": "Go", "java": "Java", "kt": "Kotlin", "swift": "Swift", "c": "C", "h": "C", "cpp": "C++", "cc": "C++",
    "hpp": "C++", "cs": "C#", "rb": "Ruby", "php": "PHP", "sql": "SQL", "lua": "Lua", "vue": "Vue", "svelte": "Svelte",
    "dart": "Dart", "r": "R", "scala": "Scala", "ex": "Elixir", "exs": "Elixir", "zig": "Zig", "m": "Objective-C",
    "mm": "Objective-C", "csv": "CSV", "xml": "XML", "txt": "Text", "ipynb": "Jupyter", "glsl": "GLSL", "tf": "Terraform",
    "svg": "SVG", "astro": "Astro", "jl": "Julia", "hs": "Haskell", "ino": "Arduino", "gd": "GDScript",
}
GIT_LANG_SKIP = {"Markdown", "Text", "JSON", "CSV", "XML", "SVG", "YAML", "TOML"}
SKIP_DIRS = {"library", "node_modules", ".trash", "appdata", ".cache", "venv", ".venv", "venvs", "env", "site-packages",
             "__pycache__", "application data", "applications", "pods", "$recycle.bin", "windows", "program files",
             "program files (x86)", "programdata"}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class Progress:
    """Optional live progress. With --progress FILE it writes
    {stage, files_done, files_total, prompts, hours} to FILE about twice a second.
    Without it every call is a no-op. Hours here are a running estimate; the summary has the final figure."""

    def __init__(self):
        self.path = None
        self.stage = "starting"
        self.files_done = 0
        self.files_total = 0
        self.prompts = 0
        self.secs = 0.0
        self.last_ts = {}
        self.t = 0.0

    def enable(self, path):
        self.path = path
        self.write(True)

    def stamp(self, key, e):
        if self.path is None:
            return
        p = self.last_ts.get(key)
        if p is not None and 0 < e - p <= 300:
            self.secs += e - p
        self.last_ts[key] = e

    def write(self, force=False):
        if self.path is None:
            return
        now = time.time()
        if not force and now - self.t < 0.5:
            return
        self.t = now
        d = {"stage": self.stage, "files_done": self.files_done, "files_total": self.files_total,
             "prompts": self.prompts, "hours": round(self.secs / 3600, 1)}
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(d, fh)
            os.replace(tmp, self.path)
        except Exception:
            pass


PROG = Progress()


# ---------------------------------------------------------------- time
class Clock:
    def __init__(self, tzname):
        self.tz = None
        self.tzname = None
        if tzname:
            try:
                from zoneinfo import ZoneInfo
                self.tz = ZoneInfo(tzname)
                self.tzname = tzname
            except Exception as e:
                log("warning: could not load timezone %s (%s); using system local time" % (tzname, e))
        if not self.tzname:
            self.tzname = system_tz_name()
        self._off = {}
        self._hour = {}

    def offset(self, e):
        k = int(e) // 900
        o = self._off.get(k)
        if o is None:
            if self.tz is not None:
                o = dt.datetime.fromtimestamp(e, self.tz).utcoffset().total_seconds()
            else:
                loc = dt.datetime.fromtimestamp(e)
                o = loc.replace(tzinfo=dt.timezone.utc).timestamp() - e
            self._off[k] = o
        return o

    def parts(self, e):
        """epoch -> (date_str, hour, weekday Mon=0, month 1-12)"""
        le = e + self.offset(e)
        hk = int(le // 3600)
        p = self._hour.get(hk)
        if p is None:
            d = dt.datetime.fromtimestamp(hk * 3600, dt.timezone.utc)
            p = (d.strftime("%Y-%m-%d"), d.hour, d.weekday(), d.month)
            self._hour[hk] = p
        return p

    def year_bounds(self, year):
        """UTC epoch bounds (start, end) of the local year."""
        def at(y):
            naive = calendar.timegm((y, 1, 1, 0, 0, 0))
            e = naive - self.offset(naive)
            return naive - self.offset(e)
        return at(year), at(year + 1)

    def iso(self, e):
        d = dt.datetime.fromtimestamp(e + self.offset(e), dt.timezone.utc)
        o = int(self.offset(e))
        sign = "+" if o >= 0 else "-"
        o = abs(o)
        return d.strftime("%Y-%m-%dT%H:%M:%S") + "%s%02d:%02d" % (sign, o // 3600, (o % 3600) // 60)


def system_tz_name():
    z = os.environ.get("TZ")
    if z:
        return z.lstrip(":")
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except Exception:
        pass
    try:
        return dt.datetime.now().astimezone().tzname() or "local"
    except Exception:
        return "local"


def parse_ts(s):
    """ISO-ish string -> epoch seconds (UTC) or None."""
    m = TS_RE.match(s)
    if not m:
        return None
    y, mo, d, h, mi, se, tz = m.groups()
    try:
        e = calendar.timegm((int(y), int(mo), int(d), int(h), int(mi), int(se)))
    except Exception:
        return None
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        t = tz[1:].replace(":", "")
        e -= sign * (int(t[:2]) * 3600 + int(t[2:4]) * 60)
    return e


def active_seconds(stamps):
    s = sorted(stamps)
    tot = 0.0
    for i in range(1, len(s)):
        g = s[i] - s[i - 1]
        tot += g if g < GAP_CAP else GAP_CAP
    return tot


# ---------------------------------------------------------------- helpers
def top(counter, n=None):
    items = sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))
    if n:
        items = items[:n]
    return [[k, v] for k, v in items]


ADJ = set("""admiring adoring affectionate agitated amazing angry awesome beautiful blissful bold boring brave busy
charming clever compassionate competent condescending confident cool cranky crazy dazzling determined distracted
dreamy eager ecstatic elastic elated elegant eloquent epic exciting fervent festive flamboyant focused friendly frosty
funny gallant gifted goofy gracious great happy hardcore heuristic hopeful hungry infallible inspiring intelligent
interesting jolly jovial keen kind laughing loving lucid magical modest musing mystifying naughty nervous nice nifty
nostalgic objective optimistic peaceful pedantic pensive practical priceless quirky quizzical recursing relaxed
reverent romantic serene sharp silly sleepy stoic strange stupefied suspicious sweet tender thirsty trusting unruffled
upbeat vibrant vigilant vigorous wizardly wonderful xenodochial youthful zealous zen""".split())
SURNAMES = set("""agnesi albattani allen almeida antonelli archimedes ardinghelli aryabhata austin babbage banach banzai
bardeen bartik bassi beaver bell benz bhabha bhaskara black blackburn blackwell bohr booth borg bose bouman boyd
brahmagupta brattain brown buck burnell cannon carson cartwright carver cerf chandrasekhar chaplygin chatelet
chatterjee chebyshev clarke cohen colden cori cray curie curran darwin davinci dewdney dhawan diffie dijkstra
dirac driscoll dubinsky easley edison einstein elbakyan elgamal elion ellis engelbart euclid euler faraday feistel
fermat fermi feynman franklin gagarin galileo galois ganguly gates gauss germain goldberg goldstine goldwasser golick
goodall gould greider grothendieck haibt hamilton haslett hawking heisenberg hellman hermann herschel hertz heyrovsky
hodgkin hofstadter hoover hopper hugle hypatia ishizaka jackson jang jemison jennings jepsen johnson joliot jones
kalam kapitsa kare keldysh keller kepler khayyam khorana kilby kirch knuth kowalevski lalande lamarr lamport leakey
leavitt lederberg lehmann lewin lichterman liskov lovelace lumiere mahavira margulis matsumoto maxwell mayer mccarthy
mcclintock mclaren mclean mcnulty meitner meninsky merkle mestorf mirzakhani montalcini moore morse moser murdock
nash neumann newton nightingale nobel noether northcutt noyce panini pare pascal pasteur payne perlman pike poincare
poitras proskuriakova ptolemy raman ramanujan rhodes ride riemann ritchie robinson roentgen rosalind rubin saha
sammet sanderson satoshi shamir shannon shaw shirley shockley shtern sinoussi snyder solomon spence stallman stonebraker
swanson swartz swirles taussig tesla tharp thompson torvalds tu turing varahamihira vaughan villani visvesvaraya volhard
wescoff wilbur wiles williams williamson wilson wing wozniak wright wu yalow yonath zhukovsky""".split())
# folders that only say where a project lives, not what it is
PARENT_DIRS = ("documents", "desktop", "downloads", "code", "src", "dev", "developer", "projects", "project", "repos",
               "repo", "git", "github", "work", "workspace", "workspaces", "sites", "source", "coding", "programming")
HASH_RE = re.compile(r"-[0-9a-f]{6,12}$")
WT_NAME_RE = re.compile(r"^[a-z]+-[a-z]+-[a-z]+$")


def looks_random_name(n):
    """Auto-generated worktree names are adjective-adjective-surname, like vigilant-vibrant-wozniak."""
    if not WT_NAME_RE.match(n or ""):
        return False
    a, b, c = n.split("-")
    return a in ADJ and b in ADJ and c in SURNAMES


def slugify_path(p):
    """How Claude Code turns a folder path into its project folder name."""
    return re.sub(r"[^A-Za-z0-9]", "-", p)


def strip_parents(s):
    """Drop leading home and 'Documents-' style words from a lossy folder-name slug."""
    s = re.sub(r"^[A-Za-z]--", "", s)  # windows drive C--
    s = s.lstrip("-")
    m = re.match(r"^(?:Users|home)-[^-]+-*(.*)$", s, re.I)
    if m:
        s = m.group(1)
    for _ in range(3):
        m = re.match(r"^(%s)-+(.+)$" % "|".join(PARENT_DIRS), s, re.I)
        if not m:
            break
        s = m.group(2)
    return s.lstrip("-")


def clean_slug(slug):
    """Project name from a Claude Code folder name when no real path is known."""
    s = slug
    m = re.search(r"-claude-worktrees-(.+)$", s)      # <repo>/.claude/worktrees/<name>
    if m:
        s = s[:m.start()].rstrip("-")
    t = re.search(r"treehouse-(.+?)-[0-9a-f]{6}-\d+-", s)
    if t:
        return t.group(1)
    m = re.match(r"^-?sessions-(.+)$", s)
    if m:                                             # Cowork VM folders: /sessions/<random-name>
        return "Cowork"
    if "scratch-workspaces" in s:
        return "Claude app"
    if re.search(r"no-mistakes-(?:worktrees|repos)", s):
        return "no-mistakes"
    s = strip_parents(s)
    if looks_random_name(s):
        return "Cowork"
    if re.match(r"^(?:Users|home)-[^-]+$", slug.lstrip("-"), re.I) or not s:
        return "home"
    return s


def _git_main_repo(root):
    """If ROOT is a git worktree (its .git is a file), return the main repo folder name, else None."""
    g = os.path.join(root, ".git")
    try:
        if os.path.isfile(g):
            with open(g, "r", encoding="utf-8", errors="replace") as fh:
                line = fh.readline().strip()
            if line.startswith("gitdir:"):
                gd = line[7:].strip().replace("\\", "/")
                m = re.search(r"^(.*)/\.git/worktrees/[^/]+/?$", gd)
                if m:
                    return os.path.basename(m.group(1)) or None
    except Exception:
        pass
    return None


def project_root(cwd, slug):
    """Real project folder: the longest prefix of CWD that Claude Code encodes to SLUG, else None."""
    if not cwd or not slug:
        return None
    p = cwd.replace("\\", "/")
    parts = p.split("/")
    for i in range(len(parts), 0, -1):
        pre = "/".join(parts[:i])
        if pre and slugify_path(pre) == slug:
            return pre
    return None


def normalize_project(cwd, slug, resolve_git=True):
    """One stable project name per repo.

    The Claude Code folder (slug) is the project root. We read the real path from cwd when it sits
    under that root, fold git worktrees, .claude/worktrees/<name>, treehouse and similar folders back
    to the main repo, and map auto-generated three-word names to a parent repo or to 'Cowork'.
    """
    root = project_root(cwd, slug)
    p = (root or "").replace("\\", "/").rstrip("/")
    if p:
        parts = [x for x in p.split("/") if x]
        low = [x.lower() for x in parts]
        for i, x in enumerate(low):
            if x in (".treehouse", "treehouse") and i + 1 < len(parts):
                return HASH_RE.sub("", parts[i + 1]) or clean_slug(slug)
            if x in (".no-mistakes", "no-mistakes") and i + 1 < len(parts) and parts[i + 1:i + 2] and low[i + 1] in ("worktrees", "repos"):
                return "no-mistakes"
            if x == "worktrees" and i >= 2 and low[i - 1] == ".claude":
                return parts[i - 2]
            if x == "worktrees" and i >= 1:
                return parts[i - 1].lstrip(".") or clean_slug(slug)
        if "scratch-workspaces" in p:
            return "Claude app"
        if p.startswith("/sessions/") or looks_random_name(parts[-1]):
            return "Cowork"
        if resolve_git:
            m = _git_main_repo(root)
            if m:
                return m
        base = parts[-1]
        if p == os.path.expanduser("~").replace("\\", "/").rstrip("/"):
            return "home"
        if not base or (base.lower() in PARENT_DIRS and len(parts) <= 3):
            return clean_slug(slug)
        return base
    return clean_slug(slug)


def project_from_cwd(cwd, slug):
    return normalize_project(cwd, slug)


class Namer:
    """Consistent anonymised project names for safe mode."""

    def __init__(self, safe):
        self.safe = safe
        self.map = {}

    def __call__(self, name):
        if name is None or not self.safe:
            return name
        if name not in self.map:
            n = len(self.map)
            label = ""
            n2 = n
            while True:
                label = chr(65 + n2 % 26) + label
                n2 = n2 // 26 - 1
                if n2 < 0:
                    break
            self.map[name] = "Project " + label
        return self.map[name]


# ---------------------------------------------------------------- word stats
class Words:
    def __init__(self):
        self.top = collections.Counter()
        self.laughs = collections.Counter()
        self.swears = collections.Counter()
        self.polite = collections.Counter()
        self.corr = collections.Counter()
        self.lengths = []
        self.absolutely_right = 0
        self.interruptions = 0
        self.one_word = collections.Counter()
        self.again = 0
        self.longest = (0, "")
        self.polite_n = 0       # please/thanks in the latest add() call, read by State for the politest day
        self.swear_n = 0

    def add(self, text):
        """text already stripped of reminders/tags."""
        nw = len(text.split())
        self.lengths.append(nw)
        if nw == 1:
            w = re.sub(r"[^a-z0-9']", "", text.lower())
            if w:
                self.one_word[w] += 1
        if nw > self.longest[0]:
            self.longest = (nw, " ".join(text.split()[:8]))
        if re.search(r"\b(?:again|still|wrong)\b", text.lower()):
            self.again += 1
        pol0, sw0 = sum(self.polite.values()), sum(self.swears.values())
        low = URL_RE.sub(" ", text.lower())
        toks = WORD_RE.findall(low)
        for w in toks:
            if len(w) > 2 and w not in STOP:
                self.top[w] += 1
        for k, r in LAUGH_RE.items():
            n = len(r.findall(low))
            if n:
                self.laughs[k] += n
        sw = collections.Counter(toks)
        for s in SWEARS:
            if sw.get(s):
                self.swears[s] += sw[s]
        for k, r in POLITE_RE.items():
            n = len(r.findall(low))
            if n:
                self.polite[k] += n
        for k, r in CORR_RE.items():
            if r.search(low):
                self.corr[k] += 1
        self.polite_n = sum(self.polite.values()) - pol0
        self.swear_n = sum(self.swears.values()) - sw0

    def out(self):
        L = sorted(self.lengths)
        med = 0
        if L:
            n = len(L)
            med = L[n // 2] if n % 2 else (L[n // 2 - 1] + L[n // 2]) / 2
        return {
            "top": top(self.top, 15),
            "laughs": {k: self.laughs.get(k, 0) for k in LAUGH_RE},
            "swears": dict(top(self.swears)),
            "politeness": {k: self.polite.get(k, 0) for k in POLITE_RE},
            "corrections": {k: self.corr.get(k, 0) for k in CORR_RE},
            "absolutely_right": self.absolutely_right,
            "interruptions": self.interruptions,
            "median_prompt_words": round(med, 1) if med != int(med) else int(med),
            "longest_prompt_words": L[-1] if L else 0,
        }


def prompt_text_from_content(c):
    """Return (text, only_tool_result)."""
    if isinstance(c, str):
        return c, False
    if isinstance(c, list):
        texts = []
        for b in c:
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                texts.append(b["text"])
        return "\n".join(texts), not texts
    return "", True


def strip_for_words(text):
    t = REMINDER_RE.sub(" ", text)
    t = PAIRTAG_RE.sub(" ", t)
    return t.strip()


# ---------------------------------------------------------------- state
class State:
    def __init__(self, year, clock):
        self.year = year
        self.clock = clock
        self.ystart, self.yend = clock.year_bounds(year)
        self.ystr = str(year)
        self.by_hour = [0] * 24
        self.by_wd = [0] * 7
        self.by_month = [0] * 12
        self.by_day = collections.Counter()
        self.day_proj = collections.defaultdict(collections.Counter)
        self.words = Words()
        self.src_prompts = collections.Counter()
        self.proj_prompts = collections.Counter()
        self.first = None  # (epoch, text, source, project)
        self.history_min = None
        self.after_midnight = 0
        self.polite_day = collections.Counter()
        self.swear_hour = [0] * 24
        self.last = None      # (epoch, text)
        self.sid_stamps = collections.defaultdict(lambda: array("d"))

    def note_history(self, e):
        if self.history_min is None or e < self.history_min:
            self.history_min = e

    def add_prompt(self, e, text_clean, source, project, raw_text, sid=None):
        date, hour, wd, mon = self.clock.parts(e)
        self.by_hour[hour] += 1
        self.by_wd[wd] += 1
        self.by_month[mon - 1] += 1
        self.by_day[date] += 1
        if project:
            self.day_proj[date][project] += 1
        if hour < 4:
            self.after_midnight += 1
        self.src_prompts[source] += 1
        self.words.add(text_clean)
        if self.words.polite_n:
            self.polite_day[date] += self.words.polite_n
        if self.words.swear_n:
            self.swear_hour[hour] += self.words.swear_n
        if sid:
            self.sid_stamps[(source, sid)].append(e)
        if len(text_clean.split()) >= 3:
            if self.last is None or e > self.last[0]:
                t = ANYTAG_RE.sub(" ", REMINDER_RE.sub(" ", raw_text))
                self.last = (e, re.sub(r"\s+", " ", t).strip()[:200])
            if self.first is None or e < self.first[0]:
                t = ANYTAG_RE.sub(" ", REMINDER_RE.sub(" ", raw_text))
                t = re.sub(r"\s+", " ", t).strip()[:280]
                self.first = (e, t, source, project)


# ---------------------------------------------------------------- Claude Code / Cowork
def find_code_files():
    roots = []
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    home = os.path.expanduser("~")
    for r in ([os.path.join(env, "projects")] if env else []) + [
            os.path.join(home, ".claude", "projects"), os.path.join(home, ".config", "claude", "projects")]:
        if os.path.isdir(r) and os.path.realpath(r) not in [os.path.realpath(x) for x in roots]:
            roots.append(r)
    files = []
    for r in roots:
        for dirpath, dirnames, filenames in os.walk(r):
            for f in filenames:
                if f.endswith(".jsonl"):
                    files.append(os.path.join(dirpath, f))
    return files, roots


def cowork_bases():
    home = os.path.expanduser("~")
    bases = []
    if sys.platform == "darwin":
        a = os.path.join(home, "Library", "Application Support")
        bases += [os.path.join(a, "Claude"), os.path.join(a, "Claude-3p")]
    elif sys.platform.startswith("win"):
        ap = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        bases += [os.path.join(ap, "Claude"), os.path.join(ap, "Claude-3p")]
        la = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        pk = os.path.join(la, "Packages")
        if os.path.isdir(pk):
            for n in os.listdir(pk):
                if n.startswith("Claude"):
                    bases.append(os.path.join(pk, n, "LocalCache", "Roaming", "Claude"))
    else:
        cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
        bases += [os.path.join(cfg, "Claude"), os.path.join(cfg, "Claude-3p")]
    return [b for b in bases if os.path.isdir(b)]


def find_cowork_files():
    files = []
    for b in cowork_bases():
        root = os.path.join(b, "local-agent-mode-sessions")
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d != "node_modules"]
            norm = dirpath.replace("\\", "/")
            if "/.claude/projects" in norm + "/":
                for f in filenames:
                    if f.endswith(".jsonl"):
                        files.append(os.path.join(dirpath, f))
    return files


def folder_slug(path):
    """Project folder slug: the directory directly under a 'projects' dir."""
    p = path.replace("\\", "/").split("/")
    for i in range(len(p) - 1, -1, -1):
        if p[i] == "projects" and i + 1 < len(p) - 1:
            return p[i + 1]
    return os.path.basename(os.path.dirname(path))


class CodeAgg:
    def __init__(self):
        self.seen = set()
        self.tool_seen = set()
        self.reqs = {}  # key -> [in,out,cw,cr,source,project,model]
        self.stamps = collections.defaultdict(lambda: array("d"))  # (source, project, sid) -> epochs
        self.sessions = collections.defaultdict(set)  # source -> set(sid)
        self.tools = collections.Counter()
        self.mcp = collections.Counter()
        self.skills = collections.Counter()
        self.agent_uses = 0
        self.send_msgs = 0
        self.edited = set()
        self.top_files = collections.Counter()
        self.langs = collections.Counter()
        self.bash = collections.Counter()
        self.sub_files = set()
        self.proj_prompts = collections.Counter()
        self.src_prompts = collections.Counter()
        self.files_read = 0


def process_code(files_by_source, st, agg, namer_cache):
    cache = {}
    ys, ye = st.ystart - 86400, st.yend + 86400
    PROG.files_total = sum(len(fs) for _, fs in files_by_source)
    PROG.stage = "reading"
    for source, files in files_by_source:
        t0 = time.time()
        nfiles = 0
        nbytes = 0
        for f in files:
            nfiles += 1
            PROG.files_done += 1
            PROG.write()
            norm = f.replace("\\", "/")
            file_sub = "/subagents/" in norm
            slug = folder_slug(f)
            try:
                size = os.path.getsize(f)
                fh = open(f, "r", encoding="utf-8", errors="replace")
            except Exception:
                continue
            nbytes += size
            with fh:
                for line in fh:
                    i = line.find('"timestamp":"')
                    if i < 0:
                        continue
                    e = parse_ts(line[i + 13:i + 45])
                    if e is None:
                        continue
                    st.note_history(e)
                    if e < ys or e >= ye:
                        continue
                    if '"type":"user"' not in line and '"type":"assistant"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    typ = d.get("type")
                    if typ not in ("user", "assistant"):
                        continue
                    date = st.clock.parts(e)[0]
                    if date[:4] != st.ystr:
                        continue
                    sid = d.get("sessionId")
                    if sid and not file_sub and not d.get("isSidechain"):
                        agg.sessions[source].add(sid)
                    u = d.get("uuid")
                    if u:
                        try:
                            k = int(u.replace("-", "")[:16], 16)
                        except Exception:
                            k = hash(u)
                        if k in agg.seen:
                            continue
                        agg.seen.add(k)
                    cwd = d.get("cwd")
                    ck = (cwd, slug)
                    proj = cache.get(ck)
                    if proj is None:
                        proj = project_from_cwd(cwd, slug)
                        cache[ck] = proj
                    sub = file_sub or bool(d.get("isSidechain"))
                    if file_sub:
                        agg.sub_files.add(f)
                    msg = d.get("message")
                    if not isinstance(msg, dict):
                        msg = {}
                    if not sub:
                        agg.stamps[(source, proj, sid or "")].append(e)
                        PROG.stamp((source, sid or f), e)
                    content = msg.get("content")
                    if typ == "assistant":
                        model = msg.get("model")
                        if model == "<synthetic>":
                            continue
                        us = msg.get("usage") or {}
                        rk = d.get("requestId") or msg.get("id") or u or ("x%d" % len(agg.reqs))
                        r = agg.reqs.get(rk)
                        if r is None:
                            r = [0, 0, 0, 0, source, proj, model]
                            agg.reqs[rk] = r
                        if model and not r[6]:
                            r[6] = model
                        for j, name in enumerate(("input_tokens", "output_tokens",
                                                  "cache_creation_input_tokens", "cache_read_input_tokens")):
                            v = us.get(name) or 0
                            if isinstance(v, (int, float)) and v > r[j]:
                                r[j] = int(v)
                        if isinstance(content, list):
                            for b in content:
                                if not isinstance(b, dict):
                                    continue
                                bt = b.get("type")
                                if bt == "text":
                                    tx = b.get("text")
                                    if isinstance(tx, str) and "absolutely right" in tx.lower():
                                        st.words.absolutely_right += 1
                                elif bt == "tool_use":
                                    tid = b.get("id")
                                    if tid:
                                        if tid in agg.tool_seen:
                                            continue
                                        agg.tool_seen.add(tid)
                                    count_tool(agg, b)
                    else:  # user
                        if sub or d.get("isMeta"):
                            continue
                        text, only_tr = prompt_text_from_content(content)
                        if only_tr:
                            continue
                        ts_ = text.lstrip()
                        if ts_.startswith("[Request interrupted by user"):
                            st.words.interruptions += 1
                            continue
                        if (not ts_ or ts_.startswith(("<command-", "<local-command", "<bash-", "Caveat:",
                                                      "<system-reminder>", "This session is being continued"))):
                            continue
                        clean = strip_for_words(text)
                        if not clean:
                            continue
                        agg.proj_prompts[proj] += 1
                        agg.src_prompts[source] += 1
                        st.add_prompt(e, clean, source, proj, text, sid)
                        PROG.prompts += 1
        log("%s: %d files, %.1f GB, %d prompts, %.0fs" % (
            source, nfiles, nbytes / 1e9, agg.src_prompts[source], time.time() - t0))


def count_tool(agg, b):
    name = b.get("name") or "?"
    inp = b.get("input")
    if not isinstance(inp, dict):
        inp = {}
    agg.tools[name] += 1
    if name.startswith("mcp__"):
        parts = name.split("__")
        if len(parts) > 1:
            agg.mcp[parts[1]] += 1
    if name == "Skill":
        s = inp.get("skill")
        if isinstance(s, str) and s:
            agg.skills[s] += 1
    elif name in ("Agent", "Task"):
        agg.agent_uses += 1
    elif name == "SendMessage":
        agg.send_msgs += 1
    elif name in ("Edit", "Write", "MultiEdit"):
        fp = inp.get("file_path")
        if isinstance(fp, str) and fp:
            agg.edited.add(fp)
            base = fp.replace("\\", "/").rsplit("/", 1)[-1]
            agg.top_files[base] += 1
            if "." in base:
                lang = LANG.get(base.rsplit(".", 1)[1].lower())
                if lang:
                    agg.langs[lang] += 1
    elif name == "Bash":
        cmd = inp.get("command")
        if isinstance(cmd, str):
            cmd = cmd.strip()
            while cmd.startswith("cd "):
                nxt = re.split(r"&&|;|\n", cmd, maxsplit=1)
                if len(nxt) < 2:
                    break
                cmd = nxt[1].strip()
            for tok in cmd.split():
                if "=" in tok.split("/")[0] and not tok.startswith(("/", ".")):
                    continue
                tok = tok.lstrip("(&!{")
                tok = os.path.basename(tok.replace("\\", "/"))
                if tok:
                    agg.bash[tok] += 1
                break


# ---------------------------------------------------------------- chat export
def load_conversations(path):
    p = os.path.expanduser(path)
    data = None
    if os.path.isdir(p):
        cand = None
        for dirpath, dn, fn in os.walk(p):
            if "conversations.json" in fn:
                cand = os.path.join(dirpath, "conversations.json")
                break
        if not cand:
            raise FileNotFoundError("no conversations.json found in " + p)
        with open(cand, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    elif zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == "conversations.json"]
            if not names:
                raise FileNotFoundError("no conversations.json inside zip")
            with z.open(names[0]) as fh:
                data = json.loads(fh.read().decode("utf-8", errors="replace"))
    else:
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            data = json.load(fh)
    if isinstance(data, dict):
        for k in ("conversations", "chats", "data"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    if not isinstance(data, list):
        raise ValueError("conversations.json is not a list")
    return data


def msg_text(m):
    t = m.get("text")
    if isinstance(t, str) and t.strip():
        return t
    c = m.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        out = []
        for b in c:
            if isinstance(b, dict) and isinstance(b.get("text"), str):
                out.append(b["text"])
            elif isinstance(b, str):
                out.append(b)
        return "\n".join(out)
    return t if isinstance(t, str) else ""


def process_chat(path, st, safe):
    t0 = time.time()
    convs = load_conversations(path)
    ys, ye = st.ystart, st.yend
    n_conv = n_msgs = n_prompts = 0
    chars = 0
    stamps_all = array("d")
    chat_secs = 0.0
    longest = (0, "")
    titles = []
    attach = collections.Counter()
    for c in convs:
        if not isinstance(c, dict):
            continue
        created = parse_ts(str(c.get("created_at") or "")) if c.get("created_at") else None
        if created:
            st.note_history(created)
        stamps = []
        cnt = 0
        for m in c.get("chat_messages") or []:
            if not isinstance(m, dict):
                continue
            ts_s = m.get("created_at") or m.get("updated_at")
            e = parse_ts(str(ts_s)) if ts_s else created
            if e is None:
                continue
            st.note_history(e)
            if e < ys - 86400 or e >= ye + 86400:
                continue
            if st.clock.parts(e)[0][:4] != st.ystr:
                continue
            cnt += 1
            n_msgs += 1
            text = msg_text(m)
            chars += len(text)
            stamps.append(e)
            for a in (m.get("attachments") or []) + (m.get("files") or []):
                if isinstance(a, dict):
                    fn = a.get("file_name") or ""
                    if "." in fn:
                        attach[fn.rsplit(".", 1)[1].lower()[:8]] += 1
            if m.get("sender") == "human" and text.strip():
                clean = strip_for_words(text)
                if clean:
                    n_prompts += 1
                    st.add_prompt(e, clean, "chat", None, text)
        if cnt:
            n_conv += 1
            chat_secs += active_seconds(stamps)
            stamps_all.extend(stamps)
            name = (c.get("name") or "").strip()
            if cnt > longest[0]:
                longest = (cnt, name)
            if name:
                upd = parse_ts(str(c.get("updated_at") or "")) or max(stamps)
                titles.append((upd, name))
    titles.sort(reverse=True)
    chat = {
        "conversations": n_conv,
        "messages": n_msgs,
        "longest": {"title": "" if safe else longest[1], "messages": longest[0]},
        "titles_sample": [] if safe else [t for _, t in titles[:400]],
        "attachments": top(attach, 15),
    }
    log("chat export: %d conversations, %d messages, %.0fs" % (n_conv, n_msgs, time.time() - t0))
    return chat, n_conv, n_prompts, chat_secs, stamps_all, chars // 4


# ---------------------------------------------------------------- git
DATA_PATH_RE = re.compile(r"(^|/)data(/|\.)|\.lock$|(^|/)[^/]*lock[^/]*\.(json|yaml|yml)$|\.min\.(js|css)$|\.json$|\.csv$|\.svg$",
                          re.I)
ART_NAME_RE = re.compile(r"screenshot|preview|cover|hero|banner|logo|icon|demo|(^|[^a-z])og([^a-z]|$)", re.I)


def find_repos(roots):
    repos = []
    seen = set()
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath.rstrip(os.sep).count(os.sep) - base_depth
            if ".git" in dirnames or ".git" in filenames:
                rp = os.path.realpath(dirpath)
                if rp not in seen:
                    seen.add(rp)
                    repos.append(dirpath)
                dirnames[:] = []
                continue
            if depth >= 4:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d.lower() not in SKIP_DIRS
                           and not os.path.islink(os.path.join(dirpath, d))]
    return repos


def git(repo, *args, timeout=120):
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=off", "-C", repo] + list(args), stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout)
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None


def readme_desc(repo):
    for n in ("README.md", "readme.md", "Readme.md", "README.MD", "README"):
        p = os.path.join(repo, n)
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh):
                        if i > 80:
                            break
                        s = line.strip()
                        if not s or s.startswith(("#", "![", "[![", "<", "---", "===", "```", "|", ">")):
                            continue
                        s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
                        s = re.sub(r"[*_`]", "", s).strip()
                        if s:
                            return s[:140]
            except Exception:
                pass
            return None
    return None


def find_art(repo, out_dir, slug):
    best = None
    base_depth = repo.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(repo):
        depth = dirpath.rstrip(os.sep).count(os.sep) - base_depth
        dirnames[:] = [d for d in dirnames if d not in ("node_modules", ".git") and depth < 3]
        for f in filenames:
            ext = f.rsplit(".", 1)[-1].lower() if "." in f else ""
            if ext not in ("png", "jpg", "jpeg", "webp"):
                continue
            if not ART_NAME_RE.search(f.rsplit(".", 1)[0]):
                continue
            p = os.path.join(dirpath, f)
            try:
                sz = os.path.getsize(p)
            except Exception:
                continue
            if sz < 4 * 1024 * 1024 and (best is None or sz > best[0]):
                best = (sz, p, ext)
    if not best:
        return None
    os.makedirs(os.path.join(out_dir, "art"), exist_ok=True)
    fn = re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-") or "repo"
    rel = "art/%s.%s" % (fn, best[2])
    try:
        shutil.copyfile(best[1], os.path.join(out_dir, rel))
    except Exception:
        return None
    return rel


def process_git(roots, st, out_dir, safe):
    t0 = time.time()
    email = None
    try:
        r = subprocess.run(["git", "config", "--global", "user.email"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=20)
        email = r.stdout.decode().strip() or None
    except Exception:
        pass
    repos = find_repos(roots)
    ys, ye = st.ystart, st.yend
    since = st.clock.iso(ys)
    until = st.clock.iso(ye)
    cands = []
    for repo in repos:
        if email:
            mine = git(repo, "log", "--branches", "--author=" + email, "-F", "-1", "--format=%H")
            if not mine or not mine.strip():
                continue
        out = git(repo, "log", "--branches", "--no-merges", "--since=" + since, "--until=" + until, "--numstat",
                  "--format=%x01%H%x02%B%x02", timeout=300)
        if not out:
            continue
        recs = []
        for chunk in out.split("\x01"):
            if not chunk.strip():
                continue
            head, _, rest = chunk.partition("\x02")
            body, _, stat = rest.partition("\x02")
            claude = 1 if re.search(r"co-authored-by:.*claude", body, re.I) else 0
            add = rem = 0
            ll = collections.Counter()
            for ln in stat.splitlines():
                parts = ln.split("\t")
                if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
                    continue
                x, y, path = int(parts[0]), int(parts[1]), parts[2]
                if "=>" in path:
                    path = re.sub(r"\{[^}]*=> ([^}]*)\}", r"\1", path)
                    path = path.split("=> ")[-1].replace("//", "/")
                if x + y > 5000 or DATA_PATH_RE.search(path):
                    continue
                add += x
                rem += y
                base = path.rsplit("/", 1)[-1]
                if "." in base:
                    lang = LANG.get(base.rsplit(".", 1)[1].lower())
                    if lang:
                        ll[lang] += x + y
            recs.append((head.strip(), claude, add, rem, ll))
        if recs:
            cands.append((repo, recs))
    # clones and worktrees share commits: count each commit once, in the repo with most commits
    cands.sort(key=lambda c: -len(c[1]))
    seen_hash = set()
    projects = []
    langs_total = collections.Counter()
    tot_commits = tot_claude = tot_add = tot_rem = 0
    nrepos = 0
    for repo, recs in cands:
        commits = claude = add = rem = 0
        lang_lines = collections.Counter()
        for h, cl, x, y, ll in recs:
            if h in seen_hash:
                continue
            seen_hash.add(h)
            commits += 1
            claude += cl
            add += x
            rem += y
            lang_lines.update(ll)
        if not commits:
            continue
        for k, v in lang_lines.items():
            if k not in GIT_LANG_SKIP:
                langs_total[k] += v
        nrepos += 1
        tot_commits += commits
        tot_claude += claude
        tot_add += add
        tot_rem += rem
        first = None
        roots_out = git(repo, "rev-list", "--max-parents=0", "HEAD")
        if roots_out:
            for h in roots_out.split():
                d = git(repo, "show", "-s", "--format=%aI", h)
                if d:
                    e = parse_ts(d.strip())
                    if e and (first is None or e < first):
                        first = e
        cand = {k: v for k, v in lang_lines.items() if k not in GIT_LANG_SKIP} or lang_lines
        name = os.path.basename(os.path.abspath(repo)) or repo
        projects.append({
            "name": name, "description": None if safe else readme_desc(repo),
            "commits": commits, "claude_commits": claude,
            "first_commit": st.clock.parts(first)[0] if first else None,
            "lang": max(cand.items(), key=lambda kv: kv[1])[0] if cand else None,
            "_repo": repo,
        })
    projects.sort(key=lambda p: -p["commits"])
    top12 = projects[:12]
    for p in top12:
        p["art"] = None if safe else find_art(p.pop("_repo"), out_dir, p["name"])
        p.pop("_repo", None)
    git_out = {
        "repos": nrepos, "commits": tot_commits, "claude_commits": tot_claude,
        "lines_added": tot_add, "lines_removed": tot_rem,
        "languages": top(langs_total, 10), "projects": top12,
    }
    log("git: scanned %d repos, %d with commits in %d, %.0fs" % (len(repos), nrepos, st.year, time.time() - t0))
    return git_out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Extract Claude Wrapped summary.json from local history.")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--export", help="claude.ai export zip, folder, or conversations.json. 'auto' picks the newest data-*.zip in ~/Downloads")
    ap.add_argument("--git", action="store_true")
    ap.add_argument("--git-roots", nargs="*", default=None)
    ap.add_argument("--safe", action="store_true")
    ap.add_argument("--tz", help="IANA timezone, default system local")
    ap.add_argument("--progress", help="write live progress JSON to this file (used by serve.py)")
    a = ap.parse_args()
    if a.progress:
        PROG.enable(os.path.abspath(os.path.expanduser(a.progress)))

    if a.export == "auto":
        import glob
        zs = sorted(glob.glob(os.path.expanduser("~/Downloads/data-*.zip")), key=os.path.getmtime, reverse=True)
        a.export = zs[0] if zs else None
        log("claude.ai export: %s" % (a.export or "none found in ~/Downloads, chats skipped"))
    started = time.time()
    out_dir = os.path.abspath(os.path.expanduser(a.out))
    os.makedirs(os.path.join(out_dir, "art"), exist_ok=True)
    clock = Clock(a.tz)
    st = State(a.year, clock)
    safe = a.safe
    namer = Namer(safe)

    # --- Code + Cowork
    agg = CodeAgg()
    code_files, _ = find_code_files()
    cow_files = find_cowork_files()
    seen_real = set()

    def uniq(fs):
        out = []
        for f in sorted(fs):
            rp = os.path.realpath(f)
            if rp not in seen_real:
                seen_real.add(rp)
                out.append(f)
        return out
    code_files = uniq(code_files)
    cow_files = uniq(cow_files)
    process_code([("code", code_files), ("cowork", cow_files)], st, agg, None)

    # request roll-up
    tokens = {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
    src_tok = collections.defaultdict(lambda: [0, 0, 0, 0])
    proj_tok = collections.Counter()
    models = collections.Counter()
    replies = collections.Counter()
    for r in agg.reqs.values():
        tokens["input"] += r[0]
        tokens["output"] += r[1]
        tokens["cache_write"] += r[2]
        tokens["cache_read"] += r[3]
        proj_tok[r[5]] += r[0] + r[1] + r[2]
        replies[r[4]] += 1
        if r[6]:
            models[r[6]] += 1

    # timestamps -> active hours
    src_stamps = collections.defaultdict(list)
    proj_stamps = collections.defaultdict(list)
    sid_stamps = collections.defaultdict(list)
    sid_proj = collections.defaultdict(collections.Counter)
    for (source, proj, sid), arr in agg.stamps.items():
        src_stamps[source].extend(arr)
        proj_stamps[proj].extend(arr)
        sid_stamps[(source, sid)].extend(arr)
        sid_proj[(source, sid)][proj] += len(arr)
    work_sessions = 0   # a work session = one session id, split wherever it sat idle for 30+ minutes
    for key, arr in sid_stamps.items():
        a2 = sorted(arr)
        work_sessions += 1 + sum(1 for i in range(1, len(a2)) if a2[i] - a2[i - 1] > 1800)
    code_hours = active_seconds(src_stamps["code"]) / 3600
    cow_hours = active_seconds(src_stamps["cowork"]) / 3600

    longest_sess = None
    for key, arr in sid_stamps.items():
        if not key[1]:
            continue
        h = active_seconds(arr) / 3600
        if longest_sess is None or h > longest_sess[0]:
            longest_sess = (h, min(arr), sid_proj[key].most_common(1)[0][0])

    PROG.stage = "chats" if a.export else "summarising"
    PROG.write(True)
    # chat
    chat_out = None
    n_chat_conv = n_chat_prompts = 0
    chat_hours = 0.0
    chat_stamps = array("d")
    est_chat = 0
    if a.export:
        try:
            chat_out, n_chat_conv, n_chat_prompts, chat_secs, chat_stamps, est_chat = process_chat(a.export, st, safe)
            chat_hours = chat_secs / 3600
        except Exception as ex:
            log("chat export failed: %s" % ex)
            chat_out = None

    # git
    git_out = None
    if a.git:
        PROG.stage = "git"
        PROG.write(True)
        roots = a.git_roots if a.git_roots else [os.path.expanduser("~")]
        try:
            git_out = process_git(roots, st, out_dir, safe)
        except Exception as ex:
            log("git failed: %s" % ex)

    PROG.stage = "summarising"
    PROG.write(True)
    # totals
    all_stamps = list(src_stamps["code"]) + list(src_stamps["cowork"]) + list(chat_stamps)
    total_hours = active_seconds(all_stamps) / 3600
    n_prompts = sum(st.by_hour)
    days = sorted(st.by_day)
    streak = (0, None, None)
    if days:
        run_start = prev = None
        for d in days:
            o = dt.date.fromisoformat(d).toordinal()
            if prev is not None and o == prev + 1:
                pass
            else:
                run_start = d
                run_n = 0
            run_n += 1
            prev = o
            if run_n > streak[0]:
                streak = (run_n, run_start, d)
    biggest = None
    if st.by_day:
        bd, bn = max(st.by_day.items(), key=lambda kv: (kv[1], kv[0]))
        tp = st.day_proj[bd].most_common(1)
        biggest = {"date": bd, "prompts": bn, "top_project": namer(tp[0][0]) if tp else None}

    peak = max(range(24), key=lambda h: (st.by_hour[h], -h)) if n_prompts else None
    quiet = min(range(24), key=lambda h: (st.by_hour[h], h)) if n_prompts else None

    # impact
    ktok_in = tokens["input"] + tokens["cache_write"]
    wk = []
    for i in range(3):
        v = tokens["output"] + est_chat + W_IN[i] * ktok_in + W_CACHE[i] * tokens["cache_read"]
        wk.append(v / 1000.0)
    kwh = [wk[i] * E_WH[i] / 1000.0 for i in range(3)]
    litres = [kwh[i] * LITRES[i] for i in range(3)]
    co2 = [kwh[i] * CO2[i] for i in range(3)]
    # Three published methods, shown side by side (see references/impact-methods.md)
    n_rep = sum(replies.values()) + n_chat_prompts
    m1_kwh = n_rep * GOOGLE_WH / 1000.0
    m1_l = n_rep * GOOGLE_ML / 1000.0
    m2_l = [k * WUE_ONSITE for k in kwh]
    m3_l = [k * (WUE_ONSITE + PUE * EWIF) for k in kwh]
    methods = [
        {"id": "per_reply", "replies": n_rep, "kwh": [round(m1_kwh, 2)] * 3, "litres": [round(m1_l, 1)] * 3},
        {"id": "per_token", "kwh": [round(x, 1) for x in kwh], "litres": [round(x, 1) for x in m2_l]},
        {"id": "per_token_power", "kwh": [round(x, 1) for x in kwh], "litres": [round(x, 1) for x in m3_l]},
    ]
    impact = {
        "methods": methods,
        "kettle_kwh": KETTLE_KWH,
        "bottle_l": 0.5,
        "kwh": [round(x, 2) for x in kwh],
        "litres": [round(x, 1) for x in litres],
        "kg_co2": [round(x, 2) for x in co2],
        "weighted_ktokens": [int(round(x)) for x in wk],
        "compare": {
            "showers": round(litres[1] / 63, 1),
            "fridge_days": round(kwh[1] / 0.87, 1),
            "car_km": round(co2[1] * 1000 / 156.3, 1),
            "netflix_hours": round(kwh[1] / 0.077),
        },
    }

    # projects
    projects = []
    names = set(agg.proj_prompts) | set(proj_tok)
    for n in names:
        projects.append({
            "name": n, "prompts": agg.proj_prompts.get(n, 0),
            "active_hours": round(active_seconds(proj_stamps.get(n, [])) / 3600, 1),
            "tokens": proj_tok.get(n, 0),
        })
    projects.sort(key=lambda p: (-p["prompts"], -p["active_hours"]))
    projects = projects[:25]
    # anonymise consistently, in rank order, before touching other sections
    for p in projects:
        p["name"] = namer(p["name"])

    sub_n = max(len(agg.sub_files), agg.agent_uses)
    code_sec = {
        "tools": top(agg.tools, 25), "mcp": top(agg.mcp, 15), "skills": top(agg.skills, 15),
        "models": top(models, 10), "subagents": sub_n, "agent_messages": agg.send_msgs,
        "files_edited": len(agg.edited),
        "top_files": [] if safe else top(agg.top_files, 15),
        "languages": top(agg.langs, 10), "bash_top": top(agg.bash, 15), "projects": projects,
    }

    if git_out:
        for p in git_out["projects"]:
            p["name"] = namer(p["name"])

    fp = None
    if st.first:
        fp = {"ts": clock.iso(st.first[0]), "text": None if safe else st.first[1], "source": st.first[2],
              "project": namer(st.first[3])}

    by_source = {
        "code": {"prompts": agg.src_prompts["code"], "sessions": len(agg.sessions["code"]),
                 "active_hours": round(code_hours, 1)},
        "cowork": {"prompts": agg.src_prompts["cowork"], "sessions": len(agg.sessions["cowork"]),
                   "active_hours": round(cow_hours, 1)},
    }
    if a.export and chat_out is not None:
        by_source["chat"] = {"conversations": n_chat_conv, "prompts": n_chat_prompts,
                             "active_hours": round(chat_hours, 1)}

    # little facts for the story (only the first words of a prompt, and none of it in safe mode)
    facts = {}
    ow = st.words.one_word.most_common(1)
    if ow:
        facts["one_word"] = {"word": ow[0][0], "count": ow[0][1], "total": sum(st.words.one_word.values())}
    if st.polite_day:
        d, n = max(st.polite_day.items(), key=lambda kv: (kv[1], kv[0]))
        facts["politest_day"] = {"date": d, "count": n}
    if sum(st.swear_hour):
        h = max(range(24), key=lambda i: (st.swear_hour[i], -i))
        facts["spiciest_hour"] = {"hour": h, "count": st.swear_hour[h]}
    facts["again"] = st.words.again
    if st.words.longest[0]:
        facts["longest_prompt"] = {"words": st.words.longest[0], "start": None if safe else st.words.longest[1]}
    if st.first and st.last:
        facts["last_prompt"] = {"ts": clock.iso(st.last[0]), "text": None if safe else st.last[1]}
    best = None
    for (src, sid), arr in st.sid_stamps.items():
        a2 = sorted(arr)
        gaps = sorted(b - a for a, b in zip(a2, a2[1:]) if 0 < b - a <= 3600)
        if len(gaps) >= 10:
            med = gaps[len(gaps) // 2]
            if best is None or med < best[0]:
                best = (med, a2[0])
    if best:
        facts["fastest"] = {"seconds": round(best[0]), "date": clock.parts(best[1])[0]}
    summary = {
        "meta": {
            "year": a.year, "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "tz": clock.tzname, "safe_mode": safe,
            "sources": {"code": bool(code_files), "cowork": bool(cow_files), "chat_export": chat_out is not None,
                        "git": git_out is not None},
            "history_starts": clock.parts(st.history_min)[0] if st.history_min else None,
        },
        "totals": {
            "prompts": n_prompts, "replies": sum(replies.values()),
            "sessions": len(agg.sessions["code"]) + len(agg.sessions["cowork"]),
            "work_sessions": work_sessions,
            "active_hours": round(total_hours, 1), "active_days": len(st.by_day),
            "first_date": days[0] if days else None, "last_date": days[-1] if days else None,
            "tokens": dict(tokens, estimated_chat=est_chat),
        },
        "by_source": by_source,
        "by_hour": st.by_hour, "by_weekday": st.by_wd, "by_month": st.by_month,
        "by_day": dict(sorted(st.by_day.items())),
        "biggest_day": biggest,
        "longest_streak": {"days": streak[0], "start": streak[1], "end": streak[2]},
        "longest_session": ({"hours": round(longest_sess[0], 1), "date": clock.parts(longest_sess[1])[0],
                             "project": namer(longest_sess[2])} if longest_sess else None),
        "night": {"after_midnight": st.after_midnight,
                  "share": round(st.after_midnight / n_prompts, 4) if n_prompts else 0.0,
                  "peak_hour": peak, "quietest_hour": quiet},
        "first_prompt": fp,
        "words": st.words.out(),
        "facts": facts,
        "code": code_sec,
        "impact": impact,
    }
    if chat_out is not None:
        summary["chat"] = chat_out
    if git_out is not None:
        summary["git"] = git_out

    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, ensure_ascii=False)
    log("wrote %s" % os.path.join(out_dir, "summary.json"))
    PROG.stage = "done"
    PROG.prompts = n_prompts
    PROG.secs = total_hours * 3600
    PROG.files_done = PROG.files_total
    PROG.write(True)
    log("done in %.1fs" % (time.time() - started))


if __name__ == "__main__":
    main()
