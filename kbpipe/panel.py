"""`kbpipe panel`: a local control panel (127.0.0.1 only) to start `kbpipe update`, watch its stages and ask it to stop.

It adds no way to write the KB. It starts `python -m kbpipe update ...` as a child process from a fixed allow-list of arguments,
reads the update folder's state.json and logs, and writes STOP_REQUESTED (honoured by the runner between models in the specs, reviews
and text stages, and between the other stages).
Every /api request needs the per-launch token (X-Panel-Token); Host and Origin must be this server's own address.
Standard library only; the page loads nothing from the network."""
import glob
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import kb, runlock, update

LABEL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
PRESETS = {"look": ["--no-write", "--quick"], "weekly": ["--quick"], "full": []}
PRESET_WORDS = {"look": "Look-only run", "weekly": "Weekly refresh", "full": "Full update"}
OPTION_KEYS = {"max_models", "skip_stages", "no_pr", "no_verify", "label"}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAY_DO = ["Write the knowledge base file shown above through the safety gates (backup first, one transaction, fingerprint checked before and after).",
          "Push a branch of the app repository and open a pull request (stage 11), unless \"No pull request\" is ticked.",
          "Use LLM allowance: free Gemini and Groq quotas."]
MAY_DO_FULL = "Also use Claude allowance: this full update runs the brochure and review-text stages on Sonnet and Opus."


def may_do(tag):
    """What a write run may do; the Claude line only for the full update (a resume or redo may include those stages too)."""
    return MAY_DO + ([MAY_DO_FULL] if tag in ("full", "resume", "redo_export") else [])


# Plain words for the Progress page. The markers were checked against the code (2026-12-11): web = the stage fetches pages,
# ai = it calls an LLM, kb = it can write the KB (a no-write run never does), github = it can push and open a pull request.
PHASES = [{"id": "find", "name": "Find", "blurb": "Compare the car sites and makers' brochures with the knowledge base."},
          {"id": "enrich", "name": "Enrich", "blurb": "Add expert scores, owner ratings and review notes."},
          {"id": "check", "name": "Check and save", "blurb": "Audit what changed, then copy it to the app."},
          {"id": "publish", "name": "Publish", "blurb": "Test the app, update its pages and open a pull request."}]
STAGE_INFO = {
    "preflight": {"num": 1, "phase": "find", "short": "Safety check", "markers": [],
                  "desc": "Checks the knowledge base is free, notes its fingerprint (SHA-1) and the disk space."},
    "specs": {"num": 2, "phase": "find", "short": "New cars and specs", "markers": ["web", "ai", "kb"],
              "desc": "Compares the car sites with the knowledge base: new models and variants, prices and specs. An AI model double-checks changed numbers."},
    "brochures": {"num": 3, "phase": "find", "short": "Brochures", "markers": ["web", "ai", "kb"],
                  "desc": "Downloads official maker brochures for new models and models with many blanks, and reads their spec tables."},
    "reviews": {"num": 4, "phase": "enrich", "short": "Review scores", "markers": ["web", "kb"],
                "desc": "Collects expert scores and owner ratings."},
    "text": {"num": 5, "phase": "enrich", "short": "Review notes", "markers": ["web", "ai", "kb"],
             "desc": "Turns review text into short notes and owner themes."},
    # correction: stage 6 calls the text engine (reviews.import_saved -> engine.themes), so it uses an AI model
    "saved": {"num": 6, "phase": "enrich", "short": "Saved pages", "markers": ["ai", "kb"],
              "desc": "Reads the Team-BHP pages you saved by hand and turns them into owner themes; kbpipe never fetches Team-BHP."},
    # correction: stage 7 re-fetches the cited source pages and asks the verifier model about each sampled cell (audit.run)
    "audit": {"num": 7, "phase": "check", "short": "Audit", "markers": ["web", "ai"],
              "desc": "Re-checks what changed against its source pages with an AI model and records the result."},
    "export": {"num": 8, "phase": "check", "short": "Export to app", "markers": [],
               "desc": "Copies the updated catalogue and review files into the recommender app."},
    "checks": {"num": 9, "phase": "publish", "short": "App checks", "markers": [],
               "desc": "Runs the app's tests and evaluation so nothing breaks."},
    "pages": {"num": 10, "phase": "publish", "short": "Project pages", "markers": [],
              "desc": "Updates the project's pages with the new numbers."},
    "pr": {"num": 11, "phase": "publish", "short": "Pull request", "markers": ["github"],
           "desc": "Commits the app changes on a branch and opens a pull request for you to review. It is never merged automatically."},
    # correction: images.stage reads brochure PDFs already on disk; nothing is fetched and no model is called
    "images": {"num": 12, "phase": "publish", "short": "Photos", "markers": [],
               "desc": "Finds photo candidates in the maker brochures already on disk, for models that have none."},
    "summary": {"num": 13, "phase": "publish", "short": "Report", "markers": [],
                "desc": "Writes the final report of the run."},
}
STAGE_DEFS = json.dumps([[n, i["num"], i["short"], i["phase"]] for n, i in sorted(STAGE_INFO.items(), key=lambda kv: kv[1]["num"])])
READ_CAP = 5000000      # the biggest change-set the panel previews; run.json and state.json are read whatever their size
SHORT_OF = {n: i["short"] for n, i in STAGE_INFO.items()}
KB_STAGES = ("specs", "brochures", "reviews", "text", "saved")
MODEL_STOP_STAGES = ("specs", "reviews", "text")    # these check the stop request between models; the others stop at their end
SUB_RUN_RE = re.compile(r"^(?P<parent>.+)_(?:specs|brochures|reviews|text|saved|audit)(?:_\d+|_stopped_\w+)?$")


def _count(x):
    """An int as is, a list or dict as its length, anything else None."""
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, (list, tuple, dict)):
        return len(x)
    return None


def _plural(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def stage_chips(name, data, checked=None):
    """Number chips for a finished stage, from its stored `data` only (never from the result text); none is dropped.
    `checked` is how many models the stage looked at, when its log says (reviews and text read only the stale ones).
    Each chip is {"key", "n", "text"}; a missing key gives no chip, and bad data gives no chips rather than an error."""
    if not isinstance(data, dict):
        return []
    out = []

    def add(key, n, text):
        if n is not None:
            out.append({"key": key, "n": n, "text": text})
    try:
        d = data
        if name == "preflight":
            if isinstance(d.get("disk_free_gb"), (int, float)):
                add("disk", 0, "%g GB free" % d["disk_free_gb"])
            if d.get("backup"):
                add("backup", 0, "backup written")
        elif name in ("specs", "brochures"):
            if name == "specs":
                n = _count(d.get("new_models"))
                add("new_models", n, _plural(n, "new model") if n is not None else "")
            else:
                n = _count(d.get("models"))
                add("models", n, _plural(n, "model") + " read" if n is not None else "")
                n = _count(d.get("cells_kept"))
                add("cells_read", n, _plural(n, "cell") + " read" if n is not None else "")
            wrote = bool(d.get("wrote"))      # a look-only run only finds what it would change
            for key, word, staged in (("filled", "empty value{s} filled", "empty value{s} can be filled"), ("changed", "value{s} changed", "value{s} to change"),
                                      ("variants_added", "variant{s} added", "variant{s} to add")):
                n = _count(d.get(key))
                if n is not None:
                    add(key, n, "%d %s" % (n, (word if wrote else staged).replace("{s}", "" if n == 1 else "s")))
            if name == "specs":
                n = _count(d.get("review_items"))
                if n:
                    add("review_items", n, "%d value%s need%s your review" % (n, "" if n == 1 else "s", "s" if n == 1 else ""))
        elif name in ("reviews", "text"):
            n = _count(d.get("models"))
            if n is not None and isinstance(checked, int) and checked >= n:
                add("models", n, "%d checked \u00b7 %d re-read" % (checked, n))
            else:
                add("models", n, _plural(n, "model") + " read" if n is not None else "")
            n = _count(d.get("ops"))
            if n is not None:
                add("ops", n, "%d change%s %s" % (n, "" if n == 1 else "s", "written" if d.get("wrote") else "staged") if n else "no changes to write")
            nc = d.get("numbers_check")
            if isinstance(nc, dict):
                ok = sum(int(v.get("ok", 0)) for v in nc.values() if isinstance(v, dict))
                ch = sum(int(v.get("checked", 0)) for v in nc.values() if isinstance(v, dict))
                if ch:
                    add("numbers_ok", ok, "%d of %d numbers agree" % (ok, ch))
            tx = d.get("text")
            if name == "text" and isinstance(tx, dict):
                ok = sum(int(v.get("ok", 0)) for v in tx.values() if isinstance(v, dict))
                ch = sum(int(v.get("verified", 0)) for v in tx.values() if isinstance(v, dict))
                if ch:
                    add("claims_ok", ok, "%d of %d claims supported" % (ok, ch))
        elif name == "saved":
            n = _count(d.get("new_files"))
            add("saved_pages", n, _plural(n, "saved page") + " read" if n is not None else "")
        elif name == "audit":
            n = _count(d.get("cells"))
            add("audited", n, _plural(n, "cell") + " audited" if n is not None else "")
            ov = d.get("overall")
            if isinstance(ov, dict) and isinstance(ov.get("accuracy"), (int, float)):
                add("accuracy", 0, "%.1f%% agree" % (100 * ov["accuracy"]))
            if isinstance(ov, dict):
                n = _count(ov.get("mismatch"))
                add("mismatch", n, _plural(n, "mismatch", "mismatches") if n is not None else "")
        elif name == "export":
            n = _count(d.get("changed_files"))
            add("files", n, "%d file%s differ%s from the app" % (n, "" if n == 1 else "s", "s" if n == 1 else "") if n is not None else "")
        elif name == "checks":
            if isinstance(d.get("tests"), str) and d["tests"]:
                add("tests", 0, "tests: " + d["tests"][:40])
            n = _count(d.get("golden_regenerated"))
            if n:
                add("golden", n, _plural(n, "golden file") + " regenerated")
            ea = d.get("eval_after")
            if isinstance(ea, dict) and ea.get("zero_violations") is not None:
                add("zero_violations", 0, "%s queries with no violations" % ea["zero_violations"])
        elif name == "pages":
            if d.get("pages_dir"):
                add("pages", 0, "pages updated")
        elif name == "pr":
            if d.get("url"):
                num = pr_number(d["url"])
                add("pr", 0, "pull request #%s opened" % num if num else "pull request opened")
            else:
                n = _count(d.get("files"))
                if n:
                    add("files", n, _plural(n, "file") + " committed, not pushed")
        elif name == "images":
            n = _count(d.get("need_human"))
            add("candidates", n, "%d model%s with photo candidates" % (n, "" if n == 1 else "s") if n is not None else "")
            n = _count(d.get("no_brochure"))
            if n:
                add("no_brochure", n, "%d without a brochure" % n)
    except (TypeError, ValueError, AttributeError):
        return []
    return [c for c in out if c["text"]]


def pr_number(url):
    m = re.search(r"/pull/(\d+)", str(url or ""))
    return m.group(1) if m else None


def eta_seconds(done, total, elapsed):
    """Seconds left in a stage from its rate so far, rounded to whole minutes (at least 60). None until there are at least 3 items
    and 60 s to go on, or when the numbers do not add up; a made-up figure is never returned."""
    try:
        if done is None or total is None or elapsed is None or done < 3 or elapsed < 60 or total <= done:
            return None
        left = elapsed / float(done) * (total - done)
        return max(60, int(round(left / 60.0)) * 60)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def parse_inner(path, stage, max_models=None):
    """What the running stage is doing, from its sub-run's run.log: the model count (specs: done of total; reviews and text: the
    model being read) and the phase: 'models', 'verify' (with vdone and vtotal) or 'gates' (staging, gates, write)."""
    res = {}
    if stage == "specs":
        sp = parse_specs_log(path, max_models)
        if sp:
            res.update(sp)
    if not os.path.exists(path):
        return res
    models, phase = [], None
    try:
        with open(path, errors="replace") as f:
            for line in f:
                m = re.match(r"\S+ \[(\w+)\] (.*)$", line.rstrip("\n"))
                if not m:
                    continue
                tag, msg = m.group(1), m.group(2)
                if tag == "verify":
                    v = re.match(r"(\d+) of (\d+) cells checked", msg)
                    if v:
                        phase, res["vdone"], res["vtotal"] = "verify", int(v.group(1)), int(v.group(2))
                    else:
                        phase = "models"
                elif tag in ("extract", "discover", "model", "carwale", "autocar"):
                    phase = "models"
                    if tag == "model":
                        mm = re.match(r"(\d+) of (\d+) \u00b7 (.+)$", msg)
                        if mm:
                            res["total"] = int(mm.group(2))
                            msg = mm.group(3)
                            res["done"] = int(mm.group(1))
                        models.append(msg)
                elif tag in ("gates", "write"):
                    phase = "gates"
    except OSError:
        return res
    if stage in ("reviews", "text") and models:
        res.setdefault("done", len(set(models)))
        res["current"] = models[-1]
    if phase:
        res["phase"] = phase
    return res


def _kb_end(stages):
    ends = [e.get("kb_sha1_after") for e in stages if isinstance(e, dict) and e.get("kb_sha1_after")]
    return ends[-1] if ends else None


def summarize_update(st):
    """Plain facts about an update from its state.json: mode, one outcome sentence, KB hashes, totals, pull request."""
    o = st.get("opts") or {}
    stg = sorted((st.get("stages") or {}).items(), key=lambda kv: kv[1].get("num", 99))
    halt = st.get("halt") or {}
    look = bool(o.get("no_write"))
    start, end = st.get("kb_sha1_start"), _kb_end([e for _, e in stg])
    by = {n: e for n, e in stg}
    num = lambda n: (by.get(n) or {}).get("num", n)
    wrote_ops = sum(_count((e.get("data") or {}).get("ops")) or 0 for n, e in stg if isinstance(e.get("data"), dict) and e["data"].get("wrote"))
    changed = bool(start and end and start != end)
    pend = [n for n, e in stg if e.get("status") in ("pending", "running") and e.get("num") != 13]
    kind, hs = halt.get("kind"), halt.get("stage")
    if kind == "stopped_by_owner":
        during = (by.get(hs) or {}).get("status") == "stopped"
        what = "stopped by you %s stage %s" % ("during" if during else "before", num(hs))
        tone = "warn"
    elif kind == "stopped_on_limit":
        what, tone = "stopped on a usage limit at stage %s" % num(hs), "warn"
    elif kind == "failed":
        what, tone = "failed at stage %s" % num(hs), "bad"
    elif any(e.get("status") == "running" for _, e in stg):
        what, tone = "running", "run"
    elif pend:
        what, tone = "not finished", "warn"
    else:
        what, tone = "finished", "ok"
    parts = ["Look only", what] if look else [what[0].upper() + what[1:]]
    if changed or wrote_ops:
        parts.append("wrote %s" % _plural(wrote_ops, "change") if wrote_ops else "knowledge base changed")
    elif start and (end or look):
        parts.append("knowledge base unchanged")
    pr = (by.get("pr") or {}).get("data") or {}
    prn = pr_number(pr.get("url")) if isinstance(pr, dict) else None
    if isinstance(pr, dict) and pr.get("url"):
        parts.append("pull request #%s" % prn if prn else "pull request opened")
    totals, staged = {}, set()
    for n, e in stg:
        if e.get("status") in ("done", "stopped_on_limit"):
            for c in stage_chips(n, e.get("data")):
                if c["key"] in ("new_models", "filled", "changed", "variants_added") and c["n"]:
                    totals[c["key"]] = totals.get(c["key"], 0) + c["n"]
                    if not (e.get("data") or {}).get("wrote"):
                        staged.add(c["key"])
    words = {"new_models": ("new model{s}", "new model{s}"), "filled": ("empty value{s} filled", "empty value{s} can be filled"),
             "changed": ("value{s} changed", "value{s} to change"), "variants_added": ("variant{s} added", "variant{s} to add")}
    tchips = [{"key": k, "n": v, "text": "%d %s" % (v, words[k][k in staged].replace("{s}", "" if v == 1 else "s"))} for k, v in totals.items()]
    return {"mode": "look" if look else "write", "outcome": " \u00b7 ".join(parts), "tone": tone, "kb_start": start, "kb_end": end,
            "kb_unchanged": bool(start and end and start == end), "totals": tchips, "pr_url": pr.get("url") if isinstance(pr, dict) else None}


def _short(v, n=48):
    t = "blank" if v in (None, "None", "") else str(v)
    return t if len(t) <= n else t[:n - 1] + "\u2026"


def _op_text(o):
    """One plain line for a change-set op, or None when it changes nothing (a cell that only confirms its stored value)."""
    if not isinstance(o, dict):
        return None
    op = o.get("op")
    if op == "add_model":
        return "New model: %s %s" % (o.get("make"), o.get("model"))
    if op == "add_variant":
        return "New variant: %s %s %s" % (o.get("make"), o.get("model"), o.get("name"))
    if op == "discontinue":
        return "Discontinued: %s %s %s" % (o.get("make"), o.get("model"), o.get("variant") or "")
    if op == "cell":
        if str(o.get("value")) == str(o.get("expect_old")):
            return None
        return "%s %s %s \u00b7 %s: %s \u2192 %s" % (o.get("make"), o.get("model"), o.get("variant"), str(o.get("field")).replace("_", " "),
                                                      _short(o.get("expect_old")), _short(o.get("value")))
    return None


def _plain_result(r):
    """A stage's result text without the CLI resume command (the run card has Copy command)."""
    if not isinstance(r, str):
        return r
    return re.sub(r"\s*Resume with exactly:.*$", "", r, flags=re.S).strip() or None


def _norm_state(st):
    """A state.json with a dict of stages, each a dict with an int `num`; anything else is dropped (None when there are no usable stages)."""
    if not isinstance(st, dict) or not isinstance(st.get("stages"), dict):
        return None
    stages = {}
    for n, e in st["stages"].items():
        if isinstance(e, dict):
            if isinstance(e.get("num"), bool) or not isinstance(e.get("num"), int):
                e = dict(e, num=99)
            stages[str(n)] = e
    st = dict(st, stages=stages)
    for k in ("opts", "halt"):
        if st.get(k) is not None and not isinstance(st[k], dict):
            st[k] = None
    return st


def planned_skips(o):
    """Stages the owner chose to skip, from a state's opts (skip_stages may hold one comma-joined string)."""
    out = []
    if not isinstance(o, dict):
        return out
    sk = o.get("skip_stages")
    for x in ([sk] if isinstance(sk, str) else (sk if isinstance(sk, list) else [])):
        out += [n.strip() for n in str(x).split(",") if n.strip()]
    if o.get("quick"):
        out += ["brochures", "text", "saved"]
    return out


def good_label(x):
    return isinstance(x, str) and bool(LABEL_RE.match(x)) and x.strip(".") != ""


class Bad(Exception):
    def __init__(self, status, msg, **extra):
        Exception.__init__(self, msg)
        self.status, self.msg, self.extra = status, msg, extra


# ------------------------------------------------------------------ reading state
def _read_json(p, default=None):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def tail(path, n=200):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > 400000:
                f.seek(size - 400000)
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    return data.splitlines()[-n:]


def parse_specs_log(path, max_models=None):
    """Progress of the specs sub-run from its run.log: total from the `[discover] {json}` line, done = distinct models with an
    `[extract] <Make> <Model>: N versions` line. Returns None when there is no usable log yet."""
    if not os.path.exists(path):
        return None
    total, done, cur = None, set(), None
    with open(path, errors="replace") as f:
        for line in f:
            m = re.search(r"\[discover\] (\{.*\})\s*$", line)
            if m:
                try:
                    d = json.loads(m.group(1))
                    total = int(d.get("EXISTING", 0)) + int(d.get("NEW_MODEL", 0))
                except ValueError:
                    pass
                continue
            m = re.search(r"\[extract\] (.+?): (\d+) versions", line)
            if m:
                done.add(m.group(1))
                cur = m.group(1)
    if total is not None and max_models:
        total = min(total, int(max_models))
    return {"total": total, "done": len(done), "current": cur}


def _secs_since(iso):
    try:
        t = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return max(0, int((datetime.now(timezone.utc) - t).total_seconds()))
    except (TypeError, ValueError):
        return None


class Panel:
    def __init__(self, cfg, spawn=None):
        self.cfg, self.token, self.port = cfg, secrets.token_urlsafe(24), None
        self.child, self.child_out = None, None
        self.child_label, self._before = None, set()
        self.spawn = spawn or self._spawn
        self._sha = (None, None)       # ((mtime, size), sha1)
        self._busy = (0, None)         # (checked at, message or None)
        self._jcache = {}
        self._chcache = {}
        self.server = None

    # ---- paths
    @property
    def runs(self):
        return self.cfg["runs_dir"]

    def update_dir(self, label):
        if not label or not good_label(label):
            raise Bad(400, "bad label")
        return os.path.join(self.runs, label)

    def state(self, label):
        return _norm_state(_read_json(os.path.join(self.update_dir(label), "state.json")))

    def state_folders(self):
        """Every folder of runs_dir that has a state.json (an update, whatever its label), newest created first."""
        out = []
        if os.path.isdir(self.runs):
            for d in os.listdir(self.runs):
                st = _norm_state(_read_json(os.path.join(self.runs, d, "state.json")))
                if st is not None:
                    out.append((st.get("created") or "", os.path.getmtime(os.path.join(self.runs, d, "state.json")), d))
        out.sort(reverse=True)
        return [d for _, _, d in out]

    def latest_label(self):
        f = self.state_folders()
        return f[0] if f else None

    def child_update_label(self):
        """Label of the update this panel spawned, while its child is alive (a custom --label is not an update_* name)."""
        if not self.child_alive():
            return None
        if self.child_label:
            return self.child_label
        new = [d for d in self.state_folders() if d not in self._before]
        return new[0] if new else None

    def child_alive(self):
        return bool(self.child and self.child.poll() is None)

    def active(self):
        """(lock, label of the active update or None)."""
        lk = runlock.current(self.cfg)
        label = None
        if lk and lk.get("cmd") == "kbpipe update" and lk.get("label") and good_label(lk["label"]) \
                and os.path.exists(os.path.join(self.runs, lk["label"], "state.json")):
            label = lk["label"]
        return lk, label

    # ---- /api/status
    def kb_sha(self):
        db = self.cfg["prod_db"]
        try:
            st = os.stat(db)
        except OSError:
            return None
        key = (st.st_mtime, st.st_size)
        if self._sha[0] != key:
            try:
                self._sha = (key, kb.sha1(db))
            except OSError:
                return None
        return self._sha[1]

    def kb_busy(self):
        now = time.time()
        if now - self._busy[0] > 5:
            try:
                kb.check_free(self.cfg["prod_db"])
                msg = None
            except kb.Stop as e:
                msg = str(e)
            self._busy = (now, msg)
        return self._busy[1]

    def changelog(self):
        try:
            heads = [l.strip() for l in open(self.cfg["changelog"], errors="replace") if l.startswith("## ")]
        except OSError:
            return None
        if not heads:
            return None
        h = heads[-1][3:]
        m = re.search(r"\d{4}-\d{2}-\d{2}", h)
        return {"heading": h, "date": m.group(0) if m else None}

    def llm_usage(self):
        p = os.path.join(self.cfg["cache_dir"], "llm_budget.json")
        try:
            st = _read_json(p, {}) if os.path.exists(p) else {}
            if not isinstance(st, dict):
                return None
            day = time.strftime("%Y-%m-%d", time.gmtime())
            out = []
            for name, spec in sorted(self.cfg["llm"]["backends"].items()):
                if spec.get("kind") == "mock":
                    continue
                out.append({"backend": name, "model": spec.get("model"), "used": int(st.get("%s/%s" % (name, day), 0)),
                            "limit": spec.get("daily_calls")})
            return out
        except Exception:
            return None

    def status(self):
        lk, label = self.active()
        return {"kb_sha1": self.kb_sha(), "kb_busy": self.kb_busy(), "changelog": self.changelog(), "llm": self.llm_usage(),
                "lock": lk, "active_label": label, "child_alive": self.child_alive(), "latest_label": self.child_update_label() or self.latest_label()}


    # ---- read-only facts from the run files (the panel never opens the KB)
    def _jread(self, path):
        """A run file's JSON, cached by (mtime, size) so the 2 s poll does not re-read big files."""
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = (st.st_mtime, st.st_size)
        hit = self._jcache.get(path)
        if hit and hit[0] == key:
            return hit[1]
        v = _read_json(path)
        if len(self._jcache) > 300:
            self._jcache.clear()
        self._jcache[path] = (key, v)
        return v

    def run_facts(self):
        """One dict per folder of runs_dir that has a run.json (a sub-run or a plain run), newest first."""
        out = []
        if os.path.isdir(self.runs):
            for d in os.listdir(self.runs):
                path = os.path.join(self.runs, d, "run.json")
                rj = self._jread(path)
                if not isinstance(rj, dict):
                    if os.path.exists(path):      # there, but not readable as an object: counted as unknown, never silently left out
                        out.append({"label": d, "started": "", "before": None, "after": None, "verify": None, "batches": [], "write": None,
                                    "stopped": "", "gates": None, "unreadable": True})
                    continue
                w = rj.get("write") if isinstance(rj.get("write"), dict) else None
                v = rj.get("verify") if isinstance(rj.get("verify"), dict) else {}
                out.append({"label": d, "started": rj["started"] if isinstance(rj.get("started"), str) else "", "before": rj.get("coverage_before"), "after": rj.get("coverage_after"),
                            "verify": v.get("overall") if isinstance(v.get("overall"), dict) else None,
                            "batches": rj.get("verify_batches") if isinstance(rj.get("verify_batches"), list) else [],
                            "write": w, "stopped": rj.get("stopped") if isinstance(rj.get("stopped"), str) else "",
                            "gates": ((rj.get("stage") or {}).get("gates") if isinstance(rj.get("stage"), dict) else None), "unreadable": False})
        out.sort(key=lambda f: f["started"], reverse=True)
        return out

    @staticmethod
    def write_failed(f):
        """A write was attempted and did not finish cleanly: write.promote raised, which the pipeline records as `write stopped: ...`."""
        return f["stopped"].startswith("write stopped")

    def write_record(self, facts=None):
        facts = self.run_facts() if facts is None else facts
        wrote = [f for f in facts if f["write"]]
        return {"writes": len(wrote), "verified": sum(1 for f in wrote if f["write"].get("sha1_after")),
                "failed": sum(1 for f in facts if self.write_failed(f)), "unknown": sum(1 for f in facts if f.get("unreadable"))}

    def overview(self):
        """The proof numbers for the page header. Every field comes from run files in runs_dir and is left out when it is not there."""
        facts = self.run_facts()
        out = {}
        for f in facts:                      # newest run that has a coverage block; its coverage_after wins over its coverage_before
            wrote = bool(f["write"] and f["write"].get("sha1_after"))
            c = f["after"] if wrote and isinstance(f["after"], dict) and isinstance(f["after"].get("variants"), int) else f["before"]
            if isinstance(c, dict) and isinstance(c.get("variants"), int) and not isinstance(c.get("variants"), bool):
                out["variants"] = {"n": c["variants"], "models": c.get("models") if isinstance(c.get("models"), int) else None,
                                   "makes": c.get("makes") if isinstance(c.get("makes"), int) else None, "run": f["label"], "at": f["started"] or None,
                                   "which": "after" if (wrote and c is f["after"]) else "before"}
                break
        for f in facts:
            v = f["verify"]
            if v and isinstance(v.get("n"), int) and v["n"] > 0 and isinstance(v.get("match"), int):
                out["agreement"] = {"n": v["n"], "match": v["match"], "mismatch": v.get("mismatch") if isinstance(v.get("mismatch"), int) else None,
                                    "pct": round(100.0 * v["match"] / v["n"], 1), "run": f["label"], "at": f["started"] or None}
                break
        updates = []
        for d in self.state_folders():
            st = self.state(d)
            if isinstance(st, dict) and isinstance(st.get("stages"), dict):
                updates.append((d, st))
        best = None
        for d, st in updates:
            info = summarize_update(st)
            if info["tone"] != "ok":
                continue
            fin = [e.get("finished") for e in st["stages"].values() if isinstance(e.get("finished"), str)]
            at = max(fin) if fin else (st.get("created") if isinstance(st.get("created"), str) else None)
            if at and (best is None or at > best["at"]):
                best = {"label": d, "at": at, "mode": info["mode"]}
        if best:
            out["last_refresh"] = best
        if updates or facts:
            rec = self.write_record(facts)
            rec["runs"] = len(updates)
            if os.path.isdir(self.runs):          # a state.json that is there but unusable is unknown too
                rec["unknown"] += sum(1 for d in os.listdir(self.runs) if os.path.exists(os.path.join(self.runs, d, "state.json"))
                                      and _norm_state(_read_json(os.path.join(self.runs, d, "state.json"))) is None)
            out["writes"] = rec
        return out

    def run_gates(self, label):
        """Safety-gate facts of one update from its sub-runs' run.json, kept per stage: numbers cross-checked, every write record, every
        failed write (named by its stage), and verify batches that did not run. Fields of the wrong type are ignored."""
        verify = {"n": 0, "match": 0, "mismatch": 0}
        seen, unverified, writes, failures, gates_ok, unreadable = False, 0, [], [], None, []
        for name in ("specs", "brochures", "reviews", "text", "saved", "audit"):
            path = os.path.join(self.runs, "%s_%s" % (label, name), "run.json")
            rj = self._jread(path)
            if not isinstance(rj, dict):
                if os.path.exists(path):
                    unreadable.append(name)
                continue
            batches = rj.get("verify_batches") if isinstance(rj.get("verify_batches"), list) else []
            for b in batches:
                o = b.get("overall") if isinstance(b, dict) else None
                if isinstance(o, dict) and isinstance(o.get("n"), int) and not (isinstance(b, dict) and b.get("error")):
                    seen = True
                    verify["n"] += o["n"]
                    verify["match"] += o["match"] if isinstance(o.get("match"), int) else 0
                    verify["mismatch"] += o["mismatch"] if isinstance(o.get("mismatch"), int) else 0
                else:
                    unverified += 1
            w = rj.get("write")
            if isinstance(w, dict):
                writes.append({"stage": name, "sha1_before": w.get("sha1_before"), "sha1_after": w.get("sha1_after"),
                               "backup": os.path.basename(str(w["backup"])) if w.get("backup") else None,
                               "integrity_check": w.get("integrity_check"), "prod_equals_staging": w.get("prod_equals_staging"),
                               "rows": w.get("rows") if isinstance(w.get("rows"), int) else None})
            if isinstance(rj.get("stopped"), str) and rj["stopped"].startswith("write stopped"):
                failures.append({"stage": name, "message": rj["stopped"][:200]})
            stg = rj.get("stage")
            if isinstance(stg, dict) and isinstance(stg.get("gates"), dict) and stg["gates"]:
                ok = all(isinstance(g, dict) and g.get("ok") is True for g in stg["gates"].values())
                gates_ok = ok if gates_ok is None else (gates_ok and ok)
        return {"verify": verify if seen else None, "unverified_batches": unverified, "writes": writes, "failures": failures,
                "write": writes[0] if writes else None, "unreadable": unreadable,
                "write_failed": ("%s: %s" % (SHORT_OF.get(failures[0]["stage"], failures[0]["stage"]), failures[0]["message"])) if failures else None,
                "gates_ok": gates_ok}

    def _change_rows(self, full):
        """(first 5 change lines, total) of one change-set file, cached by (mtime, size); the parsed file is not kept. None if too large."""
        st = os.stat(full)
        key = (st.st_mtime, st.st_size)
        hit = self._chcache.get(full)
        if hit and hit[0] == key:
            return hit[1]
        if st.st_size > READ_CAP:
            val = None
        else:
            cs = _read_json(full)
            rows, total = [], 0
            for o in (cs.get("ops") if isinstance(cs, dict) and isinstance(cs.get("ops"), list) else []):
                t = _op_text(o)
                if t:
                    total += 1
                    if len(rows) < 5:
                        rows.append(t)
            val = (rows, total)
        if len(self._chcache) > 100:
            self._chcache.clear()
        self._chcache[full] = (key, val)
        return val

    def changes(self, label):
        """The first 5 changes a run staged or wrote, from its sub-runs' changeset.json (or the review file's headings when there is no
        change-set). Paths are built from the validated label and fixed names, and must stay inside runs_dir. None when there is no file;
        a file over the size cap gives {"too_large": True} with its link."""
        if not label or not good_label(label):
            return None
        root = os.path.realpath(self.runs)
        rows, total, file, big = [], 0, None, None

        def inside(path):
            full = os.path.realpath(path)
            return full if os.path.commonpath([root, full]) == root and os.path.isfile(full) else None
        for name in ("specs", "brochures", "reviews", "text"):
            full = inside(os.path.join(self.runs, "%s_%s" % (label, name), "changeset.json"))
            if not full:
                continue
            got = self._change_rows(full)
            if got is None:
                big = big or full
                continue
            for t in got[0]:
                if len(rows) < 5:
                    rows.append(t)
            total += got[1]
            if got[1] and file is None:
                file = full
        if not rows and big:
            return {"rows": [], "total": None, "file": big, "too_large": True}
        if not rows:
            for r in sorted(glob.glob(os.path.join(self.runs, "%s_specs" % label, "REVIEW_*.md"))):
                full = inside(r)
                if not full or os.path.getsize(full) > READ_CAP:
                    continue
                try:
                    heads = [l[3:].strip() for l in open(full, errors="replace") if l.startswith("## ")]
                except OSError:
                    continue
                rows, total, file = ["Needs your decision: " + h[:140] for h in heads[:5]], len(heads), full
                break
        return {"rows": rows, "total": total, "file": file} if rows else None

    # ---- /api/progress
    def progress(self, label=None):
        lk, active = self.active()
        label = label or active or self.child_update_label() or self.latest_label()
        if not label:
            return {"label": None, "phases": PHASES, "stage_info": STAGE_INFO}
        st = self.state(label)
        if st is None:
            raise Bad(404, "no such update")
        stages = []
        for name, e in sorted((st.get("stages") or {}).items(), key=lambda kv: kv[1].get("num", 99)):
            info = STAGE_INFO.get(name) or {}
            chips = []
            if e.get("status") in ("done", "stopped_on_limit"):
                checked = None
                if name in ("reviews", "text"):
                    checked = (parse_inner(os.path.join(self.runs, "%s_%s" % (label, name), "run.log"), name) or {}).get("total")
                chips = stage_chips(name, e.get("data"), checked)
            warns = [w for w in (e.get("warnings") if isinstance(e.get("warnings"), list) else []) if isinstance(w, str)][:6]
            stages.append({"num": e.get("num"), "name": name, "title": e.get("title"), "status": e.get("status"),
                           "started": e.get("started"), "finished": e.get("finished"), "seconds": e.get("seconds"),
                           "result": _plain_result(e.get("result")), "kb_sha1_before": e.get("kb_sha1_before"),
                           "kb_sha1_after": e.get("kb_sha1_after"), "run_dir": e.get("run_dir"),
                           "phase": info.get("phase"), "short": info.get("short"), "desc": info.get("desc"),
                           "markers": info.get("markers", []), "chips": chips, "warnings": warns})
        running = next((s for s in stages if s["status"] == "running"), None)
        inner, sublog = None, None
        if running:
            sub = os.path.join(self.runs, "%s_%s" % (label, running["name"]), "run.log")
            if os.path.exists(sub):
                sublog = sub
            inner = {"stage": running["name"], "elapsed": _secs_since(running["started"]), "last_line": (tail(sub, 1) or [None])[0] if sublog else None,
                     "stop_scope": "model" if running["name"] in MODEL_STOP_STAGES else "stage"}
            if sublog:
                inner.update(parse_inner(sub, running["name"], (st.get("opts") or {}).get("max_models")))
            if inner.get("phase") in (None, "models"):
                inner["eta_seconds"] = eta_seconds(inner.get("done"), inner.get("total"), inner.get("elapsed"))
        if sublog:
            log = tail(sublog, 200)
        else:
            outs = sorted(glob.glob(os.path.join(self.runs, "panel", "*.out")))
            log = tail(self.child_out if (self.child_out and self.child_alive()) else (outs[-1] if outs else ""), 200) if (outs or self.child_out) else []
        d = os.path.join(self.runs, label)
        summ = os.path.join(d, "UPDATE_SUMMARY.md")
        review = None
        for n in ("specs",):
            r = sorted(glob.glob(os.path.join(self.runs, "%s_%s" % (label, n), "REVIEW_*.md")))
            if r:
                review = r[0]
        summ_info = summarize_update(st)
        return {"label": st.get("label"), "created": st.get("created"), "opts": st.get("opts"), "halt": st.get("halt"),
                "kb_sha1_start": st.get("kb_sha1_start"), "stages": stages, "inner": inner, "log": log,
                "phases": PHASES, "stage_info": STAGE_INFO, "elapsed_run": _secs_since(st.get("created")),
                "summary_info": summ_info,
                "active": label == active, "stop_requested": os.path.exists(os.path.join(d, update.STOP_FILE)),
                "summary_path": summ if os.path.exists(summ) else None, "review_path": review,
                "gates": self.run_gates(label), "changes": self.changes(label)}

    # ---- /api/history
    def history(self):
        """One row per update; the `<label>_<stage>` sub-runs of an update are folded into its row (listed in "sub_runs").
        A sub-run whose update folder is gone is still listed, marked "sub_run": true."""
        rows, runs_rows, updates = [], [], set()
        if os.path.isdir(self.runs):
            for d in os.listdir(self.runs):
                p = os.path.join(self.runs, d)
                st = _norm_state(_read_json(os.path.join(p, "state.json")))
                if st is not None:
                    o = st.get("opts") if isinstance(st.get("opts"), dict) else {}
                    stg = sorted((st.get("stages") or {}).values(), key=lambda e: e.get("num", 99))
                    ends = [e.get("kb_sha1_after") for e in stg if e.get("kb_sha1_after")]
                    pend = [e for e in stg if e.get("status") in ("pending", "running") and e.get("num") != 13]
                    summ = os.path.join(p, "UPDATE_SUMMARY.md")
                    info = summarize_update(st)
                    updates.add(d)
                    halt = st.get("halt") or {}
                    fin = [t for t in (e.get("finished") for e in stg) if t]
                    dur = None
                    try:
                        if fin and st.get("created"):
                            fmt = "%Y-%m-%dT%H:%M:%SZ"
                            dur = max(0, int((datetime.strptime(max(fin), fmt) - datetime.strptime(st["created"], fmt)).total_seconds()))
                    except (TypeError, ValueError):
                        dur = None
                    grid = []
                    for n, e in sorted((st.get("stages") or {}).items(), key=lambda kv: kv[1].get("num", 99)):
                        k = e.get("status")
                        if k == "pending" and halt.get("kind") == "stopped_by_owner" and halt.get("stage") == n:
                            k = "stopped"
                        elif k == "pending" and n in planned_skips(o):
                            k = "skipped"
                        grid.append({"num": e.get("num"), "name": n, "status": k})
                    rows.append({"kind": "update", "label": d, "created": st.get("created"),
                                 "mode": ("look-only" if o.get("no_write") else "write") + (", quick" if o.get("quick") else ""),
                                 "mode_word": "Look only" if o.get("no_write") else "Writes",
                                 "status": (st.get("halt") or {}).get("kind") or ("incomplete" if pend else "finished"),
                                 "outcome": info["outcome"], "tone": info["tone"], "kb_unchanged": info["kb_unchanged"],
                                 "kb_start": st.get("kb_sha1_start"), "kb_end": ends[-1] if ends else None, "sub_runs": [],
                                 "summary": summ if os.path.exists(summ) else None, "duration": dur, "totals": info["totals"],
                                 "wrote": any(isinstance(e.get("data"), dict) and bool(e["data"].get("wrote")) for e in stg), "write_failed": False,
                                 "grid": grid})
                    continue
                rj = self._jread(os.path.join(p, "run.json"))
                if isinstance(rj, dict):
                    summ = os.path.join(p, "RUN_SUMMARY.md")
                    w = rj.get("write") if isinstance(rj.get("write"), dict) else {}
                    stopped = rj["stopped"] if isinstance(rj.get("stopped"), str) else ""
                    runs_rows.append({"kind": "run", "label": d, "created": rj["started"] if isinstance(rj.get("started"), str) else None, "mode": "run",
                                      "status": ("staged only (no write)" if "--no-write" in stopped else "stopped") if stopped and not w else "ok", "kb_start": rj.get("sha1_before"),
                                      "kb_end": w.get("sha1_after") or rj.get("sha1_before"), "summary": summ if os.path.exists(summ) else None})
        by_label = {r["label"]: r for r in rows}
        facts = {f["label"]: f for f in self.run_facts()}
        for r in runs_rows:
            m = SUB_RUN_RE.match(r["label"])
            if m and m.group("parent") in updates:
                parent = by_label[m.group("parent")]
                parent["sub_runs"].append(r["label"])
                f = facts.get(r["label"])
                if f and f["write"]:
                    parent["wrote"] = True
                if f and self.write_failed(f):
                    parent["write_failed"] = True
                continue
            r["sub_run"] = bool(m)
            r["mode_word"] = "Sub-run" if m else "Run"
            r["outcome"] = r["status"]
            rows.append(r)
        rows.sort(key=lambda r: r.get("created") or "", reverse=True)
        ups = [r for r in rows if r["kind"] == "update"]
        rec = self.write_record(list(facts.values()))
        summary = {"runs": len(ups), "wrote": sum(1 for r in ups if r["wrote"]), "failed_writes": rec["failed"],
                   "writes": rec["writes"], "all_verified": rec["verified"] == rec["writes"] and not rec["unknown"],
                   "unknown": rec["unknown"]} if ups else None
        return {"rows": rows, "summary": summary}

    # ---- /file
    def file(self, path):
        root = os.path.realpath(self.runs)
        full = os.path.realpath(path if os.path.isabs(path) else os.path.join(self.runs, path))
        if os.path.commonpath([root, full]) != root or os.path.splitext(full)[1] not in (".md", ".log", ".json") or not os.path.isfile(full):
            raise Bad(403, "not allowed")
        with open(full, "rb") as f:
            return f.read()

    # ---- starting
    def _spawn(self, args, out_path):
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        out = open(out_path, "ab")
        p = subprocess.Popen([sys.executable, "-m", "kbpipe"] + args, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=dict(os.environ))
        out.close()
        return p

    def _check_free(self):
        if runlock.current(self.cfg) or self.child_alive():
            raise Bad(409, "a kbpipe run is already going")

    def _launch(self, tag, args, writes, body, label=None):
        cmdline = "./bin/kbpipe " + " ".join(args)
        if writes and body.get("confirm") is not True:
            raise Bad(428, "this run can write the production KB; confirmation needed", command=cmdline, kb_sha1=self.kb_sha(), may_do=may_do(tag),
                      db_path=self.cfg["prod_db"])   # the path from the config only; the KB is not opened
        self._check_free()
        out_path = os.path.join(self.runs, "panel", "%s_%s.out" % (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), tag))
        self.child_out = out_path
        self.child_label = label
        self._before = set(self.state_folders())
        self.child = self.spawn(args, out_path)
        return {"command": cmdline, "pid": getattr(self.child, "pid", None), "out": out_path, "label": label}

    def start(self, body):
        if set(body) - {"preset", "options", "confirm"}:
            raise Bad(400, "unknown key")
        preset, opt = body.get("preset"), body.get("options") or {}
        if preset not in PRESETS:
            raise Bad(400, "unknown preset")
        if not isinstance(opt, dict) or set(opt) - OPTION_KEYS:
            raise Bad(400, "unknown option")
        args = ["update"] + PRESETS[preset]
        mm = opt.get("max_models")
        if mm is not None:
            if isinstance(mm, bool) or not isinstance(mm, int) or not 1 <= mm <= 500:
                raise Bad(400, "max_models must be 1 to 500")
            args += ["--max-models", str(mm)]
        sk = opt.get("skip_stages")
        if sk:
            names = {s.name for s in update.default_stages()}
            if not isinstance(sk, list) or any(not isinstance(x, str) or x not in names for x in sk):
                raise Bad(400, "unknown stage in skip_stages")
            args += ["--skip-stages", ",".join(sk)]
        for k in ("no_pr", "no_verify"):
            if opt.get(k) is not None and not isinstance(opt[k], bool):
                raise Bad(400, "%s must be true or false" % k)
            if opt.get(k):
                args.append("--" + k.replace("_", "-"))
        lb = opt.get("label")
        if lb is not None:
            if not good_label(lb):
                raise Bad(400, "bad label")
            if os.path.exists(os.path.join(self.runs, lb)):
                raise Bad(400, "label already used: %s" % lb)
            args += ["--label", lb]
        return self._launch(preset, args, preset != "look", body, label=lb)

    def resume(self, body):
        if set(body) - {"label", "confirm"}:
            raise Bad(400, "unknown key")
        label = body.get("label") or self.latest_label()
        if not label:
            raise Bad(400, "nothing to resume")
        st = self.state(label)
        if st is None:
            raise Bad(404, "no such update")
        args = ["update", "--resume", "--label", label]
        return self._launch("resume", args, not (st.get("opts") or {}).get("no_write"), body, label=label)  # --no-pr still writes the KB

    def redo_export(self, body):
        if set(body) - {"label", "confirm"}:
            raise Bad(400, "unknown key")
        label = body.get("label")
        st = self.state(label)
        if st is None:
            raise Bad(404, "no such update")
        o = st.get("opts") or {}
        args = ["update", "--resume", "--redo", "export", "--label", label]
        return self._launch("redo_export", args, not o.get("no_write"), body, label=label)   # --resume also runs every stage not done: it can write the KB even with --no-pr

    def stop(self):
        _, label = self.active()
        if not label:
            raise Bad(409, "no update is running")
        p = os.path.join(self.update_dir(label), update.STOP_FILE)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"requested": update.utc(), "by": "panel"}, f)
        os.replace(tmp, p)
        return {"label": label, "stop_requested": True}


# ------------------------------------------------------------------ http
def make_handler(panel):
    class H(BaseHTTPRequestHandler):
        server_version = "kbpipe-panel"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or ctype == "application/json" else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _origin_ok(self):
            allowed = {"127.0.0.1:%d" % panel.port, "localhost:%d" % panel.port}
            if self.headers.get("Host") not in allowed:
                return False
            o = self.headers.get("Origin")
            return o is None or o in {"http://" + a for a in allowed}

        def _token_ok(self, tok):
            return bool(tok) and hmac.compare_digest(str(tok), panel.token)

        def _route(self, method):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if not self._origin_ok():
                return self._send(403, {"error": "forbidden"})
            try:
                if method == "GET" and u.path == "/":
                    return self._send(200, PAGE.replace("__TOKEN__", panel.token).replace("__STAGES__", STAGE_DEFS).encode(), "text/html")
                if method == "GET" and u.path == "/file":
                    if not self._token_ok(q.get("token")):
                        return self._send(403, {"error": "forbidden"})
                    return self._send(200, panel.file(q.get("path", "")), "text/plain")
                if not u.path.startswith("/api/"):
                    return self._send(404, {"error": "not found"})
                if not self._token_ok(self.headers.get("X-Panel-Token")):
                    return self._send(403, {"error": "forbidden"})
                if method == "GET":
                    if u.path == "/api/status":
                        return self._send(200, panel.status())
                    if u.path == "/api/progress":
                        return self._send(200, panel.progress(q.get("label")))
                    if u.path == "/api/history":
                        return self._send(200, panel.history())
                    if u.path == "/api/overview":
                        return self._send(200, panel.overview())
                    return self._send(404, {"error": "not found"})
                cl = self.headers.get("Content-Length")
                if cl is None or not cl.isdigit():
                    return self._send(400, {"error": "Content-Length must be a non-negative integer"})
                n = int(cl)
                if n > 4096:
                    return self._send(413, {"error": "body too large"})
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return self._send(400, {"error": "body must be JSON"})
                if not isinstance(body, dict):
                    return self._send(400, {"error": "body must be a JSON object"})
                if u.path == "/api/start":
                    return self._send(200, panel.start(body))
                if u.path == "/api/resume":
                    return self._send(200, panel.resume(body))
                if u.path == "/api/redo-export":
                    return self._send(200, panel.redo_export(body))
                if u.path == "/api/stop":
                    return self._send(200, panel.stop())
                if u.path == "/api/quit":
                    self._send(200, {"ok": True})
                    threading.Thread(target=panel.server.shutdown, daemon=True).start()
                    return
                return self._send(404, {"error": "not found"})
            except Bad as e:
                return self._send(e.status, dict(e.extra, error=e.msg))
            except Exception as e:   # never take the server down
                return self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")
    return H


def serve(cfg, port=8765, open_browser=True, echo=print, panel=None):
    panel = panel or Panel(cfg)
    srv = None
    for p in (port, 0):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), make_handler(panel))
            break
        except OSError:
            continue
    panel.server, panel.port = srv, srv.server_address[1]
    url = "http://127.0.0.1:%d/" % panel.port
    echo("kbpipe panel: %s   (Ctrl-C to stop the panel; a run that is going keeps running)" % url)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


# ------------------------------------------------------------------ the page
PAGE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CarRec knowledge-base pipeline</title>
<style>
:root{color-scheme:light;
  --font:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --bg:#f7f5f0;--surface:#fff;--surface-2:#efebe3;--ink:#17181c;--ink-2:#44474f;--ink-3:#5b5e66;--line:#e2ddd2;--line-strong:#cbc5b8;--field:#8a8477;
  --accent:#b4410f;--accent-hover:#983509;--accent-ink:#fff;--accent-soft:#fbeadf;--accent-text:#933208;
  --good:#1d6b40;--good-soft:#e1f1e7;--good-ink:#fff;--warn:#6e5410;--warn-soft:#f6f0e1;--warn-line:#a37f1c;--danger:#a3241c;--danger-soft:#fbe6e3;
  --focus:#1f5fd6;--neutral:#666970;--btn:#17181c;--btn-ink:#f7f5f0;--btn-hover:#34363c;--pulse:rgb(180 65 15/.28)}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;
  --bg:#121316;--surface:#1b1d21;--surface-2:#25272c;--ink:#f2f0eb;--ink-2:#cdc9c1;--ink-3:#a29f97;--line:#2e3036;--line-strong:#44474e;--field:#7a7d85;
  --accent:#f08a4b;--accent-hover:#f5a271;--accent-ink:#1c0e05;--accent-soft:rgb(240 138 75/.14);--accent-text:#f6ad80;
  --good:#6fd09b;--good-soft:rgb(111 208 155/.13);--good-ink:#06210f;--warn:#e8cf8c;--warn-soft:rgb(230 196 110/.12);--warn-line:#a68a3e;--danger:#f3a097;--danger-soft:rgb(243 160 151/.12);
  --focus:#8fb4ff;--neutral:#9a9da5;--btn:#f2f0eb;--btn-ink:#17181c;--btn-hover:#d8d4cb;--pulse:rgb(240 138 75/.34)}}
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font);font-size:.9375rem;font-weight:400;line-height:1.5;font-variant-numeric:tabular-nums;caret-color:var(--accent);-webkit-font-smoothing:antialiased}
::selection{background:var(--accent-soft);color:var(--ink)}
*{scrollbar-color:var(--line-strong) transparent}
h1,h2,h3,p,ul,ol,dl,dd{margin:0}ul,ol{padding:0;list-style:none}
h1,h2,h3{text-wrap:balance}p{text-wrap:pretty}
a{color:var(--accent-text);text-underline-offset:.2em}a:hover{color:var(--accent-hover)}
button,input,select{font:inherit;color:inherit}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px;border-radius:6px}
code,.mono{font-family:var(--mono);font-size:.8125rem}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.ic{width:1em;height:1em;flex:none;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;vertical-align:-.15em}
.wrap{max-width:1240px;margin:0 auto;padding:0 24px}
.small{font-size:.8125rem}.muted{color:var(--ink-2)}
/* hero */
header{border-bottom:1px solid var(--line)}
.herotop{display:flex;gap:24px;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;padding-top:24px}
h1{font-size:1.5rem;font-weight:700;letter-spacing:-.01em;line-height:1.25}
.purpose{margin-top:6px;color:var(--ink-2);max-width:68ch}
.heroact{display:flex;gap:12px;align-items:center}
.kbline{margin-top:8px;color:var(--ink-2);font-size:.8125rem}
.proof{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px 32px;margin:20px 0 4px}
.proof[hidden]{display:none}
.stat{display:flex;flex-direction:column-reverse;justify-content:flex-end;gap:2px}
.stat dd{font-size:1.5rem;font-weight:700;line-height:1.2;letter-spacing:-.01em}
.stat dt{font-size:.8125rem;color:var(--ink-2);line-height:1.35}
nav{display:flex;gap:4px;margin-top:12px}
nav button{background:none;border:0;border-bottom:3px solid transparent;padding:8px 16px;min-height:40px;color:var(--ink-2);cursor:pointer;border-radius:6px 6px 0 0;font-weight:600}
nav button:hover{color:var(--ink);background:var(--surface-2)}
nav button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--accent)}
main{padding:24px 0 64px}
[hidden]{display:none!important}
.banner{background:var(--danger-soft);color:var(--danger);border:1px solid var(--danger);border-radius:10px;padding:10px 14px;margin:0 0 16px}
h2{font-size:1.125rem;font-weight:700;line-height:1.3}
/* buttons and fields */
.btn{display:inline-flex;gap:8px;align-items:center;justify-content:center;border:1px solid var(--field);background:var(--surface);border-radius:10px;padding:8px 16px;min-height:40px;cursor:pointer;font-weight:600}
.btn:hover{background:var(--surface-2)}
.btn.primary{background:var(--btn);border-color:var(--btn);color:var(--btn-ink)}
.btn.primary:hover{background:var(--btn-hover)}
.btn.calm{background:var(--good);border-color:var(--good);color:var(--good-ink)}
.btn.warnbtn{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.btn.warnbtn:hover{background:var(--accent-hover)}
.btn:disabled{opacity:.55;cursor:not-allowed}
.btn:active,.pill:active{transform:scale(.97)}
@media (prefers-reduced-motion:reduce){.btn:active,.pill:active{transform:none}}
@media (pointer:coarse){.pill,.linkbtn,.ck,details summary,#links a{min-height:44px}#links a{display:inline-flex;align-items:center}}
.linkbtn{background:none;border:0;padding:2px 4px;min-height:24px;color:var(--accent-text);cursor:pointer;text-decoration:underline;text-underline-offset:.2em;font-weight:600}
.row{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
input[type=text],input[type=number]{padding:8px 10px;min-height:40px;border:1px solid var(--field);border-radius:8px;background:var(--surface);max-width:280px}
input[type=checkbox],input[type=radio]{width:18px;height:18px;margin:0;accent-color:var(--accent);flex:none}
.ck{display:flex;gap:8px;align-items:center;min-height:28px;cursor:pointer}
.hint{color:var(--ink-2);font-size:.8125rem}
.risk{display:flex;gap:6px;align-items:flex-start;color:var(--warn);font-size:.8125rem;margin:0 0 0 26px}
.risk .ic{margin-top:.2em}
/* layout of the Run view */
.runlayout{display:grid;gap:24px;grid-template-columns:minmax(0,1fr)}
@media (min-width:900px){.runlayout{grid-template-areas:"card" "rail" "stages" "side"}
  #railwrap{grid-area:rail}#runcard{grid-area:card}#stagescol{grid-area:stages}#sidecol{grid-area:side}}
@media (min-width:1200px){.runlayout{grid-template-columns:minmax(0,1.65fr) minmax(0,1fr);grid-template-areas:"card side" "rail side" "stages side";grid-template-rows:auto auto 1fr;align-items:start}}
#railwrap{container-type:inline-size}
.sidecard{border-top:1px solid var(--line);padding-top:16px;margin-bottom:24px}
.sidecard h2{margin-bottom:10px}
/* run card */
#runcard{border:1px solid var(--line-strong);border-radius:14px;background:var(--surface);padding:24px}
.cardtop{display:flex;gap:12px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.badge{display:inline-flex;gap:8px;align-items:center;padding:4px 12px;border-radius:99px;font-size:.8125rem;font-weight:700;border:1px solid}
.badge.look{background:var(--good-soft);color:var(--good);border-color:var(--good)}
.badge.write{background:var(--warn-soft);color:var(--warn);border-color:var(--warn-line)}
.sentence{font-size:2rem;font-weight:600;line-height:1.2;letter-spacing:-.015em;margin-top:14px;overflow-wrap:anywhere;text-wrap:balance}
.sentence:focus{outline:none}
.runid{margin-top:6px;color:var(--ink-2);font-size:.8125rem}
.cardnote{margin-top:10px;color:var(--ink-2);max-width:68ch}
.bar{height:10px;background:var(--surface-2);border-radius:99px;overflow:hidden;margin-top:18px}
.bar i{display:block;height:100%;width:100%;background:var(--accent);border-radius:99px;transform-origin:left center;transform:scaleX(0);transition:transform .6s cubic-bezier(.2,.7,.2,1)}
.times{margin-top:10px;color:var(--ink-2)}
.actions{margin-top:20px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:14px}
.chip{display:inline-block;padding:2px 10px;border-radius:99px;background:var(--surface-2);border:1px solid var(--line);font-size:.8125rem;font-weight:600;color:var(--ink-2)}
.fpline{margin-top:14px;color:var(--ink-2);font-size:.8125rem;overflow-wrap:anywhere}
.viewing{display:flex;gap:10px;align-items:center;margin-bottom:12px;color:var(--ink-2)}
/* flow rail */
.rail{display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}
.rsrc,.rout{display:flex;flex-wrap:wrap;gap:6px 14px;align-content:flex-start}
.rsrc .ic{display:none}
@container (min-width:1000px){.rail{grid-template-columns:128px minmax(0,1fr) 156px;gap:20px}.rsrc,.rout{flex-direction:column;flex-wrap:nowrap;padding-top:32px}.rsrc .ic{display:inline-block}}
.rsrc li,.rout li{display:flex;gap:8px;align-items:center;color:var(--ink-2);font-size:.8125rem;line-height:1.3;font-weight:600}
.rout li small{display:block;font-size:.8125rem;font-weight:400;color:var(--ink-3)}
.rhead{font-size:.8125rem;font-weight:700;color:var(--ink);line-height:30px}
.rflow{display:grid;grid-template-columns:1fr;gap:12px;position:relative}
@container (min-width:700px){.rflow{grid-template-columns:repeat(3,minmax(0,1fr)) 92px minmax(0,1fr);gap:10px}
  .rflow::before{content:"";position:absolute;left:0;right:0;top:15px;height:2px;background:var(--line-strong)}
  .rflow::after{content:"";position:absolute;right:-2px;top:9px;border:7px solid transparent;border-left:9px solid var(--line-strong);border-right:0}}
.rseg h3,.rgate h3{position:relative;display:inline-block;background:var(--bg);padding:0 8px 0 0;font-size:.8125rem;font-weight:700;line-height:30px;color:var(--ink)}
.rseg ol{display:grid;gap:6px;margin-top:6px}
.rgate{text-align:center;position:relative}
.rgate h3{padding:0 6px}
.gate{display:flex;flex-direction:column;align-items:center;gap:4px;margin-top:6px;padding:10px 6px;border:2px solid var(--ink-2);border-radius:12px;background:var(--surface);color:var(--ink)}
.gate .ic{width:28px;height:28px}
.gate small{font-size:.8125rem;line-height:1.25;color:var(--ink-2)}
.gate .gst{overflow-wrap:anywhere;font-size:.8125rem;font-weight:700;line-height:1.25}
.gate[data-s=na]{border-style:dashed}
.gate[data-s=ok]{border-color:var(--good);background:var(--good-soft)}.gate[data-s=ok] .ic{color:var(--good)}
.gate[data-s=bad]{border-color:var(--danger);background:var(--danger-soft)}.gate[data-s=bad] .ic{color:var(--danger)}
.pill{display:grid;grid-template-columns:16px minmax(0,1fr);grid-template-areas:"ic pt" ". pd";column-gap:6px;row-gap:1px;align-items:start;width:100%;min-height:32px;padding:4px 8px;border:1px solid var(--field);border-radius:8px;background:var(--surface);color:var(--ink);text-align:left;cursor:pointer;font-size:.8125rem;line-height:1.25}
.pill:hover{background:var(--surface-2)}
.pill .ic{width:16px;height:16px;grid-area:ic;margin-top:1px}
.pill .pt{grid-area:pt;white-space:normal;overflow-wrap:normal;word-break:normal;hyphens:manual;text-wrap:balance}
#links a,#changeslink a,.viewing a{display:inline-flex;align-items:center;min-height:24px;padding:0 4px}
.pill .pn{color:var(--ink-2);font-weight:700;margin-right:4px}
.pill .pd{grid-area:pd;color:var(--ink-2);font-size:.8125rem;font-variant-numeric:tabular-nums}.pill .pd:empty{display:none}
.pill[data-s=pending] .ic{color:var(--neutral)}
.pill[data-s=done]{background:var(--good-soft);border-color:var(--good)}.pill[data-s=done] .ic{color:var(--good)}
.pill[data-s=running]{border:2px solid var(--accent);padding:3px 7px;background:var(--accent-soft);color:var(--accent-text);font-weight:600;animation:pulse 1.8s ease-in-out infinite}
.pill[data-s=failed]{border-color:var(--danger);background:var(--danger-soft)}.pill[data-s=failed] .ic{color:var(--danger)}
.pill[data-s=stopped],.pill[data-s=stopped_on_limit]{border-color:var(--warn-line);background:var(--warn-soft)}.pill[data-s=stopped] .ic,.pill[data-s=stopped_on_limit] .ic{color:var(--warn)}
.pill[data-s=skipped]{border-style:dashed;background:transparent;color:var(--neutral)}
.pill[data-s=skipped] .pl{text-decoration:line-through}.pill[data-s=skipped] .ic{color:var(--neutral)}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 transparent}50%{box-shadow:0 0 0 4px var(--pulse)}}
@media (prefers-reduced-motion:reduce){.pill[data-s=running]{animation:none}.bar i{transition:none}}
.storytoggle{display:flex;gap:12px;align-items:center;margin-top:12px;flex-wrap:wrap}
.story{display:grid;gap:12px;margin-top:12px;grid-template-columns:minmax(0,1fr)}
@container (min-width:700px){.story{grid-template-columns:repeat(4,minmax(0,1fr))}}
.story li{display:grid;gap:2px;align-content:start;padding-top:10px;border-top:2px solid var(--line-strong)}
.story b{font-weight:700}
.story span{color:var(--ink-2)}
/* stage list */
#stages li{display:grid;grid-template-columns:24px minmax(0,1fr) auto;gap:2px 12px;padding:12px 0;border-bottom:1px solid var(--line);scroll-margin-top:12px}
#stages li:target,#stages li.flash{background:var(--accent-soft);border-radius:8px}
#stages li>.ic{width:22px;height:22px;margin-top:2px}
#stages .t{font-weight:600}#stages .st{color:var(--ink-2)}
#stages .meta{color:var(--ink-2);font-size:.8125rem;text-align:right;white-space:nowrap}
#stages .desc{color:var(--ink-2);margin-top:2px}
#stages .chips{margin-top:6px}
#stages details{margin-top:6px;color:var(--ink-2)}
#stages details summary{cursor:pointer;font-weight:600;min-height:24px;font-size:.8125rem}
#stages details p{margin-top:4px;overflow-wrap:anywhere}
#stages li.fold{grid-template-columns:24px minmax(0,1fr);color:var(--ink-2)}
.warns{margin-top:6px}.warns li{display:flex!important;gap:6px;color:var(--warn);overflow-wrap:anywhere;border:0!important;padding:0!important}
.warns .ic{margin-top:.25em}
.s-pending>.ic,.s-skipped>.ic{color:var(--neutral)}
.s-running>.ic{color:var(--accent-text)}.s-done>.ic{color:var(--good)}.s-failed>.ic{color:var(--danger)}.s-stopped>.ic,.s-stopped_on_limit>.ic{color:var(--warn)}
.stageshead{display:flex;gap:12px;align-items:baseline;justify-content:space-between;margin-bottom:4px}
/* side column */
.gates li{display:grid;grid-template-columns:22px minmax(0,1fr);gap:0 8px;padding:6px 0}
.gates .ic{width:20px;height:20px;margin-top:1px}
.gates .sub{grid-column:2;color:var(--ink-2);font-size:.8125rem;overflow-wrap:anywhere}
.gates [data-s=unk] .ic{color:var(--warn)}.gates [data-s=ok] .ic{color:var(--good)}.gates [data-s=bad] .ic{color:var(--danger)}.gates [data-s=run] .ic{color:var(--accent-text)}
.gates [data-s=wait] .ic,.gates [data-s=na] .ic{color:var(--neutral)}
.gates [data-s=na]>span:nth-child(2){color:var(--ink-2)}
.changes li{padding:4px 0;overflow-wrap:anywhere}
.logd summary{cursor:pointer;font-weight:700;font-size:1.125rem;min-height:28px}
.logbar{display:flex;gap:16px;align-items:center;margin-top:8px}
#log{font-family:var(--mono);font-size:.8125rem;line-height:1.45;background:var(--surface-2);border:1px solid var(--line);border-radius:10px;padding:10px 12px;height:280px;overflow:auto;white-space:pre-wrap;word-break:break-word;margin-top:8px}
#log .bad{color:var(--danger);font-weight:600}
/* history */
.histsum{margin:6px 0 16px;color:var(--ink-2);font-size:1.125rem}
.tablewrap{overflow-x:auto}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:10px 12px 10px 0;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--ink-2);font-weight:600;font-size:.8125rem}
td.when{white-space:nowrap}td.when .linkbtn{padding-left:0}
.grid{display:flex;gap:2px;flex-wrap:nowrap}
.sq{display:inline-flex;width:16px;height:16px;align-items:center;justify-content:center}
.sq .ic{width:16px;height:16px}
.sq[data-s=done]{color:var(--good)}.sq[data-s=failed]{color:var(--danger)}.sq[data-s=stopped],.sq[data-s=stopped_on_limit]{color:var(--warn)}.sq[data-s=pending],.sq[data-s=skipped],.sq[data-s=running]{color:var(--neutral)}
.empty{color:var(--ink-2);padding:16px 0}
/* dialogs and the sheet */
dialog{border:1px solid var(--line-strong);border-radius:14px;background:var(--surface);color:var(--ink);max-width:640px;width:calc(100% - 32px);padding:24px;max-height:calc(100vh - 32px);overflow:auto}
dialog::backdrop{background:color-mix(in srgb,var(--ink) 55%,transparent)}
dialog h2{margin-bottom:12px}
dialog pre{margin:10px 0;padding:10px 12px;background:var(--surface-2);border-radius:8px;white-space:pre-wrap;word-break:break-all}
dialog ul.list{list-style:disc;padding-left:20px;margin:8px 0 16px;color:var(--ink-2)}
dialog p+p{margin-top:10px}
dialog .row.end{justify-content:flex-end;margin-top:16px}
fieldset{border:0;margin:0;padding:0;min-width:0}
legend{padding:0;font-weight:600;margin-bottom:8px}
.presets{display:grid;gap:8px;margin-bottom:16px}
.preset{display:grid;grid-template-columns:18px minmax(0,1fr);gap:4px 12px;padding:14px 16px;border:1px solid var(--field);border-radius:12px;background:var(--surface);cursor:pointer}
.preset b{display:flex;gap:8px;align-items:center;font-weight:700}
.preset .d{grid-column:2;color:var(--ink-2)}
.preset .touch{grid-column:2;color:var(--ink-2);font-size:.8125rem}
.preset.look:has(input:checked){border:2px solid var(--good);background:var(--good-soft);padding:13px 15px}
.preset.write{background:var(--warn-soft)}
.preset.write:has(input:checked){border:2px solid var(--warn-line);padding:13px 15px}
.preset:hover{border-color:var(--ink-2)}
details.more{margin:16px 0;border-top:1px solid var(--line);padding-top:12px}
details.more summary{cursor:pointer;font-weight:600;min-height:28px}
.opts{display:grid;gap:14px;margin-top:12px}
.opts .f{display:grid;gap:4px}
.checks{display:flex;flex-wrap:wrap;gap:2px 20px}
.why{color:var(--warn);margin-top:8px}
@media (max-width:820px){.wrap{padding:0 16px}#stages li{grid-template-columns:24px minmax(0,1fr)}#stages .meta{grid-column:2;text-align:left}}
@media (max-width:600px){.sentence{font-size:1.5rem}#runcard{padding:16px}}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<symbol id="i-pending" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/></symbol>
<symbol id="i-running" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" opacity=".35"/><path d="M12 4a8 8 0 0 1 8 8"/></symbol>
<symbol id="i-done" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/></symbol>
<symbol id="i-failed" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M9 9l6 6M15 9l-6 6"/></symbol>
<symbol id="i-stopped" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M10 9v6M14 9v6"/></symbol>
<symbol id="i-stopped_on_limit" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M10 9v6M14 9v6"/></symbol>
<symbol id="i-skipped" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" stroke-dasharray="3 3"/><path d="M8.5 12h7"/></symbol>
<symbol id="i-web" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/></symbol>
<symbol id="i-kb" viewBox="0 0 24 24"><ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/></symbol>
<symbol id="i-github" viewBox="0 0 24 24"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="9" r="2"/><path d="M6 7v10M18 11c0 4-6 3-12 6"/></symbol>
<symbol id="i-warn" viewBox="0 0 24 24"><path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/></symbol>
<symbol id="i-eye" viewBox="0 0 24 24"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></symbol>
<symbol id="i-write" viewBox="0 0 24 24"><path d="M4 20l1-4L16 5l3 3L8 19z"/><path d="M14 7l3 3"/></symbol>
<symbol id="i-lock" viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></symbol>
<symbol id="i-shield" viewBox="0 0 24 24"><path d="M12 3l7 3v5c0 5-3 8.5-7 10-4-1.5-7-5-7-10V6z"/><path d="M9 12l2 2 4-4"/></symbol>
<symbol id="i-src" viewBox="0 0 24 24"><path d="M4 12h12M12 7l5 5-5 5"/></symbol>
<symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
</defs></svg>
<div id="announce" class="sr" role="status" aria-live="polite"></div>
<header><div class="wrap">
  <div class="herotop">
    <div><h1>CarRec knowledge-base pipeline</h1>
      <p class="purpose" id="purpose">Keeps CarRec's database of Indian car variants current. It reads car sites and maker brochures, cross-checks every changed number, and writes to the database only through safety gates.</p>
      <p class="kbline" id="kbline">Checking the knowledge base...</p></div>
    <div class="heroact"><span class="hint" id="tz"></span><button class="btn primary" id="newrun" type="button"><svg class="ic" aria-hidden="true"><use href="#i-plus"/></svg>New run</button></div>
  </div>
  <dl class="proof" id="proof" aria-label="Proof numbers from the run files" hidden></dl>
  <nav role="tablist" aria-label="Panel">
    <button role="tab" id="tab-run" aria-selected="true" aria-controls="p-run" tabindex="0" data-tab="run">Run</button>
    <button role="tab" id="tab-history" aria-selected="false" aria-controls="p-history" tabindex="-1" data-tab="history">History</button>
  </nav>
</div></header>
<main class="wrap">
<div id="gone" class="banner" role="alert" hidden>The panel server stopped. Start it again with ./bin/kbpipe panel. A run that was going keeps running.</div>
<div id="err" class="banner" role="alert" hidden></div>

<section id="p-run" role="tabpanel" aria-labelledby="tab-run">
  <div id="viewing" class="viewing" hidden></div>
  <div class="runlayout">
    <section id="runcard" aria-labelledby="sentence">
      <div class="cardtop"><span class="badge look" id="mode" hidden></span><span class="hint" id="stagepos"></span></div>
      <h2 class="sentence" id="sentence" tabindex="-1">Checking for runs...</h2>
      <p class="runid" id="runid" hidden></p>
      <p class="cardnote" id="cardnote" hidden></p>
      <div class="bar" id="barw" role="progressbar" aria-label="Progress of this stage" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" hidden><i id="bar"></i></div>
      <p class="times" id="times" hidden></p>
      <div class="chips" id="totals" hidden></div>
      <p class="fpline" id="fpline" hidden></p>
      <div class="row actions" id="actions"><button class="btn primary" id="primary" type="button" hidden></button><button class="linkbtn" id="secondary" type="button" hidden></button><button class="linkbtn" id="tertiary" type="button" hidden></button><span id="links" class="row"></span></div>
    </section>
    <section id="railwrap" aria-labelledby="rail-h">
      <h2 class="sr" id="rail-h">How the pipeline flows</h2>
      <div class="rail" id="rail"></div>
      <div class="storytoggle"><button class="linkbtn" id="storybtn" type="button" aria-expanded="true" aria-controls="story">Hide the story</button><button class="linkbtn" id="howbtn" type="button">How it works, in full</button></div>
      <ol class="story" id="story">
        <li><b>1. Sources</b><span>Car sites list models, variants and prices. Maker brochures give the official numbers.</span></li>
        <li><b>2. Cross-check</b><span>Two sources must agree before a number is trusted, and an AI model re-reads changed numbers.</span></li>
        <li><b>3. Safety gate</b><span>Backup first, one transaction, fingerprint checked before and after. Look-only runs never write.</span></li>
        <li><b>4. App pull request</b><span>New data goes to the app as a pull request for you to review. Nothing merges by itself.</span></li>
      </ol>
    </section>
    <section id="stagescol" aria-labelledby="stages-h" hidden>
      <div class="stageshead"><h2 id="stages-h">Stages</h2></div>
      <ol id="stages"></ol>
    </section>
    <div id="sidecol" hidden>
      <section class="sidecard" aria-labelledby="gates-h"><h2 id="gates-h">Safety gates</h2><ul class="gates" id="gates"></ul></section>
      <section class="sidecard" id="changesbox" aria-labelledby="changes-h" hidden><h2 id="changes-h">What changed</h2><p class="hint" id="changeshint"></p><ul class="changes" id="changes"></ul><p id="changeslink"></p></section>
      <section class="sidecard"><details class="logd" id="logd"><summary>Log</summary>
        <div class="logbar"><label class="ck"><input type="checkbox" id="rawlines">Show raw lines</label></div>
        <div id="log" tabindex="0" role="log" aria-live="off" aria-label="Log, last 200 lines"></div></details></section>
    </div>
  </div>
</section>

<section id="p-history" role="tabpanel" aria-labelledby="tab-history" hidden>
  <h2>History</h2>
  <p class="histsum" id="histsum" hidden></p>
  <div id="hist"></div>
</section>
</main>

<dialog id="sheet" aria-labelledby="sheet-t"><h2 id="sheet-t">New run</h2>
  <fieldset><legend>What do you want to run?</legend>
  <div class="presets" role="radiogroup">
    <label class="preset look"><input type="radio" name="preset" value="look" aria-labelledby="t-look" aria-describedby="d-look" checked><b id="t-look"><svg class="ic" aria-hidden="true"><use href="#i-eye"/></svg>Look only</b><span class="d" id="d-look">Reads the sites and runs every stage on copies. Nothing is written to the knowledge base, pushed or opened.</span><span class="touch">Reads the sites; writes nothing; uses free AI quotas.</span></label>
    <label class="preset write"><input type="radio" name="preset" value="weekly" aria-labelledby="t-weekly" aria-describedby="d-weekly"><b id="t-weekly"><svg class="ic" aria-hidden="true"><use href="#i-warn"/></svg>Weekly refresh: writes the knowledge base</b><span class="d" id="d-weekly">Writes new and changed specs and reviews to the knowledge base, pushes a branch and opens a pull request. Skips brochures and review text, so no Claude allowance is used.</span><span class="touch">Writes the KB and opens a PR; free AI quotas only.</span></label>
    <label class="preset write"><input type="radio" name="preset" value="full" aria-labelledby="t-full" aria-describedby="d-full"><b id="t-full"><svg class="ic" aria-hidden="true"><use href="#i-warn"/></svg>Full update: writes the knowledge base</b><span class="d" id="d-full">Everything in the weekly refresh, plus brochures and review text, which use Sonnet and Opus.</span><span class="touch">Writes the KB and opens a PR; also uses Claude (Sonnet, Opus).</span></label>
  </div></fieldset>
  <details class="more"><summary>More options</summary>
    <div class="opts">
      <div class="f"><label for="o-max">Model cap (1 to 500, empty for no cap)</label><input type="number" id="o-max" min="1" max="500"></div>
      <fieldset><legend>Skip these stages</legend><div class="checks" id="o-skip"></div></fieldset>
      <div class="checks"><label class="ck" for="o-nopr"><input type="checkbox" id="o-nopr">No pull request (commit locally only)</label>
        <div><label class="ck" for="o-noverify"><input type="checkbox" id="o-noverify" aria-describedby="r-nv">No verifier</label><p class="risk" id="r-nv"><svg class="ic" aria-hidden="true"><use href="#i-warn"/></svg>Turns off a safety check: changed numbers are not re-read by an AI model.</p></div></div>
      <div class="f"><label for="o-label">Label (letters, digits, . _ -; empty for the default)</label><input type="text" id="o-label" maxlength="64" pattern="[A-Za-z0-9_.\-]{1,64}"></div>
    </div>
  </details>
  <p class="why" id="why"></p>
  <p class="hint" id="llm"></p>
  <div class="row end"><button class="btn" id="sheet-no" type="button">Cancel</button><button class="btn primary calm" id="go" type="button">Start look-only run</button></div>
</dialog>

<dialog id="dlg" aria-labelledby="dlg-t"><h2 id="dlg-t">This run writes the knowledge base</h2>
  <p>Writes the knowledge base at (the file from the panel's config):</p><pre class="mono" id="dlg-db"></pre>
  <p>Exact command:</p><pre class="mono" id="dlg-cmd"></pre>
  <p>Fingerprint (SHA-1) now: <code id="dlg-sha"></code></p>
  <p>What may happen:</p><ul class="list" id="dlg-may"></ul>
  <div class="row end"><button class="btn" id="dlg-no" type="button">Cancel</button><button class="btn primary warnbtn" id="dlg-yes" type="button">Start and write</button></div>
</dialog>

<dialog id="how" aria-labelledby="how-t"><h2 id="how-t">How an update works</h2>
  <p><b>Where the data comes from.</b> Car sites list the models, variants, prices and specs. Makers' brochures give the official numbers. Review sites give expert scores and owner ratings. You can add Team-BHP pages you saved by hand.</p>
  <p><b>How it is checked.</b> Two sites must agree before a number is trusted. An AI model double-checks changed numbers against the page they came from. Brochures win over sites. Then an audit re-checks a sample.</p>
  <p><b>How the knowledge base is protected.</b> Only one run goes at a time. A backup comes first, then one transaction. The fingerprint is checked before and after. Look-only runs never write.</p>
  <p><b>What reaches the app.</b> The new data is exported, the app's tests run, and a pull request opens for you to review. Nothing is merged automatically.</p>
  <div class="row end"><button class="btn primary" id="how-close" type="button">Close</button></div>
</dialog>

<script id="pure">
/* Pure helpers: no DOM, no network. The tests run this block under node. */
var NOWV={preflight:"Running the safety check",specs:"Reading new cars and specs",brochures:"Reading maker brochures",reviews:"Collecting review scores",
  text:"Writing review notes",saved:"Reading the pages you saved",audit:"Auditing what changed",export:"Exporting to the app",checks:"Running the app's checks",
  pages:"Updating the project pages",pr:"Preparing the pull request",images:"Looking for photos",summary:"Writing the report"};
function pad2(n){return (n<10?"0":"")+n}
/* "HH:MM:SS rest" (UTC) -> local time. The date comes from anchorIso: the last line is the newest, and a time that is later than the
   line after it belongs to the day before. Lines without a leading time are returned unchanged. Returns [{text, raw}]. */
function localizeLog(lines,anchorIso){
  var a=new Date(anchorIso);
  var out=lines.map(function(t){return {text:t,raw:t}});
  if(isNaN(a))return out;
  var day=Date.UTC(a.getUTCFullYear(),a.getUTCMonth(),a.getUTCDate()),next=null,lastIdx=-1;
  for(var i=lines.length-1;i>=0;i--){
    var m=/^(\d\d):(\d\d):(\d\d)(?=\s|$)(.*)$/.exec(lines[i]);if(!m)continue;
    var s=(+m[1])*3600+(+m[2])*60+(+m[3]);
    if(lastIdx<0){if(s>a.getUTCHours()*3600+a.getUTCMinutes()*60+a.getUTCSeconds()+300)day-=86400000}
    else if(s>next)day-=86400000;
    next=s;lastIdx=i;
    var d=new Date(day+s*1000);
    out[i].text=pad2(d.getHours())+":"+pad2(d.getMinutes())+":"+pad2(d.getSeconds())+m[4];
  }
  return out;
}
/* A log line whose message is a JSON blob: "HH:MM:SS [tag] {..." or "[...", or a bare "{...". A bare "[ 2 specs ] ..." runner line stays. */
function isJsonLine(t){
  var m=/^\d\d:\d\d:\d\d \[[^\]]*\] (.*)$/.exec(t);
  if(m)return /^[\[{]/.test(m[1].trim());
  return /^\s*\{/.test(t);
}
function visibleLog(lines,showRaw){return showRaw?lines:lines.filter(function(t){return !isJsonLine(t)})}
function fmtEta(sec){
  if(sec==null||!isFinite(sec)||sec<=0)return "";
  var m=Math.max(1,Math.round(sec/60));
  if(m<60)return "about "+m+" min left";
  var h=Math.floor(m/60),r=m%60;return "about "+h+" h"+(r?" "+r+" min":"")+" left";
}
function fmtDur(s){if(s==null)return "";s=Math.round(s);if(s<60)return s+" s";var m=Math.floor(s/60);if(m<60)return m+" min "+(s%60)+" s";return Math.floor(m/60)+" h "+(m%60)+" min"}
/* the one sentence of the run card */
function nowSentence(p){
  var i=p&&p.inner;if(!i)return "";
  var v=NOWV[i.stage]||("Running "+i.stage),look=!!(p.opts&&p.opts.no_write);
  if(i.phase==="gates")return look?"Running the safety gates on a copy; nothing is written.":"Running the safety gates before writing.";
  if(i.phase==="verify"&&i.vtotal)return (i.stage==="audit"?"Re-checking the changed cells with AI: ":"Checking changed numbers with AI: ")+i.vdone+" of "+i.vtotal+".";
  if(i.total)return v+": model "+i.done+" of "+i.total+(i.current?" ("+i.current+")":"")+".";
  if(i.done)return v+": model "+i.done+(i.current?" ("+i.current+")":"")+".";
  return v+(i.elapsed!=null?" (running for "+fmtDur(i.elapsed)+")":"")+".";
}
/* stages the run will skip by the owner's choice, from its options (a --no-pr run still runs stage 11) */
function plannedSkips(o){
  var out=[];if(!o)return out;
  var sk=o.skip_stages;if(typeof sk==="string")sk=[sk];
  (sk||[]).forEach(function(x){String(x).split(",").forEach(function(n){n=n.trim();if(n&&out.indexOf(n)<0)out.push(n)})});
  if(o.quick)["brochures","text","saved"].forEach(function(n){if(out.indexOf(n)<0)out.push(n)});
  return out;
}
/* "Look only · stopped by you ..." -> "Stopped by you ..." (the mode has its own badge) */
function plainOutcome(s){
  var t=String(s||"").replace(/^Look only \u00b7 /,"");
  return t.charAt(0).toUpperCase()+t.slice(1);
}
function fmtInt(n){if(n==null||!isFinite(n))return "\u2014";return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g,",")}
function fmtShort(s){if(s==null)return "";if(s<1)return "<1 s";s=Math.round(s);if(s<60)return s+" s";var m=Math.floor(s/60);return m<60?m+" min":Math.floor(m/60)+" h "+(m%60)+" min"}
/* the summary line of the History view */
function histSummary(s){
  if(!s)return "";
  var t=s.runs+(s.runs===1?" run":" runs")+" \u00b7 "+s.wrote+" wrote the knowledge base \u00b7 "+s.failed_writes+(s.failed_writes===1?" failed write":" failed writes");
  if(s.unknown)t+=" \u00b7 "+s.unknown+(s.unknown===1?" record":" records")+" could not be read";
  if(s.writes>0&&s.failed_writes===0&&s.all_verified)t+=" \u00b7 every write verified";
  return t;
}
</script>

<script>
(function(){
var TOKEN="__TOKEN__";
var STAGEDEF=__STAGES__;
var STAGES=STAGEDEF.map(function(x){return x[0]});
var SHORTS={};STAGEDEF.forEach(function(x){SHORTS[x[0]]=x[2]});
var MARK={web:"reads websites",ai:"uses an AI model",kb:"writes the KB",github:"pushes to GitHub"};
var RAILNAME={specs:"New cars",brochures:"Brochures",reviews:"Reviews",text:"Notes",saved:"Saved pages",export:"Export",checks:"App checks",pages:"Pages",pr:"Pull request"};
var PHASENAME={find:"Find",enrich:"Enrich",check:"Check",publish:"Publish"};
var $=function(id){return document.getElementById(id)};
var st={status:null,prog:null,over:null,hist:null,tab:"run",down:false,pending:null,viewLabel:null,showOld:false,sig:{},open:{},starting:null,railKey:null,lastAnnounce:"",ovAt:0,wasActive:false,acts:{}};
var REDUCE=window.matchMedia&&window.matchMedia("(prefers-reduced-motion:reduce)").matches;
function el(tag,attrs,kids){var e=document.createElement(tag);for(var k in (attrs||{})){if(k==="class")e.className=attrs[k];else if(k==="text")e.textContent=attrs[k];else e.setAttribute(k,attrs[k])}
  (kids||[]).forEach(function(c){e.appendChild(typeof c==="string"?document.createTextNode(c):c)});return e}
function api(method,path,body){
  return fetch(path,{method:method,headers:{"X-Panel-Token":TOKEN,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined}).then(function(r){
    st.down=false;$("gone").hidden=true;$("newrun").disabled=false;
    return r.json().then(function(j){return {status:r.status,body:j}})
  },function(){st.down=true;$("gone").hidden=false;$("newrun").disabled=true;setText($("kbline"),"Knowledge base: unknown (the panel server stopped)");throw new Error("down")});
}
function fmtTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
function fmtDateTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})+", "+d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
function fmtDate(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})}
function fmtDay(iso){if(!iso)return "";var d=new Date(iso);if(isNaN(d))return iso;var o={day:"numeric",month:"short"};if(d.getFullYear()!==new Date().getFullYear())o.year="numeric";return d.toLocaleDateString([],o)}
function tzName(){try{var p=new Intl.DateTimeFormat("en-IN",{timeZoneName:"short"}).formatToParts(new Date()).filter(function(x){return x.type==="timeZoneName"})[0];return p?p.value:""}catch(e){return ""}}
function short(h){return h?String(h).slice(0,8):"unknown"}
function svg(name,cls){var s=document.createElementNS("http://www.w3.org/2000/svg","svg");s.setAttribute("aria-hidden","true");s.setAttribute("class","ic"+(cls?" "+cls:""));var u=document.createElementNS("http://www.w3.org/2000/svg","use");u.setAttribute("href","#i-"+name);s.appendChild(u);return s}
function fileLink(p,text){return el("a",{href:"/file?path="+encodeURIComponent(p)+"&token="+encodeURIComponent(TOKEN),target:"_blank",rel:"noopener",text:text})}
function showErr(m){var e=$("err");e.textContent=m||"";e.hidden=!m}
function setText(node,t){if(node.textContent!==t)node.textContent=t}
function announce(t,force){if(!t)return;if(!force){if(t===st.lastAnnounce)return;st.lastAnnounce=t}   /* a forced message never changes what the poll has already said */
  $("announce").textContent="";setTimeout(function(){$("announce").textContent=t},30)}
function focusCard(){var e=$("sentence");if(e)e.focus()}

/* tabs: the WAI-ARIA tabs pattern (roving tabindex, arrow keys, Home and End) */
var TABS=Array.prototype.slice.call(document.querySelectorAll("nav button"));
function setTab(t){st.tab=t;TABS.forEach(function(b){var on=b.dataset.tab===t;b.setAttribute("aria-selected",on?"true":"false");b.tabIndex=on?0:-1;$("p-"+b.dataset.tab).hidden=!on});
  if(t==="history")loadHist();if(t==="run")pollProgress()}
TABS.forEach(function(b,i){b.addEventListener("click",function(){setTab(b.dataset.tab)});
  b.addEventListener("keydown",function(e){var n=TABS.length,j=null;
    if(e.key==="ArrowRight")j=(i+1)%n;else if(e.key==="ArrowLeft")j=(i+n-1)%n;else if(e.key==="Home")j=0;else if(e.key==="End")j=n-1;
    if(j!==null){e.preventDefault();setTab(TABS[j].dataset.tab);TABS[j].focus()}})});
$("tz").textContent="times in "+tzName();
$("howbtn").addEventListener("click",function(){$("how").showModal();$("how-close").focus()});
$("how-close").addEventListener("click",function(){$("how").close()});

/* the story under the rail: on until dismissed, and the choice is kept */
function storyOn(){try{var v=localStorage.getItem("kbpipe.story");if(v===null){localStorage.setItem("kbpipe.story","off");return true}return v==="on"}catch(e){return true}}
function showStory(on,keep){$("story").hidden=!on;var b=$("storybtn");b.textContent=on?"Hide the story":"Show the story";b.setAttribute("aria-expanded",on?"true":"false");
  if(keep){try{localStorage.setItem("kbpipe.story",on?"on":"off")}catch(e){}}}
$("storybtn").addEventListener("click",function(){showStory($("story").hidden,true)});
showStory(storyOn(),false);

/* the New run sheet */
STAGEDEF.slice(0,12).forEach(function(x){var n=x[0],id="sk-"+n;
  var c=el("input",{type:"checkbox",value:n,id:id});if(n==="preflight")c.setAttribute("aria-describedby","r-pf");
  var box=el("div",{},[el("label",{class:"ck",for:id},[c,x[2]])]);
  if(n==="preflight")box.appendChild(el("p",{class:"risk",id:"r-pf"},[svg("warn"),"Turns off a safety check: the knowledge base is not checked as free, and its fingerprint is not noted first."]));
  $("o-skip").appendChild(box)});
function preset(){return document.querySelector("input[name=preset]:checked").value}
function options(){var o={};var m=$("o-max").value.trim();if(m)o.max_models=parseInt(m,10);
  var sk=Array.prototype.filter.call($("o-skip").querySelectorAll("input"),function(c){return c.checked}).map(function(c){return c.value});if(sk.length)o.skip_stages=sk;
  if($("o-nopr").checked)o.no_pr=true;if($("o-noverify").checked)o.no_verify=true;var l=$("o-label").value.trim();if(l)o.label=l;return o}
function openSheet(p){
  var r=document.querySelector("input[name=preset][value="+(p||"look")+"]");r.checked=true;
  $("o-max").value="";$("o-label").value="";$("o-nopr").checked=false;$("o-noverify").checked=false;
  Array.prototype.forEach.call($("o-skip").querySelectorAll("input"),function(c){c.checked=false});
  refreshGo();$("sheet").showModal();r.focus()}
$("newrun").addEventListener("click",function(){openSheet()});
$("sheet-no").addEventListener("click",function(){$("sheet").close()});
function refreshGo(){
  var pr=preset(),w=pr!=="look",g=$("go");
  g.className="btn primary "+(w?"warnbtn":"calm");g.textContent="";
  g.appendChild(svg(w?"write":"eye"));g.appendChild(document.createTextNode(w?"Start: writes the knowledge base":"Start look-only run"));
  var s=st.status,why="";
  if(s){if(s.lock||s.child_alive)why="A run is going ("+((s.lock&&s.lock.label)||"started from this panel")+"). Wait for it or stop it from the Run view.";
    else if(s.kb_busy)why="The knowledge base is busy: "+s.kb_busy}
  g.disabled=!!why||!s;$("why").textContent=why;
  renderRun()}
document.querySelectorAll("input[name=preset]").forEach(function(r){r.addEventListener("change",refreshGo)});

/* starting, stopping, resuming */
function post(path,body){showErr("");return api("POST",path,body).then(function(r){
  if(r.status===428){confirmDialog(path,body,r.body);return}
  if(r.status!==200){showErr(r.body.error||("Request failed ("+r.status+")"));return}
  if($("sheet").open)$("sheet").close();
  var what=path==="/api/start"?"Run started":(path==="/api/resume"?"Resuming":"Redoing the export");
  var so=null;if(path==="/api/start"){var pr=body.preset,o=body.options||{};so={quick:pr!=="full",no_write:pr==="look",skip_stages:o.skip_stages||[]}}
  st.viewLabel=null;st.showOld=false;st.starting={label:r.body.label||null,prev:st.prog&&st.prog.label,at:Date.now(),opts:so};st.sig={};setTab("run");renderProgress();announce(what+". Starting\u2026",true);focusCard();pollAll()},function(){})}
function confirmDialog(path,body,info){
  $("dlg-db").textContent=info.db_path||"unknown";$("dlg-cmd").textContent=info.command;$("dlg-sha").textContent=info.kb_sha1||"unknown";
  var ul=$("dlg-may");ul.textContent="";(info.may_do||[]).forEach(function(t){ul.appendChild(el("li",{text:t}))});
  st.pending={path:path,body:body};$("dlg").showModal();$("dlg-no").focus()}
$("dlg-no").addEventListener("click",function(){st.pending=null;$("dlg").close()});
$("dlg-yes").addEventListener("click",function(){var p=st.pending;st.pending=null;$("dlg").close();if(p){p.body.confirm=true;post(p.path,p.body)}});
$("go").addEventListener("click",function(){post("/api/start",{preset:preset(),options:options()})});
["primary","secondary","tertiary"].forEach(function(id){$(id).addEventListener("click",function(){if(st.acts[id])st.acts[id]()})});
function stopRun(){$("primary").disabled=true;focusCard();api("POST","/api/stop",{}).then(function(r){if(r.status!==200){showErr(r.body.error);announce("Stop failed: "+r.body.error,true)}else announce("Stop requested. Stopping after the current "+((st.prog&&st.prog.inner&&st.prog.inner.stop_scope==="model")?"model":"stage")+".",true);pollProgress()},function(){})}
function copyText(text,b){if(navigator.clipboard)navigator.clipboard.writeText(text).then(function(){setText(b,"Copied")},function(){setText(b,"Copy failed")});else setText(b,"Select and copy")}

/* header: the knowledge base state and the proof numbers */
function niceModel(m){m=String(m||"");if(/gemini.*flash-lite/i.test(m))return "Gemini Flash Lite";if(/gemini.*flash/i.test(m))return "Gemini Flash";if(/gemini/i.test(m))return "Gemini";return m}
function renderStatus(){var s=st.status;if(!s)return;var run=s.active_label||(s.lock&&s.lock.label)||(s.child_alive&&s.latest_label)||null;
  var busyRun=s.lock||s.child_alive,text;
  if(busyRun)text="Knowledge base: in use by run "+(run||"started from this panel");
  else if(s.kb_busy)text="Knowledge base: busy (another program)";
  else text="Knowledge base: free";
  var k=$("kbline");k.textContent="";var parts=[text];if(s.changelog&&s.changelog.date)parts.push("last written "+fmtDate(s.changelog.date));
  k.appendChild(document.createTextNode(parts.join(" · ")+" · fingerprint "));k.appendChild(el("code",{text:short(s.kb_sha1)}));k.title=s.kb_busy||"";
  document.title=(busyRun?"Run going: "+(run||"started from this panel")+" · ":"")+"CarRec knowledge-base pipeline";
  var l=s.llm,tx;
  if(l===null)tx="AI quota today: not tracked.";
  else{var u=l.filter(function(x){return x.used>0}).map(function(x){return niceModel(x.model||x.backend)+" "+fmtInt(x.used)+(x.limit?" of "+fmtInt(x.limit):"")+" calls"});tx=u.length?"AI quota today: "+u.join(", ")+".":"AI quota today: none used yet."}
  setText($("llm"),tx);
  var active=!!busyRun;
  if(st.wasActive&&!active)st.ovAt=0;
  st.wasActive=active;refreshGo()}
function renderProof(){
  var o=st.over,box=$("proof");if(!o){box.hidden=true;return}
  var items=[];
  if(o.variants){var v=o.variants;items.push({v:fmtInt(v.n),l:"variants, as of the run on "+fmtDay(v.at),t:"From the coverage block of run "+v.run+" ("+(v.which==="after"?"after":"before")+" its write)"+(v.models?"; "+v.models+" models":"")})}
  if(o.last_refresh){var r=o.last_refresh;items.push({v:fmtDay(r.at),l:"last update that finished ("+(r.mode==="look"?"look only":"wrote the knowledge base")+")",t:"From update "+r.label})}
  if(o.agreement){var a=o.agreement;items.push({v:(a.pct%1===0?a.pct.toFixed(0):a.pct.toFixed(1))+"%",l:"of "+fmtInt(a.n)+" checked numbers agreed (run on "+fmtDay(a.at)+")",t:"Verifier result of run "+a.run+": "+a.match+" agreed"+(a.mismatch!=null?", "+a.mismatch+" disagreed":"")})}
  if(o.writes){var w=o.writes,l2;
    if(w.writes>0)l2="writes to the knowledge base · "+w.failed+" failed"+(w.failed===0&&w.verified===w.writes&&!w.unknown?" \u00b7 all verified":"")+" \u00b7 "+w.runs+(w.runs===1?" run":" runs")+(w.unknown?" \u00b7 "+w.unknown+" could not be read":"");
    else l2="writes so far \u00b7 "+w.runs+(w.runs===1?" run":" runs")+(w.unknown?" \u00b7 "+w.unknown+" could not be read":", all look only");
    items.push({v:String(w.writes),l:l2,t:"Counted from the run files: "+w.verified+" of "+w.writes+" writes have a fingerprint recorded after the write"})}
  box.textContent="";items.forEach(function(x){box.appendChild(el("div",{class:"stat"},[el("dt",{text:x.l,title:x.t}),el("dd",{text:x.v})]))});
  box.hidden=!items.length;
  var vn=o.variants?fmtInt(o.variants.n)+" ":"";
  setText($("purpose"),"Keeps CarRec's database of "+vn+"Indian car variants current. It reads car sites and maker brochures, cross-checks every changed number, and writes to the database only through safety gates.")}

/* progress */
var WORDS={pending:"waiting",running:"running",done:"done",failed:"failed",stopped_on_limit:"stopped on a limit",stopped:"stopped by you",skipped:"skipped"};
function stageState(s,halt,planned){if(halt&&halt.stage===s.name&&halt.kind==="stopped_by_owner"&&s.status==="pending")return "stopped";
  if(s.status==="pending"&&planned.indexOf(s.name)>=0)return "skipped";return s.status}
function stillStarting(p){var g=st.starting;if(!g)return false;
  if(Date.now()-g.at>20000){st.starting=null;return false}
  var fresh=p&&p.label&&(g.label?(p.label===g.label&&p.active):p.label!==g.prev);
  if(fresh){st.starting=null;return false}
  return true}
function lastTouch(p){var t=p.created;(p.stages||[]).forEach(function(s){if(s.finished&&(!t||s.finished>t))t=s.finished});return t}

/* the flow rail, built once and updated in place so keyboard focus survives the refresh */
function buildRail(info,phases){
  var key=JSON.stringify(phases)+Object.keys(info).join();if(st.railKey===key)return;st.railKey=key;
  var r=$("rail");r.textContent="";
  var src=el("div",{},[el("p",{class:"rhead",text:"Sources"}),el("ul",{class:"rsrc"},["Car sites","Maker brochures","Review sites","Your saved pages"].map(function(t){return el("li",{},[svg("src"),t])}))]);
  var flow=el("div",{class:"rflow"});
  function seg(ph){
    var names=Object.keys(info).filter(function(n){return info[n].phase===ph.id}).sort(function(a,b){return info[a].num-info[b].num});
    var ol=el("ol",{});names.forEach(function(n){var i=info[n];
      var b=el("button",{class:"pill",type:"button","data-stage":n,"data-s":"pending",title:i.desc},[svg("pending"),el("span",{class:"pt"},[el("span",{class:"pn",text:i.num+" "}),el("span",{class:"pl",text:RAILNAME[n]||i.short}),el("span",{class:"sr"})]),el("span",{class:"pd","aria-hidden":"true"})]);
      b.addEventListener("click",function(){goStage(n)});ol.appendChild(el("li",{},[b]))});
    return el("div",{class:"rseg"},[el("h3",{text:PHASENAME[ph.id]||ph.name}),ol])}
  var done=false;
  phases.forEach(function(ph){if(ph.id==="publish"&&!done){done=true;
    flow.appendChild(el("div",{class:"rgate"},[el("h3",{text:"Gate"}),el("div",{class:"gate",id:"gatebox","data-s":""},[svg("shield"),el("small",{text:"Backup, one transaction, fingerprint check"}),el("span",{class:"gst",id:"gatesr"})])]))}
    flow.appendChild(seg(ph))});
  var out=el("div",{},[el("p",{class:"rhead",text:"Outputs"}),el("ul",{class:"rout"},[el("li",{},[svg("kb"),el("span",{text:"Knowledge base"})]),el("li",{},[svg("github"),el("span",{},["App pull request",el("small",{text:"you review it"})])])])]);
  r.appendChild(src);r.appendChild(flow);r.appendChild(out)}
function goStage(n){var r=$("stage-"+n)||$("stage-fold");if(!r)return;r.scrollIntoView({behavior:REDUCE?"auto":"smooth",block:"center"});r.setAttribute("tabindex","-1");r.focus({preventScroll:true});r.classList.add("flash");setTimeout(function(){r.classList.remove("flash")},1600)}
function updateRail(p,live){
  var info=p.stage_info,by={},planned=live?plannedSkips(p.opts):[];(p.stages||[]).forEach(function(s){by[s.name]=s});
  Array.prototype.forEach.call($("rail").querySelectorAll(".pill"),function(b){
    var n=b.getAttribute("data-stage"),i=info[n],s=by[n],k=live&&s?stageState(s,p.halt,planned):(live&&planned.indexOf(n)>=0?"skipped":"pending");
    var run=p.inner&&p.inner.stage===n&&k==="running";
    b.setAttribute("data-s",k);b.firstChild.firstChild.setAttribute("href","#i-"+(k==="stopped_on_limit"?"stopped":k));
    var d=s&&s.seconds!=null?fmtShort(s.seconds):(run&&p.inner.elapsed!=null?fmtShort(p.inner.elapsed):"");
    setText(b.querySelector(".pd"),d);setText(b.querySelector(".sr"),(RAILNAME[n]?" ("+i.short+")":"")+", "+(WORDS[k]||k)+(d?", "+d:""));
    b.title=i.desc+(i.markers.length?" It "+i.markers.map(function(m){return MARK[m]}).join(", ")+".":"")});
  var gs=live&&p.gates,g=$("gatebox");if(!g)return;
  var W=(gs&&gs.writes)||[],F=(gs&&gs.failures)||[],look=!!(live&&p.opts&&p.opts.no_write);
  var unk=!!(gs&&(gs.unreadable||[]).length);
  var ok=W.length>0&&!F.length&&!unk&&W.every(function(w){return w.sha1_after}),bad=F.length>0;
  g.setAttribute("data-s",bad?"bad":(unk?"":(ok?"ok":(look?"na":""))));setText($("gatesr"),bad?"Failed":(unk?"Unknown: could not read run record":(ok?"Passed":(look?"Not needed: look only":""))))}

/* the run card: one focal element with four states */
function runKind(p){
  if(stillStarting(p))return "starting";
  if(!p||!p.label)return "empty";
  if(p.active)return "running";
  if(!st.viewLabel&&!st.showOld){var t=lastTouch(p),a=t?(Date.now()-new Date(t).getTime())/1000:0;if(a>86400)return "old"}
  var open=!!p.halt||p.stages.some(function(x){return x.status==="pending"&&x.name!=="summary"});
  return open?"halted":"finished"}
function setBtn(id,cfg){var b=$(id);if(!cfg){b.hidden=true;st.acts[id]=null;return}b.hidden=false;setText(b,cfg.text);b.disabled=!!cfg.disabled;st.acts[id]=cfg.fn}
function haltNote(p){
  var stg=p.halt?p.stages.filter(function(x){return x.name===p.halt.stage})[0]:null;
  var at=stg?stg.num+", "+(stg.short||stg.title):(p.halt?p.halt.stage:"");
  var during=stg&&stg.status==="stopped";
  var after=during&&p.halt&&p.halt.why?String(p.halt.why).replace(/^stopped by you /,""):"";
  if(!p.halt)return "The update did not finish. Resume runs the stages that are not done.";
  var kinds={stopped_by_owner:(after?"It stopped "+after+". ":"")+(during?"Nothing from that stage was kept. Resume runs it again from its start.":"Resume continues with that stage."),
    stopped_on_limit:(p.halt.why?p.halt.why+". ":"")+"Resume runs that stage again once the limit has reset.",failed:(p.halt.why?p.halt.why+". ":"")+"Resume runs that stage again from its start."};
  return kinds[p.halt.kind]||((p.halt.why||"The update stopped.")+" Resume continues from there.")}
function renderRun(){
  var p=st.prog,kind=runKind(p);if(!p&&!st.starting)return;
  var look=!!(p&&p.opts&&p.opts.no_write),s=(p&&p.summary_info)||{},busy=!!(st.status&&(st.status.lock||st.status.child_alive));
  var sent=$("sentence"),note=$("cardnote"),bar=$("barw"),times=$("times"),tot=$("totals"),fpl=$("fpline"),links=$("links"),mode=$("mode");
  var live=kind==="running"||kind==="halted"||kind==="finished";
  var text="",ntext="",pos="";bar.hidden=true;times.hidden=true;tot.hidden=true;fpl.hidden=true;links.textContent="";
  mode.hidden=!live;
  if(live){mode.className="badge "+(look?"look":"write");mode.textContent="";mode.appendChild(svg(look?"eye":"write"));
    mode.appendChild(document.createTextNode(kind==="running"?(look?"Look only · nothing is written":"Writes the knowledge base"):(look?"Look only":"Write run")))}
  var prim=null,sec=null,ter=null;
  if(kind==="empty"){text="No runs yet.";ntext="A look-only run reads the car sites, runs every stage on copies and writes nothing.";prim={text:"Start your first look-only run",fn:function(){openSheet("look")}}}
  else if(kind==="starting"){text="Starting…";ntext="Preparing the run. The stages appear in a moment."}
  else if(kind==="old"){text="No run in progress.";ntext="Last run: "+plainOutcome(s.outcome||"")+", "+fmtDateTime(lastTouch(p))+".";prim={text:"New run",fn:function(){openSheet()}};sec={text:"Show the last run",fn:function(){st.showOld=true;renderProgress()}}}
  else if(kind==="running"){
    var i=p.inner,modelStop=!!(i&&i.stop_scope==="model"),running=p.stages.filter(function(x){return x.status==="running"})[0];
    text=(i?nowSentence(p):"")||"Starting…";
    if(running)pos="stage "+running.num+" of "+p.stages.length;
    var frac=null,vt="";
    if(i&&i.total&&i.phase!=="gates"&&i.phase!=="verify"){frac=Math.min(1,i.done/i.total)}
    else if(i&&i.phase==="verify"&&i.vtotal){frac=Math.min(1,i.vdone/i.vtotal)}
    if(frac!==null){bar.hidden=false;$("bar").style.transform="scaleX("+frac+")";bar.setAttribute("aria-valuenow",String(Math.round(frac*100)));bar.setAttribute("aria-valuetext",text)}
    var bits=[];if(i&&i.elapsed!=null)bits.push("this stage "+fmtDur(i.elapsed));if(p.elapsed_run!=null)bits.push("whole run "+fmtDur(p.elapsed_run));
    var eta=i&&fmtEta(i.eta_seconds);if(eta)bits.push(eta+" in this stage");
    if(bits.length){times.hidden=false;setText(times,bits.join(" · "))}
    ntext=p.stop_requested?(modelStop?"Stopping after the current model.":"Stopping when this stage ends"+(eta?" ("+eta+")":"")+"."):"";
    prim={text:p.stop_requested?"Stop requested":(modelStop?"Stop after this model":"Stop after this stage"),disabled:!!p.stop_requested,fn:stopRun};
    if(running)announce("Stage "+running.num+" of "+p.stages.length+": "+(running.short||running.name)+".")}
  else{
    text=plainOutcome(s.outcome||"The update ended.");
    if(kind==="halted"){ntext=haltNote(p);var cmd=(p.halt&&p.halt.resume)||("./bin/kbpipe update --resume --label "+p.label);
      prim={text:"Resume",disabled:busy,fn:function(){post("/api/resume",{label:p.label})}};
      sec={text:"Copy command",fn:function(){copyText(cmd,$("secondary"))}}}
    else{prim={text:"New run",fn:function(){openSheet()}};
      if(p.stages.some(function(x){return x.name==="export"&&x.status==="done"})&&!busy)ter={text:"Redo export",fn:function(){post("/api/redo-export",{label:p.label})}}}
    var tc=s.totals||[];if(tc.length){tot.hidden=false;tot.textContent="";tc.forEach(function(c){tot.appendChild(el("span",{class:"chip",text:c.text}))})}
    fpl.hidden=false;fpl.textContent="";
    fpl.appendChild(document.createTextNode(s.kb_unchanged?"Knowledge base unchanged, verified by fingerprint ":(s.kb_end&&s.kb_end!==s.kb_start?"Knowledge base changed, fingerprint ":"Knowledge base fingerprint ")));
    fpl.appendChild(el("code",{text:s.kb_unchanged?short(s.kb_start):short(s.kb_start)+" → "+short(s.kb_end||s.kb_start)}));
    if(s.pr_url&&/^https:\/\//.test(s.pr_url))links.appendChild(el("a",{href:s.pr_url,target:"_blank",rel:"noopener",text:"Pull request"}));
    if(p.summary_path)links.appendChild(fileLink(p.summary_path,"Summary"));
    if(p.review_path)links.appendChild(fileLink(p.review_path,"Review file"));
    announce(text+(kind==="halted"?" "+ntext:""))}
  setText(sent,text);setText(note,ntext);note.hidden=!ntext;setText($("stagepos"),pos);
  var rid=$("runid");if(live&&p){var t0=p.created,t1=kind==="running"?null:lastTouch(p),dur=kind==="running"?p.elapsed_run:(t0&&t1?Math.max(0,(new Date(t1)-new Date(t0))/1000):null);
    setText(rid,p.label+" \u00b7 started "+fmtDateTime(t0)+(dur!=null?" \u00b7 "+fmtDur(dur)+(kind==="running"?" so far":" in total"):""));rid.hidden=false}else rid.hidden=true;
  setBtn("primary",prim);setBtn("secondary",sec);setBtn("tertiary",ter)}

/* stage list */
function plainWarn(t){var m=/^app_repo (\S+) is not a git checkout; stages 8-11 will fail$/.exec(t);
  if(m)return {text:"The app folder isn't a git checkout, so Export, App checks, Project pages and Pull request will fail.",path:m[1]};
  var q=/(\/[\w.@+~-]+){2,}/.exec(t);return {text:t,path:q?q[0]:null}}
function chipEls(chips){return (chips||[]).map(function(c){return el("span",{class:"chip",text:c.text})})}
function renderStages(p){
  var planned=plannedSkips(p.opts),sig=JSON.stringify([p.stages,p.halt,p.opts]);if(st.sig.stages===sig)return;st.sig.stages=sig;
  var ul=$("stages");ul.textContent="";var folded=[];
  p.stages.forEach(function(s){var k=stageState(s,p.halt,planned);
    if(k==="skipped"&&(s.status==="pending"||/^skipped by --(skip-stages|quick)$/.test(s.result||""))){folded.push(s);return}
    var meta=[s.started?fmtTime(s.started):"",s.seconds!=null?fmtDur(s.seconds):""].filter(Boolean).join(" · ");
    var main=el("div",{},[el("div",{},[el("span",{class:"t",text:s.num+". "+(s.short||s.title)}),el("span",{class:"st",text:" – "+(WORDS[k]||k)})])]);
    if(k==="running"||k==="failed"||k==="stopped"||k==="stopped_on_limit")main.appendChild(el("p",{class:"desc",text:s.desc||s.title||""}));
    var ch=chipEls(s.chips);if(ch.length)main.appendChild(el("div",{class:"chips"},ch));
    if(s.warnings&&s.warnings.length){var w=el("ul",{class:"warns"});s.warnings.forEach(function(t){var x=plainWarn(t);var li=el("li",{},[svg("warn"),el("span",{},[x.text])]);if(x.path)li.lastChild.appendChild(el("code",{class:"mono",text:" "+x.path}));w.appendChild(li)});main.appendChild(w)}
    if(s.result&&k!=="pending"){var d=el("details",{},[el("summary",{text:"Details"}),el("p",{text:s.result})]);if(st.open[s.name])d.open=true;
      d.addEventListener("toggle",function(){st.open[s.name]=d.open});main.appendChild(d)}
    ul.appendChild(el("li",{class:"s-"+k,id:"stage-"+s.name},[svg(k==="stopped_on_limit"?"stopped":k),main,el("div",{class:"meta",text:meta})]))});
  if(folded.length)ul.appendChild(el("li",{class:"fold",id:"stage-fold"},[svg("skipped"),el("p",{text:folded.length+(folded.length===1?" stage":" stages")+" skipped by your choices: "+folded.map(function(s){return s.short||s.name}).join(", ")+"."})]))}

/* side column: safety gates, what changed, log */
function gateItems(p){
  var look=!!(p.opts&&p.opts.no_write),g=p.gates||{},by={};p.stages.forEach(function(s){by[s.name]=s});
  var pf=by.preflight||{},items=[];
  function it(s,t,sub){items.push({s:s,t:t,sub:sub})}
  var pfs=pf.status,planned=plannedSkips(p.opts);
  if(planned.indexOf("preflight")>=0)it("na","Knowledge base free and locked for this run","skipped by you");
  else it(pfs==="done"?"ok":(pfs==="running"?"run":(pfs==="failed"?"bad":"wait")),"Knowledge base free and locked for this run","");
  var W=g.writes||[],F=g.failures||[],allSha=W.length>0&&W.every(function(w){return w.sha1_after});
  var U=g.unreadable||[],unk="could not read run record ("+U.map(function(n){return SHORTS[n]||n}).join(", ")+")";
  if(look)it("na","Backup taken","not needed: look only");
  else if(U.length&&!F.length)it("unk","Backup taken",unk);
  else if(F.length)it("bad","Backup taken","no backup record for "+(SHORTS[F[0].stage]||F[0].stage));
  else if(W.length&&W.every(function(w){return w.backup}))it("ok","Backup taken",W.length+" of "+W.length+" writes: "+W[0].backup);
  else it("wait","Backup taken","");
  it(p.kb_sha1_start?"ok":"wait","Fingerprint noted",p.kb_sha1_start?short(p.kb_sha1_start):"");
  var v=g.verify,nv=p.opts&&p.opts.no_verify,ub=g.unverified_batches||0;
  if(U.length&&!ub)it("unk","Numbers cross-checked",unk);
  else if(ub>0)it("bad","Numbers cross-checked","not run: AI quota ran out ("+ub+(ub===1?" batch":" batches")+")"+(v&&v.n?"; "+v.match+" of "+v.n+" agreed in the others":""));
  else if(nv)it("na","Numbers cross-checked","skipped by you");
  else if(v&&v.n>0)it("ok","Numbers cross-checked",v.match+" of "+v.n+" agreed");
  else if(by.specs&&(by.specs.status==="done"||by.specs.status==="skipped"))it("na","Numbers cross-checked","no changed numbers needed re-checking in this run");
  else it("wait","Numbers cross-checked","");
  if(look){it("na","One transaction","not needed: look only");it("na","Fingerprint re-verified","not needed: look only")}
  else if(F.length){it("bad","One transaction",g.write_failed||"a write failed");it("bad","Fingerprint re-verified",g.write_failed||"a write failed")}
  else if(U.length){it("unk","One transaction",unk);it("unk","Fingerprint re-verified",unk)}
  else{
    if(allSha)it("ok","One transaction",W.reduce(function(a,w){return a+(w.rows||0)},0)+" rows written");else it("wait","One transaction","");
    var okv=allSha&&W.every(function(w){return w.integrity_check==="ok"&&w.prod_equals_staging});
    if(okv){var w0=W[W.length-1];it("ok","Fingerprint re-verified",short(w0.sha1_before)+" \u2192 "+short(w0.sha1_after)+" \u00b7 integrity ok")}
    else if(allSha)it("bad","Fingerprint re-verified","the after-write checks did not all pass");
    else it("wait","Fingerprint re-verified","")}
  return items}
var GICON={ok:"done",bad:"failed",run:"running",wait:"pending",na:"lock",unk:"warn"};
var GWORD={ok:"passed",bad:"failed",run:"in progress",wait:"waiting",na:"not needed",unk:"unknown"};
function renderSide(p){
  var items=gateItems(p),sig=JSON.stringify(items);
  if(st.sig.gates!==sig){st.sig.gates=sig;var ul=$("gates");ul.textContent="";
    items.forEach(function(x){var li=el("li",{"data-s":x.s},[svg(GICON[x.s]),el("span",{},[x.t,el("span",{class:"sr",text:", "+GWORD[x.s]})])]);
      if(x.sub)li.appendChild(el("span",{class:"sub",text:x.sub}));ul.appendChild(li)})}
  var c=p.changes,box=$("changesbox"),csig=JSON.stringify([c,p.opts&&p.opts.no_write]);
  box.hidden=!c;
  if(c&&st.sig.changes!==csig){st.sig.changes=csig;var look=!!(p.opts&&p.opts.no_write);
    setText($("changes-h"),look?"What would change":"What changed");
    if(c.too_large)setText($("changeshint"),"This change file is too large to preview. Open the full file to read it.");
    else setText($("changeshint"),c.rows.length<c.total?"The first "+c.rows.length+" of "+fmtInt(c.total)+(look?". Nothing was written.":"."):fmtInt(c.total)+(c.total===1?" item":" items")+(look?". Nothing was written.":"."));
    var cl=$("changes");cl.textContent="";c.rows.forEach(function(t){cl.appendChild(el("li",{text:t}))});
    var lk=$("changeslink");lk.textContent="";if(c.file)lk.appendChild(fileLink(c.file,"Open the full file"))}}
function renderLog(p){
  var lines=p.log||[],raw=$("rawlines").checked,sig=raw+"|"+lines.length+"|"+(lines[lines.length-1]||"");if(st.sig.log===sig)return;st.sig.log=sig;
  var anchor=p.active?new Date().toISOString():((p.stages.filter(function(s){return s.finished}).map(function(s){return s.finished}).pop())||p.created);
  var L=$("log"),atBottom=L.scrollTop+L.clientHeight>=L.scrollHeight-8;L.textContent="";
  var loc=localizeLog(lines,anchor),shown=[];
  loc.forEach(function(x,i){if(raw||!isJsonLine(lines[i]))shown.push(x)});
  shown.forEach(function(x){var d=el("div",{text:x.text||" ",title:x.raw});if(/STOP|FAILED|error|Traceback/.test(x.raw))d.className="bad";L.appendChild(d)});
  if(atBottom)L.scrollTop=L.scrollHeight}
$("rawlines").addEventListener("change",function(){st.sig.log=null;if(st.prog)renderLog(st.prog)});
function renderProgress(){
  var p=st.prog;if(p&&p.stage_info)buildRail(p.stage_info,p.phases);
  var kind=runKind(p),vb=$("viewing"),live=p&&p.label&&(kind==="running"||kind==="halted"||kind==="finished");
  vb.hidden=!(st.viewLabel&&p&&p.label);
  if(!vb.hidden){vb.textContent="";vb.appendChild(el("span",{text:"Showing "+p.label+" from History."}));var bk=el("button",{class:"linkbtn",type:"button",text:"Back to the latest"});bk.addEventListener("click",function(){st.viewLabel=null;st.sig={};pollProgress()});vb.appendChild(bk)}
  var starting=kind==="starting";
  if(p&&p.stage_info)updateRail(live?p:{stage_info:p.stage_info,stages:[],opts:starting&&st.starting?st.starting.opts:null,halt:null,gates:null},!!live||starting);
  $("stagescol").hidden=!live;$("sidecol").hidden=!live;
  var act=!!(p&&p.active);if(act&&!st.storyAuto){st.storyAuto=true;showStory(false,false)}if(!act)st.storyAuto=false;
  renderRun();
  if(live){renderStages(p);renderSide(p);renderLog(p)}}

/* history */
function resultText(x){return (x.outcome||x.status||"").replace(/^Look only · /,"").replace(/_/g," ").replace(/^./,function(c){return c.toUpperCase()})}
function loadHist(){api("GET","/api/history").then(function(r){var h=$("hist");h.textContent="";var rows=r.body.rows||[];
  var hs=$("histsum"),sm=histSummary(r.body.summary);hs.hidden=!sm;hs.textContent=sm;
  if(!rows.length){h.appendChild(el("p",{class:"empty",text:"No updates yet. Start one with New run."}));return}
  var t=el("table",{},[el("caption",{class:"sr",text:"Past updates and runs, newest first"}),el("thead",{},[el("tr",{},["When","Mode","Result","Duration","Knowledge base","Stages"].map(function(x){return el("th",{scope:"col",text:x})}))])]);var tb=el("tbody");
  rows.forEach(function(x){
    var first;
    if(x.kind==="update"){first=el("button",{class:"linkbtn",type:"button",text:fmtDateTime(x.created)||x.label});first.addEventListener("click",function(){openUpdate(x.label)})}
    else first=x.summary?fileLink(x.summary,fmtDateTime(x.created)||x.label):document.createTextNode(fmtDateTime(x.created)||x.label);
    var sub=x.kind==="update"?"":(x.sub_run?"sub-run; its update is gone":"");
    var same=x.kb_start&&x.kb_end&&x.kb_start===x.kb_end;
    var kbt=el("td",{},[document.createTextNode(same?"unchanged ":(x.kb_start?"changed ":"")),el("code",{text:same?short(x.kb_start):(x.kb_start?short(x.kb_start)+" → "+short(x.kb_end):"")})]);
    var res=el("td",{},[el("span",{text:resultText(x)+(x.write_failed?" · a write failed":"")})]);
    if(x.totals&&x.totals.length)res.appendChild(el("div",{class:"chips"},chipEls(x.totals)));
    var gridCell=el("td",{});
    if(x.grid){var g=el("span",{class:"grid"});x.grid.forEach(function(c){var k=c.status||"pending";
      var w=(WORDS[k]||k),nm=SHORTS[c.name]||c.name;
      g.appendChild(el("span",{class:"sq","data-s":k,title:c.num+". "+nm+": "+w},[svg(k==="stopped_on_limit"?"stopped":k),el("span",{class:"sr",text:nm+" "+w+". "})]))});gridCell.appendChild(g)}
    var tr=el("tr",{},[el("td",{class:"when"},[first,el("div",{class:"hint",text:x.label+(sub?" · "+sub:"")})]),el("td",{text:x.mode_word||x.mode}),res,el("td",{text:x.duration!=null?fmtDur(x.duration):""}),kbt,gridCell]);
    tb.appendChild(tr)});t.appendChild(tb);h.appendChild(el("div",{class:"tablewrap",tabindex:"0",role:"region","aria-label":"History table"},[t]))},function(){})}
function openUpdate(label){st.viewLabel=label;st.sig={};st.showOld=true;setTab("run")}

/* polling */
function pollStatus(){return api("GET","/api/status").then(function(r){st.status=r.body;renderStatus()},function(){})}
function pollProgress(){var path="/api/progress"+(st.viewLabel?"?label="+encodeURIComponent(st.viewLabel):"");
  return api("GET",path).then(function(r){if(r.status===200){st.prog=r.body;renderProgress()}else if(r.status===404&&st.viewLabel){st.viewLabel=null}},function(){})}
function pollOverview(){if(Date.now()-st.ovAt<30000)return Promise.resolve();st.ovAt=Date.now();return api("GET","/api/overview").then(function(r){if(r.status===200){st.over=r.body;renderProof()}},function(){})}
function pollAll(){return pollStatus().then(pollProgress).then(pollOverview)}
function loop(){pollAll().then(function(){var s=st.status;var active=s&&(s.lock||s.child_alive);setTimeout(loop,active?2000:10000)},function(){setTimeout(loop,10000)})}
loop();refreshGo();
})();
</script>
</body>
</html>
'''
