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
MAY_DO = ["Write the production knowledge base through the gates (backup first, one transaction, hash checked before and after).",
          "Push a branch of the app repository and open a pull request (stage 11), unless --no-pr is set.",
          "Use LLM allowance: free Gemini and Groq quotas; the full update also uses Sonnet and Opus."]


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


def stage_chips(name, data):
    """Up to 4 number chips for a finished stage, from its stored `data` only (never from the result text).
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
            for key, word, staged in (("filled", "blank{s} filled", "blank{s} found"), ("changed", "value{s} changed", "value{s} to change"),
                                      ("variants_added", "variant{s} added", "variant{s} to add")):
                n = _count(d.get(key))
                if n is not None:
                    add(key, n, "%d %s" % (n, (word if wrote else staged).replace("{s}", "" if n == 1 else "s")))
            if name == "specs":
                n = _count(d.get("review_items"))
                if n:
                    add("review_items", n, "%d for you to review" % n)
        elif name in ("reviews", "text"):
            n = _count(d.get("models"))
            add("models", n, _plural(n, "model") + " read" if n is not None else "")
            n = _count(d.get("ops"))
            if n is not None:
                add("ops", n, "%d change%s %s" % (n, "" if n == 1 else "s", "written" if d.get("wrote") else "staged"))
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
    return [c for c in out if c["text"]][:4]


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
    words = {"new_models": ("new model{s}", "new model{s}"), "filled": ("blank{s} filled", "blank{s} found"),
             "changed": ("value{s} changed", "value{s} to change"), "variants_added": ("variant{s} added", "variant{s} to add")}
    tchips = [{"key": k, "n": v, "text": "%d %s" % (v, words[k][k in staged].replace("{s}", "" if v == 1 else "s"))} for k, v in totals.items()]
    return {"mode": "look" if look else "write", "outcome": " \u00b7 ".join(parts), "tone": tone, "kb_start": start, "kb_end": end,
            "kb_unchanged": bool(start and end and start == end), "totals": tchips, "pr_url": pr.get("url") if isinstance(pr, dict) else None}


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
        return _read_json(os.path.join(self.update_dir(label), "state.json"))

    def state_folders(self):
        """Every folder of runs_dir that has a state.json (an update, whatever its label), newest created first."""
        out = []
        if os.path.isdir(self.runs):
            for d in os.listdir(self.runs):
                st = _read_json(os.path.join(self.runs, d, "state.json"))
                if isinstance(st, dict) and isinstance(st.get("stages"), dict):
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
            chips = stage_chips(name, e.get("data")) if e.get("status") in ("done", "stopped_on_limit") else []
            if e.get("status") == "done" and name in KB_STAGES and e.get("kb_sha1_before") and e.get("kb_sha1_after"):
                chips = chips[:3] + [{"key": "kb", "n": 0, "text": "KB unchanged" if e["kb_sha1_before"] == e["kb_sha1_after"] else "KB changed"}]
            warns = [w for w in (e.get("warnings") or []) if isinstance(w, str)][:6]
            stages.append({"num": e.get("num"), "name": name, "title": e.get("title"), "status": e.get("status"),
                           "started": e.get("started"), "finished": e.get("finished"), "seconds": e.get("seconds"),
                           "result": e.get("result"), "kb_sha1_before": e.get("kb_sha1_before"),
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
                "summary_path": summ if os.path.exists(summ) else None, "review_path": review}

    # ---- /api/history
    def history(self):
        """One row per update; the `<label>_<stage>` sub-runs of an update are folded into its row (listed in "sub_runs").
        A sub-run whose update folder is gone is still listed, marked "sub_run": true."""
        rows, runs_rows, updates = [], [], set()
        if os.path.isdir(self.runs):
            for d in os.listdir(self.runs):
                p = os.path.join(self.runs, d)
                st = _read_json(os.path.join(p, "state.json"))
                if isinstance(st, dict) and isinstance(st.get("stages"), dict):
                    o = st.get("opts") or {}
                    stg = sorted((st.get("stages") or {}).values(), key=lambda e: e.get("num", 99))
                    ends = [e.get("kb_sha1_after") for e in stg if e.get("kb_sha1_after")]
                    pend = [e for e in stg if e.get("status") in ("pending", "running") and e.get("num") != 13]
                    summ = os.path.join(p, "UPDATE_SUMMARY.md")
                    info = summarize_update(st)
                    updates.add(d)
                    rows.append({"kind": "update", "label": d, "created": st.get("created"),
                                 "mode": ("look-only" if o.get("no_write") else "write") + (", quick" if o.get("quick") else ""),
                                 "mode_word": "Look only" if o.get("no_write") else "Writes",
                                 "status": (st.get("halt") or {}).get("kind") or ("incomplete" if pend else "finished"),
                                 "outcome": info["outcome"], "tone": info["tone"], "kb_unchanged": info["kb_unchanged"],
                                 "kb_start": st.get("kb_sha1_start"), "kb_end": ends[-1] if ends else None, "sub_runs": [],
                                 "summary": summ if os.path.exists(summ) else None})
                    continue
                rj = _read_json(os.path.join(p, "run.json"))
                if rj:
                    summ = os.path.join(p, "RUN_SUMMARY.md")
                    w = rj.get("write") or {}
                    runs_rows.append({"kind": "run", "label": d, "created": rj.get("started"), "mode": "run",
                                      "status": ("staged only (no write)" if "--no-write" in (rj.get("stopped") or "") else "stopped") if rj.get("stopped") and not w else "ok", "kb_start": rj.get("sha1_before"),
                                      "kb_end": w.get("sha1_after") or rj.get("sha1_before"), "summary": summ if os.path.exists(summ) else None})
        by_label = {r["label"]: r for r in rows}
        for r in runs_rows:
            m = SUB_RUN_RE.match(r["label"])
            if m and m.group("parent") in updates:
                by_label[m.group("parent")]["sub_runs"].append(r["label"])
                continue
            r["sub_run"] = bool(m)
            r["mode_word"] = "Sub-run" if m else "Run"
            r["outcome"] = r["status"]
            rows.append(r)
        rows.sort(key=lambda r: r.get("created") or "", reverse=True)
        return {"rows": rows}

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
            raise Bad(428, "this run can write the production KB; confirmation needed", command=cmdline, kb_sha1=self.kb_sha(), may_do=MAY_DO)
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
                    return self._send(200, PAGE.replace("__TOKEN__", panel.token).encode(), "text/html")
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
<title>kbpipe</title>
<style>
:root{color-scheme:light;
  --font:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --bg:#f7f5f0;--surface:#fff;--surface-2:#efebe3;--ink:#17181c;--ink-2:#44474f;--ink-3:#62656d;--line:#e2ddd2;--line-strong:#cbc5b8;
  --accent:#b4410f;--accent-hover:#983509;--accent-ink:#fff;--accent-soft:#fbeadf;--accent-text:#933208;
  --good:#1d6b40;--good-soft:#e1f1e7;--warn:#6e5410;--warn-soft:#f6f0e1;--danger:#a3241c;--danger-soft:#fbe6e3;--focus:#1f5fd6;--neutral:#8a8d94}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;
  --bg:#121316;--surface:#1b1d21;--surface-2:#25272c;--ink:#f2f0eb;--ink-2:#cdc9c1;--ink-3:#a29f97;--line:#2e3036;--line-strong:#44474e;
  --accent:#f08a4b;--accent-hover:#f5a271;--accent-ink:#1c0e05;--accent-soft:rgb(240 138 75/.14);--accent-text:#f6ad80;
  --good:#6fd09b;--good-soft:rgb(111 208 155/.13);--warn:#e8cf8c;--warn-soft:rgb(230 196 110/.12);--danger:#f3a097;--danger-soft:rgb(243 160 151/.12);
  --focus:#8fb4ff;--neutral:#7d8088}}
*,*::before,*::after{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font);font-size:1rem;line-height:1.5;font-variant-numeric:tabular-nums;caret-color:var(--accent)}
::selection{background:var(--accent-soft);color:var(--ink)}
*{scrollbar-color:var(--line-strong) transparent}
h1,h2,h3,p,ul,ol{margin:0}ul,ol{padding:0;list-style:none}
a{color:var(--accent-text);text-underline-offset:.2em}a:hover{color:var(--accent-hover)}
button,input,select{font:inherit;color:inherit}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px;border-radius:6px}
.mono,code{font-family:var(--mono);font-size:.875rem}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.ic{width:1em;height:1em;flex:none;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;vertical-align:-.125em}
.wrap{max-width:1120px;margin:0 auto;padding:0 24px}
header{border-bottom:1px solid var(--line);background:var(--bg)}
.top{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;padding-top:16px}
h1{font-size:1.375rem;font-weight:750;letter-spacing:-.02em}
#kbline{color:var(--ink-2);font-size:.9375rem}
#kbline .fp{font-family:var(--mono);font-size:.8125rem;color:var(--ink-2);cursor:help}
.tz{margin-left:auto;color:var(--ink-3);font-size:.8125rem}
nav{display:flex;gap:4px;margin-top:8px}
nav button{background:none;border:0;border-bottom:3px solid transparent;padding:8px 14px;color:var(--ink-2);cursor:pointer;border-radius:6px 6px 0 0}
nav button:hover{color:var(--ink);background:var(--surface-2)}
nav button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--accent);font-weight:650}
main{padding:24px 0 64px}
section[hidden]{display:none}
.banner{background:var(--danger-soft);color:var(--danger);border:1px solid var(--danger);border-radius:10px;padding:10px 14px;margin:16px 0}
.banner[hidden]{display:none}
h2{font-size:1.125rem;font-weight:700;margin-bottom:12px}
.presets{display:grid;gap:8px;margin-bottom:16px}
.preset{display:flex;gap:12px;align-items:flex-start;padding:14px 16px;border:1px solid var(--line-strong);border-radius:12px;background:var(--surface);cursor:pointer}
.preset:hover{border-color:var(--accent)}
.preset:has(input:checked){border-color:var(--accent);background:var(--accent-soft)}
.preset input{margin-top:5px;accent-color:var(--accent)}
.preset b{display:block}.preset span{color:var(--ink-2);font-size:.9375rem}
.preset .touch{display:block;margin-top:4px;color:var(--ink-3);font-size:.875rem}
details{margin:16px 0;border:1px solid var(--line);border-radius:12px;padding:10px 16px;background:var(--surface)}
summary{cursor:pointer;font-weight:600}
.opts{display:grid;gap:14px;margin-top:14px}
.opts .f{display:grid;gap:4px;font-size:.9375rem}
.opts input[type=text],.opts input[type=number]{padding:8px 10px;border:1px solid var(--line-strong);border-radius:8px;background:var(--bg);max-width:280px}
.checks{display:flex;flex-wrap:wrap;gap:6px 16px}.ck{display:flex;gap:6px;align-items:center}
.hint{color:var(--ink-3);font-size:.875rem}
.btn{border:1px solid var(--line-strong);background:var(--surface);border-radius:10px;padding:9px 16px;cursor:pointer;font-weight:600}
.btn:hover{background:var(--surface-2)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.btn.primary:hover{background:var(--accent-hover)}
.btn:disabled{opacity:.55;cursor:not-allowed}
.btn:disabled:hover{background:inherit}.btn.primary:disabled:hover{background:var(--accent)}
.linkbtn{background:none;border:0;padding:0;color:var(--accent-text);cursor:pointer;text-decoration:underline;text-underline-offset:.2em;font-weight:600}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:8px}
.why{color:var(--warn);font-size:.9375rem;margin-top:8px}
dialog{border:1px solid var(--line-strong);border-radius:14px;background:var(--surface);color:var(--ink);max-width:640px;width:calc(100% - 32px);padding:22px}
dialog::backdrop{background:color-mix(in srgb,var(--ink) 55%,transparent)}
dialog pre{margin:10px 0;padding:10px 12px;background:var(--surface-2);border-radius:8px;white-space:pre-wrap;word-break:break-all}
dialog ul{list-style:disc;padding-left:20px;margin:8px 0 16px;color:var(--ink-2)}
dialog p+p{margin-top:10px}
dialog .row{justify-content:flex-end;margin-top:12px}
/* pipeline map */
.mapbar{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:10px}
.mapbar h2{margin:0}
#map{display:grid;grid-template-columns:3fr 3fr 2fr 5fr;gap:10px}
.phase{border:1px solid var(--line);border-radius:12px;background:var(--surface);padding:10px;min-width:0}
.phase h3{font-size:.9375rem;font-weight:700}
.phase p{color:var(--ink-3);font-size:.8125rem;line-height:1.3;margin:2px 0 8px}
.nodes{display:flex;gap:6px;flex-wrap:wrap}
.node{flex:1 1 72px;min-width:0;display:flex;flex-direction:column;gap:2px;align-items:flex-start;text-align:left;padding:7px 8px;border:1px solid var(--line-strong);border-radius:9px;background:var(--bg);cursor:pointer;color:var(--ink-2)}
.node:hover{border-color:var(--accent);background:var(--surface-2)}
.node .n{display:flex;align-items:center;gap:5px;font-size:.8125rem;font-weight:700}
.node .n .ic{width:15px;height:15px}
.node .nm{font-size:.8125rem;line-height:1.25;color:var(--ink);overflow-wrap:anywhere}
.node .mk{display:flex;gap:4px;min-height:14px;color:var(--ink-3)}
.node .mk .ic{width:13px;height:13px}
.mk .off,.legend .off{opacity:.45}
.node[data-s=pending],.node[data-s=skipped]{color:var(--neutral)}
.node[data-s=running]{border-color:var(--accent);color:var(--accent-text);background:var(--accent-soft);border-width:2px;padding:6px 7px;animation:pulse 1.8s ease-in-out infinite}
.node[data-s=done]{color:var(--good)}.node[data-s=failed]{border-color:var(--danger);color:var(--danger);background:var(--danger-soft)}
.node[data-s=stopped],.node[data-s=stopped_on_limit]{border-color:var(--warn);color:var(--warn);background:var(--warn-soft)}
.node[data-s=skipped]{border-style:dashed}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 rgb(180 65 15/.0)}50%{box-shadow:0 0 0 4px rgb(180 65 15/.22)}}
@media (prefers-reduced-motion:reduce){.node[data-s=running]{animation:none}}
.legend{display:flex;gap:6px 18px;flex-wrap:wrap;margin-top:10px;color:var(--ink-3);font-size:.8125rem;align-items:center}
.legend span{display:inline-flex;gap:5px;align-items:center}
/* now card, result card */
.now{margin:16px 0;padding:16px 18px;border:1px solid var(--line-strong);border-radius:14px;background:var(--surface)}
.now-top{display:flex;gap:12px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.badge{display:inline-flex;gap:7px;align-items:center;padding:4px 12px;border-radius:99px;font-size:.875rem;font-weight:650;border:1px solid}
.badge.look{background:var(--good-soft);color:var(--good);border-color:var(--good)}
.badge.write{background:var(--accent-soft);color:var(--accent-text);border-color:var(--accent)}
.nowline{font-size:1.1875rem;font-weight:600;line-height:1.35;margin-top:10px;overflow-wrap:anywhere}
.nowmeta{margin-top:6px;color:var(--ink-2);font-size:.9375rem}
.bar{height:10px;background:var(--surface-2);border-radius:99px;overflow:hidden;margin-top:10px}
.bar i{display:block;height:100%;background:var(--accent);border-radius:99px;transition:width .6s cubic-bezier(.2,.7,.2,1)}
@media (prefers-reduced-motion:reduce){.bar i{transition:none}}
.callout{margin:16px 0;padding:14px 18px;border-radius:12px;background:var(--warn-soft);color:var(--ink);border:1px solid var(--line)}
.callout.good{background:var(--good-soft)}.callout.bad{background:var(--danger-soft)}
.callout .out{font-size:1.0625rem;font-weight:650;display:flex;gap:8px;align-items:flex-start}
.callout .out .ic{margin-top:.2em;width:1.1em;height:1.1em}
.callout p+p,.callout .chips,.callout .kbline{margin-top:8px}
.callout pre{margin:8px 0;white-space:pre-wrap;word-break:break-all;font-family:var(--mono);font-size:.875rem}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{display:inline-block;padding:2px 10px;border-radius:99px;background:var(--surface-2);border:1px solid var(--line);font-size:.8125rem;font-weight:600;color:var(--ink-2)}
.callout .chip{background:var(--surface)}
/* stage rows */
#stages li{display:grid;grid-template-columns:28px 1fr auto;gap:2px 12px;padding:12px 0;border-bottom:1px solid var(--line);scroll-margin-top:12px}
#stages li:target,#stages li.flash{background:var(--accent-soft);border-radius:8px}
#stages li>.ic{width:22px;height:22px;margin-top:2px}
#stages .t{font-weight:600}#stages .meta{color:var(--ink-3);font-size:.875rem;text-align:right;white-space:nowrap}
#stages .desc{color:var(--ink-3);font-size:.875rem;margin-top:1px}
#stages .chips{margin-top:6px}
#stages details{margin:8px 0 0;padding:6px 12px;border-radius:8px;font-size:.9375rem;color:var(--ink-2)}
#stages details summary{font-size:.875rem}
#stages details p{margin-top:6px;overflow-wrap:anywhere}
.warns{margin-top:6px}.warns li{display:flex;gap:6px;color:var(--warn);font-size:.875rem;overflow-wrap:anywhere}
.warns .ic{margin-top:.25em}
.s-pending,.s-skipped{color:var(--neutral)}.s-pending .t,.s-skipped .t{color:var(--ink-2)}
.s-running{color:var(--accent-text)}.s-done{color:var(--good)}.s-failed{color:var(--danger)}.s-stopped,.s-stopped_on_limit{color:var(--warn)}
#stages .st{font-size:.875rem;font-weight:600}
.logbar{display:flex;gap:16px;align-items:baseline;flex-wrap:wrap;margin-top:20px}
.logbar h2{margin:0}
#log{font-family:var(--mono);font-size:.8125rem;line-height:1.45;background:var(--surface-2);border:1px solid var(--line);border-radius:10px;padding:10px 12px;height:280px;overflow:auto;white-space:pre-wrap;word-break:break-word;margin-top:8px}
#log .bad{color:var(--danger);font-weight:600}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);font-size:.9375rem;vertical-align:top}
th{color:var(--ink-3);font-weight:600;font-size:.8125rem}
tbody tr.open:hover{background:var(--surface-2)}
td.when{white-space:nowrap}td.when .linkbtn{text-align:left;white-space:nowrap}
.empty{color:var(--ink-2);padding:16px 0}
.viewing{display:flex;gap:10px;align-items:center;margin:0 0 12px;color:var(--ink-2);font-size:.9375rem}
@media (max-width:960px){#map{grid-template-columns:1fr 1fr}}
@media (max-width:820px){.wrap{padding:0 14px}#stages li{grid-template-columns:28px 1fr}#stages .meta{grid-column:2;text-align:left}}
@media (max-width:560px){#map{grid-template-columns:1fr}}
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
<symbol id="i-skipped" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M8.5 12h7"/></symbol>
<symbol id="i-web" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/></symbol>
<symbol id="i-ai" viewBox="0 0 24 24"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16v4M17 18h4"/></symbol>
<symbol id="i-kb" viewBox="0 0 24 24"><ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/></symbol>
<symbol id="i-github" viewBox="0 0 24 24"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="9" r="2"/><path d="M6 7v10M18 11c0 4-6 3-12 6"/></symbol>
<symbol id="i-warn" viewBox="0 0 24 24"><path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/></symbol>
<symbol id="i-eye" viewBox="0 0 24 24"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></symbol>
<symbol id="i-write" viewBox="0 0 24 24"><path d="M4 20l1-4L16 5l3 3L8 19z"/><path d="M14 7l3 3"/></symbol>
<symbol id="i-info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/></symbol>
</defs></svg>
<header><div class="wrap">
  <div class="top"><h1>kbpipe</h1><p id="kbline" aria-live="polite">Checking the knowledge base...</p><span class="tz" id="tz"></span></div>
  <nav role="tablist" aria-label="Panel">
    <button role="tab" id="tab-start" aria-selected="true" data-tab="start">Start</button>
    <button role="tab" id="tab-progress" aria-selected="false" data-tab="progress">Progress</button>
    <button role="tab" id="tab-history" aria-selected="false" data-tab="history">History</button>
  </nav>
</div></header>
<main class="wrap">
<div id="gone" class="banner" role="alert" hidden>The panel server stopped. Start it again with ./bin/kbpipe panel. A run that was going keeps running.</div>
<div id="err" class="banner" role="alert" hidden></div>

<section id="p-start" role="tabpanel" aria-labelledby="tab-start">
  <h2>What do you want to run?</h2>
  <div class="presets" role="radiogroup" aria-label="Run type">
    <label class="preset"><input type="radio" name="preset" value="look" aria-label="Look only" checked><div><b>Look only</b><span>Reads the sites and runs every stage on copies. Nothing is written to the KB, pushed or opened.</span><span class="touch">Reads the sites; writes nothing; uses free AI quotas.</span></div></label>
    <label class="preset"><input type="radio" name="preset" value="weekly" aria-label="Weekly refresh"><div><b>Weekly refresh</b><span>Writes new and changed specs and reviews to the KB, pushes a branch and opens a pull request. Skips brochures and review text, so no Claude allowance is used.</span><span class="touch">Writes the KB and opens a PR; free AI quotas only.</span></div></label>
    <label class="preset"><input type="radio" name="preset" value="full" aria-label="Full update"><div><b>Full update</b><span>Everything in the weekly refresh, plus brochures and review text, which use Sonnet and Opus.</span><span class="touch">Writes the KB and opens a PR; also uses Claude (Sonnet, Opus).</span></div></label>
  </div>
  <details><summary>More options</summary>
    <div class="opts">
      <div class="f"><label for="o-max">Model cap (1 to 500, empty for no cap)</label><input type="number" id="o-max" min="1" max="500" aria-label="Model cap"></div>
      <div role="group" aria-labelledby="skip-h"><div id="skip-h">Skip these stages</div><div class="checks" id="o-skip"></div></div>
      <div class="checks"><div class="ck"><input type="checkbox" id="o-nopr" aria-label="No pull request"><label for="o-nopr">No pull request (commit locally only)</label></div><div class="ck"><input type="checkbox" id="o-noverify" aria-label="No verifier"><label for="o-noverify">No verifier</label></div></div>
      <div class="f"><label for="o-label">Label (letters, digits, . _ -; empty for the default)</label><input type="text" id="o-label" maxlength="64" pattern="[A-Za-z0-9_.\-]{1,64}" aria-label="Label"></div>
    </div>
  </details>
  <div class="row"><button class="btn primary" id="go">Start look-only run</button>
    <button class="btn" id="resume" hidden>Resume last update</button>
    <button class="btn" id="redo" hidden>Redo export</button></div>
  <p class="why" id="why"></p>
  <p class="hint" id="llm" style="margin-top:16px"></p>
</section>

<section id="p-progress" role="tabpanel" aria-labelledby="tab-progress" hidden>
  <div class="mapbar"><h2 id="ptitle">Progress</h2><button class="linkbtn" id="howbtn" type="button">How it works</button></div>
  <div id="viewing" class="viewing" hidden></div>
  <div id="map" role="list" aria-label="The 13 stages of an update, in four phases"></div>
  <div class="legend" id="legend" aria-label="What the small icons mean"></div>
  <div class="now" id="now">
    <div class="now-top"><span class="badge look" id="mode"></span><span class="hint" id="stagepos"></span></div>
    <p class="nowline" id="nowline" aria-live="polite">Idle.</p>
    <div class="bar" id="barw" hidden><i id="bar" style="width:0"></i></div>
    <p class="nowmeta" id="nowmeta"></p>
    <div class="row"><button class="btn" id="stop" hidden>Stop after this stage</button><span class="hint" id="stopnote"></span><a href="#" id="startlink" hidden>Start a run</a></div>
  </div>
  <div id="result"></div>
  <p id="pempty" class="empty" hidden>No update yet. Start one from the Start tab.</p>
  <div id="pbody" hidden>
    <ol id="stages"></ol>
    <div class="logbar"><h2>Log</h2><span class="ck"><input type="checkbox" id="rawlines" aria-label="Show raw lines"><label for="rawlines">Show raw lines</label></span></div>
    <div id="log" tabindex="0" role="log" aria-label="Log, last 200 lines"></div>
  </div>
</section>

<section id="p-history" role="tabpanel" aria-labelledby="tab-history" hidden>
  <h2>Past updates and runs</h2>
  <div id="hist"></div>
</section>
</main>

<dialog id="dlg" aria-labelledby="dlg-t"><h2 id="dlg-t">This run writes the knowledge base</h2>
  <p>Exact command:</p><pre class="mono" id="dlg-cmd"></pre>
  <p>KB SHA-1 now: <code id="dlg-sha"></code></p>
  <p>What may happen:</p><ul id="dlg-may"></ul>
  <div class="row"><button class="btn" id="dlg-no">Cancel</button><button class="btn primary" id="dlg-yes">Start and write</button></div>
</dialog>

<dialog id="how" aria-labelledby="how-t"><h2 id="how-t">How an update works</h2>
  <p><b>Where the data comes from.</b> Car sites list the models, variants, prices and specs. Makers' brochures give the official numbers. Review sites give expert scores and owner ratings. You can add Team-BHP pages you saved by hand.</p>
  <p><b>How it is checked.</b> Two sites must agree before a number is trusted. An AI model double-checks changed numbers against the page they came from. Brochures win over sites. Then an audit re-checks a sample.</p>
  <p><b>How the knowledge base is protected.</b> Only one run goes at a time. A backup comes first, then one transaction. The fingerprint is checked before and after. Look-only runs never write.</p>
  <p><b>What reaches the app.</b> The new data is exported, the app's tests run, and a pull request opens for you to review. Nothing is merged automatically.</p>
  <div class="row"><button class="btn primary" id="how-close">Close</button></div>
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
/* the one sentence of the Now card */
function nowSentence(p){
  var i=p&&p.inner;if(!i)return "";
  var v=NOWV[i.stage]||("Running "+i.stage),look=!!(p.opts&&p.opts.no_write);
  if(i.phase==="gates")return look?"Running the safety gates on a copy; nothing is written.":"Running the safety gates before writing.";
  if(i.phase==="verify"&&i.vtotal)return (i.stage==="audit"?"Re-checking the changed cells with AI: ":"Checking changed numbers with AI: ")+i.vdone+" of "+i.vtotal+".";
  if(i.total)return v+": model "+i.done+" of "+i.total+(i.current?" ("+i.current+")":"")+".";
  if(i.done)return v+": model "+i.done+(i.current?" ("+i.current+")":"")+".";
  return v+(i.elapsed!=null?" (running for "+fmtDur(i.elapsed)+")":"")+".";
}
</script>

<script>
(function(){
var TOKEN="__TOKEN__";
var STAGES=["preflight","specs","brochures","reviews","text","saved","audit","export","checks","pages","pr","images","summary"];
var MARK={web:"reads websites",ai:"uses an AI model",kb:"writes the KB",github:"pushes to GitHub"};
var $=function(id){return document.getElementById(id)};
var st={status:null,prog:null,tab:"start",down:false,pending:null,lastActive:false,userTab:false,viewLabel:null,open:{},sig:{},mapKey:null};
var REDUCE=window.matchMedia&&window.matchMedia("(prefers-reduced-motion:reduce)").matches;
function el(tag,attrs,kids){var e=document.createElement(tag);for(var k in (attrs||{})){if(k==="class")e.className=attrs[k];else if(k==="text")e.textContent=attrs[k];else e.setAttribute(k,attrs[k])}
  (kids||[]).forEach(function(c){e.appendChild(typeof c==="string"?document.createTextNode(c):c)});return e}
function api(method,path,body){
  return fetch(path,{method:method,headers:{"X-Panel-Token":TOKEN,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined}).then(function(r){
    st.down=false;$("gone").hidden=true;
    return r.json().then(function(j){return {status:r.status,body:j}})
  },function(){st.down=true;$("gone").hidden=false;throw new Error("down")});
}
function fmtTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
function fmtDateTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})+", "+d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
function fmtDate(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})}
function tzName(){try{var p=new Intl.DateTimeFormat("en-IN",{timeZoneName:"short"}).formatToParts(new Date()).filter(function(x){return x.type==="timeZoneName"})[0];return p?p.value:""}catch(e){return ""}}
function short(h){return h?String(h).slice(0,8):"unknown"}
function svg(name,cls){var s=document.createElementNS("http://www.w3.org/2000/svg","svg");s.setAttribute("aria-hidden","true");s.setAttribute("class","ic"+(cls?" "+cls:""));var u=document.createElementNS("http://www.w3.org/2000/svg","use");u.setAttribute("href","#i-"+name);s.appendChild(u);return s}
function fileLink(p,text){return el("a",{href:"/file?path="+encodeURIComponent(p)+"&token="+encodeURIComponent(TOKEN),target:"_blank",rel:"noopener",text:text})}
function showErr(m){var e=$("err");e.textContent=m||"";e.hidden=!m}
function fp(sha,label){var s=el("span",{class:"fp",tabindex:"0",title:sha||"unknown"},[el("span",{"aria-hidden":"true",text:short(sha)}),el("span",{class:"sr",text:(label||"fingerprint")+" "+(sha||"unknown")})]);return s}

/* tabs */
function setTab(t,user){st.tab=t;if(user)st.userTab=true;["start","progress","history"].forEach(function(n){$("p-"+n).hidden=n!==t;$("tab-"+n).setAttribute("aria-selected",n===t?"true":"false")});if(t==="history")loadHist();if(t==="progress")pollProgress()}
Array.prototype.forEach.call(document.querySelectorAll("nav button"),function(b){b.addEventListener("click",function(){setTab(b.dataset.tab,true)})});
$("tz").textContent="times in "+tzName();
$("howbtn").addEventListener("click",function(){$("how").showModal();$("how-close").focus()});
$("how-close").addEventListener("click",function(){$("how").close()});
$("startlink").addEventListener("click",function(e){e.preventDefault();setTab("start",true)});

/* skip checkboxes */
STAGES.slice(0,12).forEach(function(n){var c=el("input",{type:"checkbox",value:n,id:"sk-"+n,"aria-label":"Skip "+n});$("o-skip").appendChild(el("div",{class:"ck"},[c,el("label",{for:"sk-"+n,text:n})]))});

function preset(){return document.querySelector("input[name=preset]:checked").value}
var BTN={look:"Start look-only run",weekly:"Start weekly refresh",full:"Start full update"};
function options(){var o={};var m=$("o-max").value.trim();if(m)o.max_models=parseInt(m,10);
  var sk=Array.prototype.filter.call($("o-skip").querySelectorAll("input"),function(c){return c.checked}).map(function(c){return c.value});if(sk.length)o.skip_stages=sk;
  if($("o-nopr").checked)o.no_pr=true;if($("o-noverify").checked)o.no_verify=true;var l=$("o-label").value.trim();if(l)o.label=l;return o}
function refreshGo(){
  $("go").textContent=BTN[preset()];
  var s=st.status,why="";
  if(s){if(s.lock||s.child_alive)why="A run is going ("+((s.lock&&s.lock.label)||"started from this panel")+"). Wait for it or stop it from the Progress tab.";
    else if(s.kb_busy)why="The knowledge base is busy: "+s.kb_busy}
  $("go").disabled=!!why||!s;$("why").textContent=why;
  var p=st.prog;var latest=p&&p.label&&!p.active;
  var resumable=latest&&((p.halt)||p.stages.some(function(x){return x.status==="pending"&&x.name!=="summary"}));
  $("resume").hidden=!resumable;$("resume").disabled=!!why;
  var exp=latest&&p.stages.some(function(x){return x.name==="export"&&x.status==="done"});
  $("redo").hidden=!exp;$("redo").disabled=!!why;if(p&&p.label)$("redo").textContent="Redo export ("+p.label+")";
}
document.querySelectorAll("input[name=preset]").forEach(function(r){r.addEventListener("change",refreshGo)});

/* starting */
function post(path,body){showErr("");return api("POST",path,body).then(function(r){
  if(r.status===428){confirmDialog(path,body,r.body);return}
  if(r.status!==200){showErr(r.body.error||("Request failed ("+r.status+")"));return}
  st.viewLabel=null;st.starting={label:r.body.label||null,prev:st.prog&&st.prog.label,at:Date.now()};st.userTab=false;setTab("progress");renderProgress();pollAll()},function(){})}
function confirmDialog(path,body,info){
  $("dlg-cmd").textContent=info.command;$("dlg-sha").textContent=info.kb_sha1||"unknown";
  var ul=$("dlg-may");ul.textContent="";(info.may_do||[]).forEach(function(t){ul.appendChild(el("li",{text:t}))});
  st.pending={path:path,body:body};$("dlg").showModal();$("dlg-no").focus()}
$("dlg-no").addEventListener("click",function(){st.pending=null;$("dlg").close()});
$("dlg-yes").addEventListener("click",function(){var p=st.pending;st.pending=null;$("dlg").close();if(p){p.body.confirm=true;post(p.path,p.body)}});
$("go").addEventListener("click",function(){post("/api/start",{preset:preset(),options:options()})});
$("resume").addEventListener("click",function(){post("/api/resume",{label:st.prog.label})});
$("redo").addEventListener("click",function(){post("/api/redo-export",{label:st.prog.label})});
$("stop").addEventListener("click",function(){$("stop").disabled=true;api("POST","/api/stop",{}).then(function(r){if(r.status!==200)showErr(r.body.error);pollProgress()},function(){})});

/* header: the knowledge base state, then the fingerprint */
function renderStatus(){var s=st.status;if(!s)return;var run=s.active_label||(s.lock&&s.lock.label)||(s.child_alive&&s.latest_label)||null;
  var busyRun=s.lock||s.child_alive,text;
  if(busyRun)text="Knowledge base: in use by run "+(run||"started from this panel");
  else if(s.kb_busy)text="Knowledge base: busy (another program)";
  else text="Knowledge base: free";
  var parts=[text];if(s.changelog&&s.changelog.date)parts.push("last written "+fmtDate(s.changelog.date));
  var k=$("kbline");k.textContent="";k.appendChild(document.createTextNode(parts.join(" \u00b7 ")+" \u00b7 fingerprint "));k.appendChild(fp(s.kb_sha1,"fingerprint, full SHA-1"));k.title=s.kb_busy||"";
  document.title=(busyRun?"Run going: "+(run||"started from this panel")+" \u00b7 ":"")+"kbpipe";
  var l=s.llm;$("llm").textContent=l===null?"LLM calls today: not tracked.":"LLM calls today: "+l.filter(function(x){return x.used>0}).map(function(x){return x.backend+" "+x.used+"/"+x.limit}).join(", ")||"none used";
  if(l&&!l.some(function(x){return x.used>0}))$("llm").textContent="LLM calls today: none used yet.";
  var active=!!busyRun;
  if(active&&!st.lastActive&&!st.userTab){st.viewLabel=null;setTab("progress")}
  st.lastActive=active;refreshGo()}

/* progress */
var ICON={pending:"pending",running:"running",done:"done",failed:"failed",stopped_on_limit:"stopped_on_limit",stopped:"stopped",skipped:"skipped"};
var WORDS={pending:"pending",running:"running",done:"done",failed:"failed",stopped_on_limit:"stopped on a limit",stopped:"stopped by you",skipped:"skipped"};
function stageState(s,halt){if(halt&&halt.stage===s.name&&halt.kind==="stopped_by_owner"&&s.status==="pending")return "stopped";return s.status}
function stillStarting(p){var g=st.starting;if(!g)return false;
  if(Date.now()-g.at>20000){st.starting=null;return false}
  var fresh=p&&p.label&&(g.label?(p.label===g.label&&p.active):p.label!==g.prev);
  if(fresh){st.starting=null;return false}
  return true}
function markerIcons(markers,off){return markers.map(function(m){var x=svg(m);if(off&&off[m])x.setAttribute("class","ic off");return x})}
function offMarkers(opts){var o={};if(opts&&opts.no_write){o.kb=true;o.github=true}else if(opts&&opts.no_pr)o.github=true;return o}
function markerWords(markers,off){return markers.map(function(m){return MARK[m]+(off[m]?" (not in this run)":"")})}

/* the map is built once per set of stages and updated in place, so keyboard focus survives the 2-second refresh */
function buildMap(info,phases){
  var key=JSON.stringify(phases)+Object.keys(info).join();if(st.mapKey===key)return;st.mapKey=key;
  var m=$("map");m.textContent="";
  phases.forEach(function(ph){
    var names=Object.keys(info).filter(function(n){return info[n].phase===ph.id}).sort(function(a,b){return info[a].num-info[b].num});
    var nodes=el("div",{class:"nodes"});
    names.forEach(function(n){var i=info[n];
      var b=el("button",{class:"node",type:"button","data-stage":n,"data-s":"pending"},[el("span",{class:"n"},[svg("pending"),el("span",{text:String(i.num)})]),el("span",{class:"nm",text:i.short}),el("span",{class:"mk"})]);
      b.addEventListener("click",function(){goStage(n)});nodes.appendChild(b)});
    m.appendChild(el("div",{class:"phase",role:"listitem"},[el("h3",{text:ph.name}),el("p",{text:ph.blurb}),nodes]))});
  var lg=$("legend");lg.textContent="";lg.appendChild(document.createTextNode("Touches:"));
  Object.keys(MARK).forEach(function(k){lg.appendChild(el("span",{},[svg(k),document.createTextNode(MARK[k])]))});
}
function goStage(n){var r=$("stage-"+n);if(!r)return;r.scrollIntoView({behavior:REDUCE?"auto":"smooth",block:"center"});r.setAttribute("tabindex","-1");r.focus({preventScroll:true});r.classList.add("flash");setTimeout(function(){r.classList.remove("flash")},1600)}
function updateMap(p){
  var info=p.stage_info,by={};(p.stages||[]).forEach(function(s){by[s.name]=s});var off=offMarkers(p.opts);
  Array.prototype.forEach.call($("map").querySelectorAll(".node"),function(b){
    var n=b.getAttribute("data-stage"),i=info[n],s=by[n],k=s?stageState(s,p.halt):"pending";
    b.setAttribute("data-s",k);
    var ic=b.querySelector(".n .ic");ic.firstChild.setAttribute("href","#i-"+(ICON[k]||"pending"));
    var mk=b.querySelector(".mk");mk.textContent="";markerIcons(i.markers,off).forEach(function(x){mk.appendChild(x)});
    var w=markerWords(i.markers,off);
    b.setAttribute("aria-label","Stage "+i.num+", "+i.short+": "+(WORDS[k]||k)+(w.length?". It "+w.join(", ")+".":".")+" Jump to its details.");
    b.title=i.desc})}

function chipEls(chips){return (chips||[]).map(function(c){return el("span",{class:"chip",text:c.text})})}
function renderNow(p){
  var look=!!(p.opts&&p.opts.no_write),i=p.inner,bar=$("barw"),mode=$("mode");
  mode.className="badge "+(look?"look":"write");mode.textContent="";mode.appendChild(svg(look?"eye":"write"));
  mode.appendChild(document.createTextNode(look?"Look only \u00b7 the knowledge base will not be written":"This run writes the knowledge base"));
  var running=p.stages.filter(function(s){return s.status==="running"})[0];
  $("stagepos").textContent=running?"stage "+running.num+" of "+p.stages.length:"";
  var line=$("nowline"),meta=$("nowmeta"),stop=$("stop"),note=$("stopnote");bar.hidden=true;meta.textContent="";
  var modelStop=!!(i&&i.stop_scope==="model");
  if(p.active){
    line.textContent=(i?nowSentence(p):"")||"Starting\u2026";
    if(i&&i.total&&i.phase!=="gates"&&i.phase!=="verify"){bar.hidden=false;$("bar").style.width=Math.min(100,Math.round(100*i.done/i.total))+"%"}
    else if(i&&i.phase==="verify"&&i.vtotal){bar.hidden=false;$("bar").style.width=Math.min(100,Math.round(100*i.vdone/i.vtotal))+"%"}
    var bits=[];if(i&&i.elapsed!=null)bits.push("this stage "+fmtDur(i.elapsed));if(p.elapsed_run!=null)bits.push("whole run "+fmtDur(p.elapsed_run));
    var eta=i&&fmtEta(i.eta_seconds);if(eta)bits.push(eta+" in this stage");
    meta.textContent=bits.join(" \u00b7 ");
    stop.hidden=false;stop.textContent=modelStop?"Stop after this model":"Stop after this stage";stop.disabled=!!p.stop_requested;
    note.textContent=p.stop_requested?(modelStop?"Stopping after the current model.":"Stopping when this stage ends"+(eta?" ("+eta+")":"")+"."):"";
    $("startlink").hidden=true}
  else{
    var idle=p.halt?"":"Not running.";
    var shown=resultShown(p);line.hidden=shown;line.textContent=shown?"":(idle||"Not running.");stop.hidden=true;note.textContent="";$("startlink").hidden=false}
  if(p.active)line.hidden=false}
function resultShown(p){return !p.active&&(!!p.halt||p.stages.every(function(x){return x.status==="done"||x.status==="skipped"}))}
function renderResult(p){
  var h=$("result");h.textContent="";if(p.active)return;
  var s=p.summary_info||{},tone=s.tone||"warn";
  var done=p.stages.every(function(x){return x.status==="done"||x.status==="skipped"});
  var stg=p.halt?p.stages.filter(function(x){return x.name===p.halt.stage})[0]:null;
  var at=stg?stg.num+", "+(stg.short||stg.title):(p.halt?p.halt.stage:"");
  var during=stg&&stg.status==="stopped";
  var after=during&&p.halt.why?String(p.halt.why).replace(/^stopped by you /,""):"";
  var kinds={stopped_by_owner:(during?"You stopped the update during stage ":"You stopped the update before stage ")+at+(after?" "+after+". Nothing from that stage was kept. Resume runs it again from its start.":"."),stopped_on_limit:"The update stopped on a usage limit at stage "+at+". "+(p.halt&&p.halt.why||""),failed:"The update failed at stage "+at+". "+(p.halt&&p.halt.why||"")};
  if(!p.halt&&!done)return;
  var box=el("div",{class:"callout"+(tone==="bad"?" bad":(tone==="ok"?" good":""))});
  box.appendChild(el("p",{class:"out"},[svg(tone==="ok"?"done":(tone==="bad"?"failed":"warn")),el("span",{text:s.outcome||"The update ended."})]));
  if(p.halt)box.appendChild(el("p",{text:kinds[p.halt.kind]||("The update stopped at stage "+at+". "+(p.halt.why||""))}));
  var tc=chipEls(s.totals);if(tc.length)box.appendChild(el("div",{class:"chips"},tc));
  box.appendChild(el("p",{class:"kbline"},["Knowledge base fingerprint: ",fp(s.kb_start,"before, full SHA-1")," \u2192 ",fp(s.kb_end||s.kb_start,"after, full SHA-1"),document.createTextNode(s.kb_unchanged?" (unchanged)":(s.kb_end&&s.kb_end!==s.kb_start?" (changed)":""))]));
  var l=el("p",{class:"hint"},[]);
  if(s.pr_url&&/^https:\/\//.test(s.pr_url)){l.appendChild(el("a",{href:s.pr_url,target:"_blank",rel:"noopener",text:"Pull request"}));l.appendChild(document.createTextNode("  "))}
  if(p.summary_path){l.appendChild(fileLink(p.summary_path,"Summary"));l.appendChild(document.createTextNode("  "))}
  if(p.review_path)l.appendChild(fileLink(p.review_path,"Review file"));
  if(l.childNodes.length)box.appendChild(l);
  if(p.halt){box.appendChild(el("pre",{text:p.halt.resume}));var r=el("div",{class:"row"},[copyBtn(p.halt.resume)]);
    var b=el("button",{class:"btn primary",type:"button",text:"Resume"});b.addEventListener("click",function(){post("/api/resume",{label:p.label})});r.appendChild(b);box.appendChild(r)}
  h.appendChild(box)}
function copyBtn(text){var b=el("button",{class:"btn",type:"button",text:"Copy"});b.addEventListener("click",function(){if(navigator.clipboard)navigator.clipboard.writeText(text).then(function(){b.textContent="Copied"},function(){b.textContent="Copy failed"});else b.textContent="Select and copy"});return b}
function renderStages(p){
  var sig=JSON.stringify([p.stages,p.halt,p.opts]);if(st.sig.stages===sig)return;st.sig.stages=sig;
  var ul=$("stages"),off=offMarkers(p.opts);ul.textContent="";
  p.stages.forEach(function(s){var k=stageState(s,p.halt);
    var meta=[s.started?fmtTime(s.started):"",s.seconds!=null?fmtDur(s.seconds):""].filter(Boolean).join(" \u00b7 ");
    var main=el("div",{},[el("div",{},[el("span",{class:"t",text:s.num+". "+(s.short||s.title)}),el("span",{class:"st",text:" \u2013 "+(WORDS[k]||k)})]),el("p",{class:"desc",text:s.desc||s.title||""})]);
    var ch=chipEls(s.chips);if(ch.length)main.appendChild(el("div",{class:"chips"},ch));
    if(s.warnings&&s.warnings.length){var w=el("ul",{class:"warns"});s.warnings.forEach(function(t){w.appendChild(el("li",{},[svg("warn"),el("span",{text:t})]))});main.appendChild(w)}
    if(s.result){var d=el("details",{},[el("summary",{text:"Details"}),el("p",{text:s.result})]);if(st.open[s.name])d.open=true;
      d.addEventListener("toggle",function(){st.open[s.name]=d.open});main.appendChild(d)}
    ul.appendChild(el("li",{class:"s-"+k,id:"stage-"+s.name},[svg(ICON[k]||"pending"),main,el("div",{class:"meta",text:meta})]))})}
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
  var p=st.prog;
  if(p&&p.stage_info)buildMap(p.stage_info,p.phases);
  var vb=$("viewing");
  if(stillStarting(p)){$("pempty").textContent="Starting\u2026";$("pempty").hidden=false;$("pbody").hidden=true;$("ptitle").textContent=st.starting&&st.starting.label?"Update "+st.starting.label:"Starting a new update";$("now").hidden=true;$("result").textContent="";
    if(p&&p.stage_info)updateMap({stage_info:p.stage_info,stages:[],opts:null,halt:null});return}
  $("pempty").textContent="No update yet. Start one from the Start tab.";$("now").hidden=false;
  if(!p||!p.label){$("pempty").hidden=false;$("pbody").hidden=true;$("ptitle").textContent="Progress";$("now").hidden=true;$("result").textContent="";vb.hidden=true;if(p&&p.stage_info)updateMap({stage_info:p.stage_info,stages:[],opts:null,halt:null});return}
  $("pempty").hidden=true;$("pbody").hidden=false;$("ptitle").textContent="Update "+p.label;
  vb.hidden=!st.viewLabel;
  if(st.viewLabel){vb.textContent="";vb.appendChild(el("span",{text:"Showing "+p.label+" from History."}));var bk=el("button",{class:"linkbtn",type:"button",text:"Back to the latest"});bk.addEventListener("click",function(){st.viewLabel=null;st.sig={};pollProgress()});vb.appendChild(bk)}
  updateMap(p);renderNow(p);renderResult(p);renderStages(p);renderLog(p)}

/* history */
function loadHist(){api("GET","/api/history").then(function(r){var h=$("hist");h.textContent="";var rows=r.body.rows||[];
  if(!rows.length){h.appendChild(el("p",{class:"empty",text:"No updates yet. Start one from the Start tab."}));return}
  var t=el("table",{},[el("thead",{},[el("tr",{},["When","Mode","What happened","KB fingerprint"].map(function(x){return el("th",{text:x})}))])]);var tb=el("tbody");
  rows.forEach(function(x){
    var first;
    if(x.kind==="update"){first=el("button",{class:"linkbtn",type:"button","aria-label":"Open update "+x.label+" on the Progress tab",text:fmtDateTime(x.created)||x.label});first.addEventListener("click",function(){openUpdate(x.label)})}
    else first=x.summary?fileLink(x.summary,fmtDateTime(x.created)||x.label):document.createTextNode(fmtDateTime(x.created)||x.label);
    var sub=x.kind==="update"?"":(x.sub_run?"sub-run; its update is gone":"");
    var same=x.kb_start&&x.kb_end&&x.kb_start===x.kb_end;
    var kbt=el("td",{class:"mono"},[document.createTextNode(same?"unchanged \u00b7 "+short(x.kb_start):short(x.kb_start)+" \u2192 "+short(x.kb_end))]);
    var tr=el("tr",{class:x.kind==="update"?"open":""},[el("td",{class:"when"},[first,el("div",{class:"hint",text:x.label+(sub?" \u00b7 "+sub:"")})]),el("td",{text:x.mode_word||x.mode}),el("td",{text:(x.outcome||x.status||"").replace(/^Look only \u00b7 /,"").replace(/_/g," ").replace(/^./,function(c){return c.toUpperCase()})}),kbt]);
    if(x.kind==="update")tr.addEventListener("click",function(e){if(e.target.tagName!=="BUTTON")openUpdate(x.label)});
    tb.appendChild(tr)});t.appendChild(tb);h.appendChild(t)},function(){})}
function openUpdate(label){st.viewLabel=label;st.sig={};st.userTab=true;setTab("progress",true)}

/* polling */
function pollStatus(){return api("GET","/api/status").then(function(r){st.status=r.body;renderStatus()},function(){})}
function pollProgress(){var path="/api/progress"+(st.viewLabel?"?label="+encodeURIComponent(st.viewLabel):"");
  return api("GET",path).then(function(r){if(r.status===200){st.prog=r.body;renderProgress();refreshGo()}else if(r.status===404&&st.viewLabel){st.viewLabel=null}},function(){})}
function pollAll(){return pollStatus().then(pollProgress)}
function loop(){pollAll().then(function(){var s=st.status;var active=s&&(s.lock||s.child_alive);setTimeout(loop,active?2000:10000)},function(){setTimeout(loop,10000)})}
loop();refreshGo();
})();
</script>
</body>
</html>
'''
