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

from . import kb, llm, runlock, update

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
    "preflight": {"num": 1, "phase": "find", "short": "Backup", "markers": [],
                  "desc": "Checks the database is free, notes its fingerprint (SHA-1) and the disk space, and makes a backup."},
    "specs": {"num": 2, "phase": "find", "short": "New cars", "markers": ["web", "ai", "kb"],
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
    "checks": {"num": 9, "phase": "publish", "short": "App tests", "markers": [],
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
    return "{:,} {}".format(n, one if n == 1 else (many or one + "s"))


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
                add("cells_read", n, _plural(n, "value") + " read" if n is not None else "")
            wrote = bool(d.get("wrote"))      # a look-only run only finds what it would change
            for key, word, staged in (("filled", "empty value{s} filled", "empty value{s} can be filled"), ("changed", "value{s} changed", "value{s} to change"),
                                      ("variants_added", "variant{s} added", "variant{s} to add")):
                n = _count(d.get(key))
                if n is not None:
                    add(key, n, "{:,} {}".format(n, (word if wrote else staged).replace("{s}", "" if n == 1 else "s")))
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
                add("ops", n, "{:,} change{} {}".format(n, "" if n == 1 else "s", "written" if d.get("wrote") else "staged") if n else "no changes to write")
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
            add("audited", n, _plural(n, "value") + " audited" if n is not None else "")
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


# ------------------------------------------------------------------ facts for the map (v4)
SUB_STAGES = ("specs", "brochures", "reviews", "text", "saved", "audit")
TOOL_KEYS = (("gemini", "gemini"), ("gpt-oss", "groq"), ("groq", "groq"), ("claude", "claude"), ("sonnet", "claude"), ("opus", "claude"))
TOOL_ORDER = ("gemini", "groq", "claude")
DEFAULT_TOOLS = {"specs": ["gemini", "groq"], "brochures": ["claude"], "text": ["claude"], "saved": ["claude"], "audit": ["gemini"],
                 "checks": ["pytest"], "pr": ["github"]}
CARS_CAP = 40000000     # the biggest change-set read for the makers of added cars (separate from READ_CAP)
CALLS_CAP = 20000000    # the biggest llm_calls.jsonl read for the model names
BLANK_RE = re.compile(r"(\d+) blank cell\(s\) filled, (\d+) stored value\(s\) changed, (\d+) confirmed")


def _n(x):
    """An int that is not a bool, else None."""
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _fmt(n):
    return "{:,}".format(n)


def _pl(n, one, many=None):
    return "%s %s" % (_fmt(n), one if n == 1 else (many or one + "s"))


def tools_from_models(models):
    """gemini*, gpt-oss*/groq, claude*/sonnet/opus -> tool ids, in a fixed order; other names are ignored."""
    found = set()
    for m in models or []:
        s = str(m).lower()
        for key, tool in TOOL_KEYS:
            if key in s:
                found.add(tool)
                break
    return [t for t in TOOL_ORDER if t in found]


def _blanks(entry):
    """(filled, changed, confirmed) of a specs or brochures stage: data first, then a strict regex over the result text; None when unknown."""
    d = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    got = [_count(d.get(k)) for k in ("filled", "changed", "confirmed")]
    if None in got and isinstance(entry.get("result"), str):
        m = BLANK_RE.search(entry["result"])
        if m:
            got = [g if g is not None else int(m.group(i + 1)) for i, g in enumerate(got)]
    return tuple(got)


def _sum_key(groups, key):
    """The sum of an int field over a list of group dicts; None when any group lacks it."""
    tot = 0
    for g in groups:
        v = _n(g.get(key))
        if v is None:
            return None
        tot += v
    return tot


def audit_counts(d):
    """{"n","match","mismatch","unchecked"} of an audit stage's data (sum of by_group, else overall); None when it cannot be read."""
    if not isinstance(d, dict):
        return None
    bg = d.get("by_group")
    groups = [g for g in bg.values() if isinstance(g, dict) and _n(g.get("n")) is not None and _n(g.get("match")) is not None] if isinstance(bg, dict) else []
    if not groups:
        ov = d.get("overall")
        groups = [ov] if isinstance(ov, dict) and _n(ov.get("n")) is not None and _n(ov.get("match")) is not None else []
    if not groups:
        return None
    un, ve = _sum_key(groups, "unreachable"), _sum_key(groups, "verifier_error")
    return {"n": _sum_key(groups, "n"), "match": _sum_key(groups, "match"), "mismatch": _sum_key(groups, "mismatch"),
            "unchecked": None if un is None or ve is None else un + ve}


def _tests_text(e, d):
    """The pytest summary of the checks stage: data.tests when it starts with a count, else the result text ('tests 938 passed, ...')."""
    t = d.get("tests") if isinstance(d.get("tests"), str) else ""
    if re.match(r"\s*\d+ passed", t):
        return t
    r = e.get("result") if isinstance(e.get("result"), str) else ""
    m = re.search(r"\btests (\d+ passed[^;]*)", r)
    return m.group(1) if m else ""


def stage_wrote(e):
    """True or False when the stage says so (data.wrote), else from its fingerprints (changed during the stage = it wrote); None when unknown."""
    d = e.get("data") if isinstance(e, dict) and isinstance(e.get("data"), dict) else {}
    if isinstance(d.get("wrote"), bool):
        return d["wrote"]
    b, a = (e.get("kb_sha1_before"), e.get("kb_sha1_after")) if isinstance(e, dict) else (None, None)
    return b != a if isinstance(b, str) and isinstance(a, str) and b and a else None


def _tile_facts(name, e, d, sr, look=False):
    """(tile, facts, counts) of a finished stage. Anything that is not in the data is left out; nothing is invented."""
    rj = sr.get("rj") if isinstance(sr.get("rj"), dict) else {}
    stats = rj.get("stats") if isinstance(rj.get("stats"), dict) else {}
    wrote = bool(stage_wrote(e))
    tile, facts, counts = None, [], None
    if name == "preflight":
        if d or look:
            has = bool((d or {}).get("backup"))
            tile = "Made" if has else ("Not needed, look only" if look else "Not recorded")
            facts.append(["Backup", tile])
            gb = (d or {}).get("disk_free_gb")
            if isinstance(gb, (int, float)) and not isinstance(gb, bool):
                facts.append(["Disk space", "%d GB free" % round(gb)])
    elif name == "specs":
        nm, added = _count(d.get("new_models")), _count(stats.get("models_added"))
        var = _count(stats.get("variants_added"))
        filled = _blanks(e)[0]
        if wrote and added is not None:
            tile = "No cars added" if added == 0 else _pl(added, "car") + " added"
        elif nm is not None:
            tile = "No new cars found" if nm == 0 else _pl(nm, "new car") + " found"
        if nm is not None:
            facts.append(["New cars found", _fmt(nm)])
        if wrote and added is not None:
            facts.append(["Added", _fmt(added) + (", in %s" % _pl(var, "variant") if var is not None else "")])
        if filled is not None:
            facts.append(["Blanks filled" if wrote else "Blanks that could be filled", _fmt(filled)])
        ov = rj["verify"].get("overall") if isinstance(rj.get("verify"), dict) else None
        if isinstance(ov, dict) and _n(ov.get("n")) and _n(ov.get("match")) is not None:
            facts.append(["Values checked", "%s of %s match" % (_fmt(ov["match"]), _fmt(ov["n"]))])
    elif name == "brochures":
        models = _count(d.get("models"))
        filled, _c, confirmed = _blanks(e)
        if wrote and filled is not None:
            tile = "No blanks filled" if filled == 0 else _pl(filled, "blank") + " filled"
        elif models is not None:
            tile = "No models read" if models == 0 else _pl(models, "model") + " read"
        if models is not None:
            facts.append(["Models covered", _fmt(models)])
        if filled is not None:
            facts.append(["Blanks filled" if wrote else "Blanks that could be filled", _fmt(filled)])
        if confirmed is not None:
            facts.append(["Values confirmed", _fmt(confirmed)])
    elif name in ("reviews", "text", "saved"):
        ops = _count(d.get("ops"))
        if ops is not None:
            word = "review entry" if name == "reviews" else "change"
            many = "review entries" if name == "reviews" else None
            tile = "Nothing new" if ops == 0 else _pl(ops, word, many) + (" saved" if wrote else " found")
            facts.append([("Review entries" if name == "reviews" else "Changes") + (" saved" if wrote else " found"), _fmt(ops)])
        calls = _n(d.get("llm_calls"))
        if name in ("text", "saved") and calls is not None:
            facts.append(["AI calls", _fmt(calls)])
    elif name == "audit":
        counts = audit_counts(d)
        if counts and counts["n"] and counts["match"] is not None:
            tile = "%s of %s match" % (_fmt(counts["match"]), _fmt(counts["n"]))
            facts.append(["Match", "%s of %s" % (_fmt(counts["match"]), _fmt(counts["n"]))])
            if counts["mismatch"] is not None:
                facts.append(["Wrong", _fmt(counts["mismatch"])])
            if counts["unchecked"] is not None:
                facts.append(["Could not be checked", _fmt(counts["unchecked"])])
        else:
            counts = None
    elif name == "export":
        n = _count(d.get("changed_files"))
        if n is not None:
            tile = "No files changed" if n == 0 else _pl(n, "file") + " updated"
            facts.append(["Files updated", _fmt(n)])
    elif name == "checks":
        src = _tests_text(e, d)
        m = re.match(r"\s*(\d+) passed", src)
        if m:
            passed = int(m.group(1))
            failed, skipped = re.search(r"\b(\d+) failed", src), re.search(r"\b(\d+) skipped", src)
            tile = "%s passed" % _fmt(passed) + (", %s failed" % _fmt(int(failed.group(1))) if failed and int(failed.group(1)) else "")
            facts.append(["Passed", _fmt(passed)])
            if failed:
                facts.append(["Failed", _fmt(int(failed.group(1)))])
            if skipped:
                facts.append(["Skipped", _fmt(int(skipped.group(1)))])
        ea = d.get("eval_after")
        z = re.match(r"^(\d+) of (\d+)$", ea["zero_violations"]) if isinstance(ea, dict) and isinstance(ea.get("zero_violations"), str) else None
        if z and int(z.group(1)) <= int(z.group(2)):
            facts.append(["Searches breaking a rule", "%s of %s" % (_fmt(int(z.group(2)) - int(z.group(1))), _fmt(int(z.group(2))))])
    elif name == "pages":
        tile = "Updated"
    elif name == "pr":
        url = d.get("url")
        if url:
            num = pr_number(url)
            tile = "No. %s opened" % num if num else "Opened"
            facts += [["Pull request", ("No. %s" % num) if num else "Opened"], ["Merging", "You decide"]]
        else:
            tile = "Not opened"
    elif name == "images":
        need = _count(d.get("need_human"))
        if need is not None:
            tile = "None to pick" if need == 0 else "%s need%s a pick" % (_pl(need, "car"), "s" if need == 1 else "")
            facts.append(["Cars with photos to pick", _fmt(need)])
            for label, key in (("No usable picture", "no_candidate"), ("No brochure", "no_brochure")):
                k = _count(d.get(key))
                if k is not None:
                    facts.append([label, _fmt(k)])
    elif name == "summary":
        tile = "Ready"
        facts.append(["Report", "Written"])
    return tile, facts[:4], counts


def stage_facts(name, entry, sub_run=None, skipped=False, look=False):
    """What the map shows for one stage: `tile` (short text or None), `facts` (up to 4 [label, value]), `tools` (ids), `counts` (audit only).
    Tolerant of missing or wrong-typed data: gives None or [] rather than raising or inventing a 0. Only a finished stage has a tile."""
    out = {"tile": None, "facts": [], "tools": [], "counts": None}
    try:
        e = entry if isinstance(entry, dict) else {}
        sr = sub_run if isinstance(sub_run, dict) else {}
        if not (skipped or e.get("status") == "skipped"):
            out["tools"] = tools_from_models(sr.get("models")) or list(DEFAULT_TOOLS.get(name, []))
        if e.get("status") == "done":
            d = e.get("data") if isinstance(e.get("data"), dict) else {}
            out["tile"], out["facts"], out["counts"] = _tile_facts(name, e, d, sr, look)
    except (TypeError, ValueError, AttributeError, KeyError, IndexError):
        out["tile"], out["facts"], out["counts"] = None, [], None
    return out


def replayable(st):
    """A run the page can replay: no halt, no stage pending, running, failed or stopped, and at least 6 stages done."""
    if not isinstance(st, dict) or st.get("halt") or not isinstance(st.get("stages"), dict):
        return False
    status = [e.get("status") for e in st["stages"].values() if isinstance(e, dict)]
    return not any(s in ("pending", "running", "failed", "stopped", "stopped_on_limit") for s in status) and status.count("done") >= 6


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


def db_changed(st, writes=None):
    """Did the database change during this update? True / False / None (not known).
    Order: (1) evidence of a change: first known fingerprint against the last known one, a write record or a stage whose fingerprints differ,
    a stage that says it wrote with nothing to compare; (2) a started stage that left no after-fingerprint makes it unknown; (3) no_write
    (a look-only run cannot write, and (1) already caught an earlier real write); (4) all fingerprints equal -> False."""
    if not isinstance(st, dict):
        return None
    o = st.get("opts") if isinstance(st.get("opts"), dict) else {}
    stg = sorted((e for e in (st.get("stages") or {}).values() if isinstance(e, dict)), key=lambda e: e.get("num", 99) if isinstance(e.get("num"), int) else 99)
    start = st.get("kb_sha1_start") if isinstance(st.get("kb_sha1_start"), str) and st.get("kb_sha1_start") else None
    valid = [e for e in stg if e.get("status") != "running"]     # a running step has no valid after-fingerprint: the runner leaves a stale one after a resume
    end = _kb_end(valid)
    if start and end and start != end:
        return True
    for w in writes or []:
        b, a2 = w.get("sha1_before"), w.get("sha1_after")
        if isinstance(b, str) and isinstance(a2, str) and b != a2:
            return True
    for e in valid:
        b, a2 = e.get("kb_sha1_before"), e.get("kb_sha1_after")
        if isinstance(b, str) and isinstance(a2, str) and b and a2 and b != a2:
            return True
        if stage_wrote(e) is True and not (b and a2):
            return True
    unknown = False
    for e in stg:
        if e.get("status") == "running" or (e.get("started") and e.get("status") != "skipped" and not e.get("kb_sha1_after")):
            if o.get("no_write") and stage_wrote(e) is not True:
                continue
            unknown = True
    if unknown:
        return None
    if o.get("no_write"):
        return False
    return False if (start and end) else None


def summarize_update(st):
    """Plain facts about an update from its state.json: mode, one outcome sentence, KB hashes, totals, pull request."""
    o = st.get("opts") or {}
    stg = sorted((st.get("stages") or {}).items(), key=lambda kv: kv[1].get("num", 99))
    halt = st.get("halt") or {}
    look = bool(o.get("no_write"))
    start, end = st.get("kb_sha1_start"), _kb_end([e for _, e in stg])
    by = {n: e for n, e in stg}
    num = lambda n: (by.get(n) or {}).get("num", n)
    nm = lambda n: SHORT_OF.get(n) or ("step %s" % num(n))
    wrote_ops = sum(_count((e.get("data") or {}).get("ops")) or 0 for n, e in stg if isinstance(e.get("data"), dict) and e["data"].get("wrote"))
    changed = bool(start and end and start != end)
    pend = [n for n, e in stg if e.get("status") in ("pending", "running") and e.get("num") != 13]
    kind, hs = halt.get("kind"), halt.get("stage")
    if kind == "stopped_by_owner":
        during = (by.get(hs) or {}).get("status") == "stopped"
        what = "stopped by you %s %s" % ("during" if during else "before", nm(hs))
        tone = "warn"
    elif kind == "stopped_on_limit":
        what, tone = "stopped on a usage limit at %s" % nm(hs), "warn"
    elif kind == "failed":
        what, tone = "failed at %s" % nm(hs), "bad"
    elif any(e.get("status") == "running" for _, e in stg):
        what, tone = "running", "run"
    elif pend:
        what, tone = "not finished", "warn"
    else:
        what, tone = "finished", "ok"
    parts = ["Look only", what] if look else [what[0].upper() + what[1:]]
    if changed or wrote_ops:
        parts.append("wrote %s" % _plural(wrote_ops, "change") if wrote_ops else "database changed")
    elif start and (end or look):
        parts.append("database unchanged")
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
    words = {"new_models": ("new model{s} found", "new model{s} found"), "filled": ("empty value{s} filled", "empty value{s} can be filled"),
             "changed": ("value{s} changed", "value{s} to change"), "variants_added": ("variant{s} added", "variant{s} to add")}
    tchips = [{"key": k, "n": v, "text": "{:,} {}".format(v, words[k][k in staged].replace("{s}", "" if v == 1 else "s"))} for k, v in totals.items()]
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
    """A state.json with a dict of stages, each a dict with an int `num`; fields of the wrong type are dropped, so nothing downstream
    has to guess (None when there are no usable stages)."""
    if not isinstance(st, dict) or not isinstance(st.get("stages"), dict):
        return None
    stages = {}
    str_keys = ("status", "started", "finished", "result", "run_dir", "kb_sha1_before", "kb_sha1_after", "title")
    for n, e in st["stages"].items():
        if isinstance(e, dict):
            e = dict(e)
            if isinstance(e.get("num"), bool) or not isinstance(e.get("num"), int):
                e["num"] = 99
            for k in str_keys:
                if k in e and not isinstance(e[k], str):
                    e[k] = None
            if "seconds" in e and (isinstance(e["seconds"], bool) or not isinstance(e["seconds"], (int, float))):
                e["seconds"] = None
            if "data" in e and not isinstance(e["data"], dict):
                e["data"] = None
            if "warnings" in e and not isinstance(e["warnings"], list):
                e["warnings"] = []
            stages[str(n)] = e
    st = dict(st, stages=stages)
    for k in ("opts", "halt"):
        if st.get(k) is not None and not isinstance(st[k], dict):
            st[k] = None
    for k in ("created", "kb_sha1_start", "label"):
        if k in st and not isinstance(st[k], str):
            st[k] = None
    if "resumes" in st and not isinstance(st["resumes"], list):
        st["resumes"] = []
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


ORDINAL = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}


def _write_bad(w):
    """A write record that does not prove a clean save: its after-write checks failed."""
    return (w.get("integrity_check") not in (None, "ok")) or w.get("prod_equals_staging") is False


def verdict(st, gates, active=False):
    """The one place that decides what happened in an update. Everything the page shows about the run's outcome reads this:
      run      running | ended (a step was left running by a dead run) | stopped | limit | failed | unfinished | finished
      at       the step that run refers to (ended, stopped, limit, failed, unfinished)
      db_changed  True | False | None
      saves    none | ok | error | unreadable           (error: a failed attempt or an after-write check that failed)
      audit    none | ok | wrong | unverified | unknown
      nothing_saved  none (nothing was saved) | kept (saved steps are kept) | unknown
      outside  the database changed but not through this run's saves
      tone     run | ok | warn | bad          label  one short word for the picker and History
      summary  one plain sentence about saves that errored, or None
      todo     what the run left for the owner ([{kind, n, ...}])"""
    o = st.get("opts") if isinstance(st.get("opts"), dict) else {}
    halt = st.get("halt") if isinstance(st.get("halt"), dict) else {}
    look = bool(o.get("no_write"))
    stg = sorted(((n, e) for n, e in (st.get("stages") or {}).items() if isinstance(e, dict)), key=lambda kv: kv[1].get("num", 99))
    planned = planned_skips(o)
    status = lambda e: e.get("status")
    W, F, U = gates.get("writes") or [], gates.get("failures") or [], gates.get("unreadable") or []
    dc = gates.get("db_changed") if "db_changed" in gates else db_changed(st, W)
    run, at = "finished", None
    running = [n for n, e in stg if status(e) == "running"]
    pend = [n for n, e in stg if status(e) == "pending" and n not in planned]
    if active:
        run, at = "running", (running[0] if running else None)
    elif running:
        run, at = "ended", running[0]
    elif halt.get("kind") == "stopped_by_owner":
        run, at = "stopped", halt.get("stage")
    elif halt.get("kind") == "stopped_on_limit":
        run, at = "limit", halt.get("stage")
    elif halt.get("kind") == "failed":
        run, at = "failed", halt.get("stage")
    elif halt:
        run, at = "unfinished", halt.get("stage")
    else:
        for want, k in (("failed", "failed"), ("stopped", "stopped"), ("stopped_on_limit", "limit")):
            hit = [n for n, e in stg if status(e) == want]
            if hit:
                run, at = k, hit[0]
                break
        else:
            if pend:
                run, at = "unfinished", pend[0]
    any_wrote = any(stage_wrote(e) is True for _n, e in stg)
    if F or any(_write_bad(w) for w in W):
        saves = "error"
    elif U or any(not w.get("sha1_after") for w in W):
        saves = "unreadable"
    elif W:
        saves = "ok"
    else:
        saves = "none"
    ae = dict(stg).get("audit")
    audit, ac = "none", None
    if isinstance(ae, dict) and status(ae) == "done":
        ac = audit_counts(ae.get("data"))
        if not ac or not ac.get("n") or ac.get("match") is None:
            audit = "unknown"
        elif ac.get("mismatch"):
            audit = "wrong"
        elif ac.get("mismatch") is None or ac["match"] * 5 < ac["n"] * 4:
            audit = "unverified"          # a mismatch count that is not recorded is unknown, not zero; under 80% matched is too little to call checked
        else:
            audit = "ok"
    elif isinstance(ae, dict) and status(ae) in ("running", "failed", "stopped", "stopped_on_limit"):
        audit = "unknown"
    step_moved = any(isinstance(e.get("kb_sha1_before"), str) and isinstance(e.get("kb_sha1_after"), str) and e["kb_sha1_before"] != e["kb_sha1_after"]
                     and status(e) != "running" for _n, e in stg)
    outside = bool(dc is True and not W and not any_wrote and not F and not U and not step_moved)
    if dc is True or W or any_wrote:
        nothing = "kept"
    elif dc is False and not F and not U:
        nothing = "none"
    else:
        nothing = "unknown"
    look_only = look and nothing != "kept"        # a run that wrote and was later resumed look-only is not a look-only run
    if run == "running":
        tone = "run"
    elif run == "failed":
        tone = "bad"
    elif run in ("ended", "stopped", "limit", "unfinished"):
        tone = "warn"
    elif saves == "error":
        tone = "warn" if dc is True else "bad"
    elif saves == "unreadable" or audit in ("wrong", "unverified") or outside:
        tone = "warn"
    else:
        tone = "ok"
    labels = {"running": "Running", "ended": "Ended unexpectedly", "stopped": "Stopped", "limit": "Paused", "failed": "Failed", "unfinished": "Not finished"}
    if run != "finished":
        label = labels[run]
    elif saves == "error":
        label = "Save error"
    elif saves == "unreadable":
        label = "Record unreadable"
    elif audit == "wrong":
        label = "Audit found a problem"
    elif audit == "unverified":
        label = "Audit incomplete"
    elif look_only:
        label = "Look only finished"
    else:
        label = "Finished"
    summary, steps = None, []
    for name in ("specs", "brochures", "reviews", "text", "saved", "audit"):
        nf = [f for f in F if f["stage"] == name]
        bad = [w for w in W if w["stage"] == name and _write_bad(w)]
        if not nf and bad:
            steps.append(name)
            summary = (summary + " " if summary else "") + "%s: a save's after-write check did not pass." % SHORT_OF.get(name, name)
            continue
        if not nf:
            continue
        steps.append(name)
        total = nf[-1].get("attempts") or len(nf)
        mine = [w for w in W if w["stage"] == name and w.get("last")]
        bits = ["%s: %s reported an error." % (SHORT_OF.get(name, name), _plural(len(nf), "attempt"))]
        if any(f.get("last") for f in nf):
            bits.append("The attempt failed." if total == 1 else "The last attempt also failed.")
        elif mine and not mine[-1].get("sha1_after"):
            bits.append("The last attempt did not record its result.")
        elif mine and mine[-1].get("sha1_before") != mine[-1].get("sha1_after"):
            bits.append("The last attempt saved its changes.")
        elif mine:
            bits.append("The %s found nothing left to save." % (ORDINAL.get(total, "last attempt") if total in ORDINAL else "last attempt"))
        summary = (summary + " " if summary else "") + " ".join(bits)
    if summary and ac and ac.get("n") and ac.get("match") is not None:
        summary += " The check matched %s of %s." % ("{:,}".format(ac["match"]), "{:,}".format(ac["n"]))
    todo = []
    pe = dict(stg).get("pr")
    pd = pe.get("data") if isinstance(pe, dict) and isinstance(pe.get("data"), dict) else {}
    if isinstance(pe, dict) and status(pe) == "done" and isinstance(pd.get("url"), str) and pd["url"].startswith("https://"):
        todo.append({"kind": "pr", "n": pr_number(pd["url"]), "url": pd["url"]})
    ie = dict(stg).get("images")
    need = _count((ie.get("data") or {}).get("need_human")) if isinstance(ie, dict) and status(ie) == "done" and isinstance(ie.get("data"), dict) else None
    if need:
        todo.append({"kind": "photos", "n": need, "step": "images"})
    items, first = 0, None
    for n, e in stg:
        c = _count((e.get("data") or {}).get("review_items")) if isinstance(e.get("data"), dict) and status(e) in ("done", "stopped_on_limit") else None
        if c:
            items += c
            first = first or n
    if items:
        todo.append({"kind": "review", "n": items, "step": first})
    return {"run": run, "at": at, "db_changed": dc, "saves": saves, "audit": audit, "audit_counts": ac, "nothing_saved": nothing, "outside": outside,
            "tone": tone, "label": label, "summary": summary, "error_steps": steps, "look": look_only, "todo": todo,
            "pending": pend[:1]}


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
        self._mcache = {}      # llm_calls.jsonl -> model names, by (mtime, size)
        self._acache = {}      # changeset.json -> added models, by (mtime, size)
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

    def attempt_dirs(self, label, name):
        """The folders of every attempt of a stage, in order: `<label>_<stage>`, `_2`, `_3` ... (never `_stopped_*`). Each must be a direct
        child of runs_dir after symlinks are resolved."""
        root = os.path.realpath(self.runs)
        try:
            names = os.listdir(self.runs)
        except OSError:
            return []
        rx = re.compile(r"^%s_%s(?:_(\d+))?$" % (re.escape(label), re.escape(name)))
        found = []
        for n in names:
            m = rx.match(n)
            if not m:
                continue
            full = os.path.realpath(os.path.join(self.runs, n))
            if os.path.dirname(full) == root and os.path.isdir(full):
                found.append((int(m.group(1)) if m.group(1) else 1, n, full))
        return sorted(found)

    def run_gates(self, label, st=None):
        """Safety-gate facts of one update from every attempt of its sub-runs' run.json: numbers cross-checked (from each stage's last readable
        attempt), every write record and every failed write (each named by its stage and attempt folder), and verify batches that did not run.
        Fields of the wrong type are ignored. `db_changed` is the run-level answer (see db_changed())."""
        verify = {"n": 0, "match": 0, "mismatch": 0}
        seen, unverified, writes, failures, gates_ok, unreadable, unreadable_runs = False, 0, [], [], None, [], []
        for name in ("specs", "brochures", "reviews", "text", "saved", "audit"):
            last, new_w, new_f = None, [], []
            for no, folder, full in self.attempt_dirs(label, name):
                path = os.path.join(full, "run.json")
                rj = self._jread(path)
                if not isinstance(rj, dict):
                    if os.path.exists(path):
                        if name not in unreadable:
                            unreadable.append(name)
                        unreadable_runs.append(folder)
                    continue
                last = (no, folder, rj)
                w = rj.get("write")
                if isinstance(w, dict):
                    new_w.append({"stage": name, "attempt": folder, "attempt_no": no, "sha1_before": w.get("sha1_before"), "sha1_after": w.get("sha1_after"),
                                   "backup": os.path.basename(str(w["backup"])) if w.get("backup") else None,
                                   "integrity_check": w.get("integrity_check"), "prod_equals_staging": w.get("prod_equals_staging"),
                                   "rows": w.get("rows") if isinstance(w.get("rows"), int) else None})
                if isinstance(rj.get("stopped"), str) and rj["stopped"].startswith("write stopped"):
                    new_f.append({"stage": name, "attempt": folder, "attempt_no": no, "message": rj["stopped"][:200]})
            if last is not None:
                # `last`: the stage's last readable attempt. `final`: the attempt the checklist judges: the last one when it failed, else the last
                # one that saved something (fingerprint changed), else the last one.
                saved = [w["attempt_no"] for w in new_w if isinstance(w["sha1_before"], str) and isinstance(w["sha1_after"], str) and w["sha1_before"] != w["sha1_after"]]
                last_failed = any(f["attempt_no"] == last[0] for f in new_f)
                chosen = last[0] if (last_failed or not saved) else max(saved)
                for rec in new_w + new_f:
                    rec["last"] = rec["attempt_no"] == last[0]
                    rec["final"] = rec["attempt_no"] == chosen
                    rec["attempts"] = last[0]
            writes += new_w
            failures += new_f
            if last is None:
                continue
            rj = last[2]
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
            stg = rj.get("stage")
            if isinstance(stg, dict) and isinstance(stg.get("gates"), dict) and stg["gates"]:
                ok = all(isinstance(g, dict) and g.get("ok") is True for g in stg["gates"].values())
                gates_ok = ok if gates_ok is None else (gates_ok and ok)
        return {"verify": verify if seen else None, "unverified_batches": unverified, "writes": writes, "failures": failures,
                "write": writes[0] if writes else None, "unreadable": unreadable, "unreadable_runs": unreadable_runs,
                "write_failed": ("%s: %s" % (SHORT_OF.get(failures[0]["stage"], failures[0]["stage"]), failures[0]["message"])) if failures else None,
                "gates_ok": gates_ok, "db_changed": db_changed(st, writes) if st is not None else None}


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
        dec = None
        for r in sorted(glob.glob(os.path.join(self.runs, "%s_specs" % label, "REVIEW_*.md"))):
            full = inside(r)
            if not full or os.path.getsize(full) > READ_CAP:
                continue
            try:
                heads = [l[3:].strip() for l in open(full, errors="replace") if l.startswith("## ")]
            except OSError:
                continue
            if heads:
                dec = {"rows": [h[:140] for h in heads[:5]], "total": len(heads), "file": full}
            break
        if not rows and big:
            return {"rows": [], "total": None, "file": big, "too_large": True, "decisions": dec}
        if not rows and not dec:
            return None
        return {"rows": rows, "total": total if rows else None, "file": file, "decisions": dec}

    # ---- sub-runs of an update (v4 facts); every path stays a direct child of runs_dir
    def sub_dir(self, label, name, entry=None):
        """The folder of a stage's sub-run: the basename of entry.run_dir when that folder exists in runs_dir (the audit can be
        `_audit_2`), else `<label>_<stage>`. A folder that resolves outside runs_dir (a symlink) is ignored."""
        root = os.path.realpath(self.runs)
        names = []
        rd = entry.get("run_dir") if isinstance(entry, dict) else None
        if isinstance(rd, str) and good_label(os.path.basename(rd.rstrip("/"))):
            names.append(os.path.basename(rd.rstrip("/")))
        names.append("%s_%s" % (label, name))
        for n in names:
            full = os.path.realpath(os.path.join(self.runs, n))
            if os.path.dirname(full) == root and os.path.isdir(full):
                return full
        return None

    def _call_models(self, path):
        """The model names in a sub-run's llm_calls.jsonl, cached by (mtime, size); None when unreadable or over the cap."""
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = (st.st_mtime, st.st_size)
        hit = self._mcache.get(path)
        if hit and hit[0] == key:
            return hit[1]
        names = None
        if st.st_size <= CALLS_CAP:
            found = set()
            try:
                with open(path, errors="replace") as f:
                    for line in f:
                        try:
                            m = json.loads(line).get("model")
                        except (ValueError, AttributeError):
                            continue
                        if isinstance(m, str):
                            found.add(m)
                names = sorted(found)
            except OSError:
                names = None
        if len(self._mcache) > 100:
            self._mcache.clear()
        self._mcache[path] = (key, names)
        return names

    def sub_info(self, label, name, entry=None):
        """{"dir", "rj", "models"} of a stage's sub-run ({} when there is none): run.json, and the model names from its llm block
        (by_model) or else from llm_calls.jsonl."""
        d = self.sub_dir(label, name, entry)
        if not d:
            return {}
        rj = self._jread(os.path.join(d, "run.json"))
        rj = rj if isinstance(rj, dict) else None
        llm = rj.get("llm") if rj and isinstance(rj.get("llm"), dict) else {}
        by = llm.get("by_model") if isinstance(llm.get("by_model"), dict) else {}
        models = [k for k, v in by.items() if v]
        if not models:
            models = self._call_models(os.path.join(d, "llm_calls.jsonl")) or []
        return {"dir": d, "rj": rj, "models": models}

    def _added_models(self, path):
        """[(make, model)] of the add_model ops of a change-set, cached by (mtime, size); None when it is over CARS_CAP or unreadable."""
        root = os.path.realpath(self.runs)
        full = os.path.realpath(path)
        try:
            if os.path.commonpath([root, full]) != root or not os.path.isfile(full):
                return None
            st = os.stat(full)
        except (OSError, ValueError):
            return None
        key = (st.st_mtime, st.st_size)
        hit = self._acache.get(full)
        if hit and hit[0] == key:
            return hit[1]
        val = None
        if st.st_size <= CARS_CAP:
            cs = _read_json(full)
            if isinstance(cs, dict) and isinstance(cs.get("ops"), list):
                val = sorted({(o["make"], o["model"]) for o in cs["ops"] if isinstance(o, dict) and o.get("op") == "add_model"
                              and isinstance(o.get("make"), str) and isinstance(o.get("model"), str)})
        if len(self._acache) > 20:
            self._acache.clear()
        self._acache[full] = (key, val)         # only the pairs are kept, not the parsed file
        return val

    def cars_added(self, stages, subs, makes=True):
        """{"total", "variants", "makes": [{"make", "n"}]} for the specs and brochures stages that wrote and added models; None when
        nothing was added. The makers come from the add_model ops; over the cap or unreadable they are [] but the total comes from stats."""
        total, variants, vknown, pairs, ok, seen = 0, 0, True, [], True, False
        for name in ("specs", "brochures"):
            e = stages.get(name)
            info = subs.get(name) or {}
            if not stage_wrote(e) or not info:
                continue
            stats = info["rj"].get("stats") if info.get("rj") and isinstance(info["rj"].get("stats"), dict) else {}
            ops = self._added_models(os.path.join(info["dir"], "changeset.json")) if (makes or _count(stats.get("models_added")) is None) else []
            added = _count(stats.get("models_added"))
            if added is None and ops is not None:
                added = len(ops)
            if not added:
                continue
            seen, total = True, total + added
            va = _count(stats.get("variants_added"))
            if va is None:
                vknown = False
            else:
                variants += va
            if ops is None:
                ok = False
            else:
                pairs += ops
        if not seen:
            return None
        makes = {}
        for make, _m in (sorted(set(pairs)) if ok else []):
            makes[make] = makes.get(make, 0) + 1
        return {"total": total, "variants": variants if vknown else None,
                "makes": [{"make": k, "n": v} for k, v in sorted(makes.items(), key=lambda kv: (-kv[1], kv[0]))]}

    @staticmethod
    def blanks_total(stages):
        """{"filled", "changed", "ready", "ready_changed", "wrote"}: `filled` and `changed` sum only the specs and brochures stages that wrote
        (None when none wrote, or one of them is unknown); `ready` and `ready_changed` sum the finished stages that did not write (found, not saved)."""
        sf, sc, rf, rc, wrote, seen_s, seen_r = 0, 0, 0, 0, False, False, False
        for name in ("specs", "brochures"):
            e = stages.get(name)
            if not isinstance(e, dict) or e.get("status") not in ("done", "stopped_on_limit"):
                continue
            f, c, _k = _blanks(e)
            if stage_wrote(e) is True:
                wrote = seen_s = True
                sf = None if sf is None or f is None else sf + f
                sc = None if sc is None or c is None else sc + c
            else:
                seen_r = True
                rf = None if rf is None or f is None else rf + f
                rc = None if rc is None or c is None else rc + c
        return {"filled": sf if seen_s else None, "changed": sc if seen_s else None, "ready": rf if seen_r else None,
                "ready_changed": rc if seen_r else None, "wrote": wrote}

    def saved_by_step(self, stages, subs):
        """One row per finished data step, from its stage record: {stage, wrote, cars, variants, blanks, changed, entries}; None fields are left out."""
        out = []
        for name in ("specs", "brochures", "reviews", "text", "saved"):
            e = stages.get(name)
            if not isinstance(e, dict) or e.get("status") not in ("done", "stopped_on_limit"):
                continue
            d = e.get("data") if isinstance(e.get("data"), dict) else {}
            row = {"stage": name, "wrote": stage_wrote(e) is True}
            if name in ("specs", "brochures"):
                f, c, _k = _blanks(e)
                stats = ((subs.get(name) or {}).get("rj") or {}).get("stats")
                stats = stats if isinstance(stats, dict) else {}
                row.update(blanks=f, changed=c, cars=_count(stats.get("models_added")) or None, variants=_count(stats.get("variants_added")) if _count(stats.get("models_added")) else None)
            else:
                row["entries"] = _count(d.get("ops"))
            if any(v is not None for k, v in row.items() if k not in ("stage", "wrote")):
                out.append({k: v for k, v in row.items() if v is not None})
        return out

    @staticmethod
    def span_of(st, stages):
        """{"work_seconds", "wall_seconds", "resumes"}: the sum of the stage seconds, created to the last finish, and how many times it was resumed."""
        secs = [e["seconds"] for e in stages.values() if isinstance(e.get("seconds"), (int, float)) and not isinstance(e.get("seconds"), bool)]
        fin = [e["finished"] for e in stages.values() if isinstance(e.get("finished"), str)]
        wall = None
        try:
            if fin and isinstance(st.get("created"), str):
                fmt = "%Y-%m-%dT%H:%M:%SZ"
                wall = max(0, int((datetime.strptime(max(fin), fmt) - datetime.strptime(st["created"], fmt)).total_seconds()))
        except ValueError:
            wall = None
        return {"work_seconds": round(sum(secs), 1) if secs else None, "wall_seconds": wall,
                "resumes": len(st["resumes"]) if isinstance(st.get("resumes"), list) else 0}

    @staticmethod
    def variants_of(stages, subs):
        """{"before", "after"} variant counts from the first and last sub-run coverage of this update (after only from a stage that wrote)."""
        before, after = None, None
        for name in SUB_STAGES:
            info = subs.get(name) or {}
            rj = info.get("rj") or {}
            cb = rj.get("coverage_before") if isinstance(rj.get("coverage_before"), dict) else {}
            if before is None and _n(cb.get("variants")) is not None:
                before = cb["variants"]
            e = stages.get(name)
            wrote = isinstance(e, dict) and bool(stage_wrote(e))
            ca = rj.get("coverage_after") if isinstance(rj.get("coverage_after"), dict) else {}
            if wrote and _n(ca.get("variants")) is not None:
                after = ca["variants"]
        return {"before": before, "after": after} if before is not None or after is not None else None

    # ---- /api/progress
    def progress(self, label=None):
        lk, active = self.active()
        label = label or active or self.child_update_label() or self.latest_label()
        if not label:
            return {"label": None, "phases": PHASES, "stage_info": STAGE_INFO}
        st = self.state(label)
        if st is None:
            raise Bad(404, "no such update")
        raw = st.get("stages") or {}
        planned = planned_skips(st.get("opts"))
        subs = {n: self.sub_info(label, n, raw.get(n)) for n in SUB_STAGES}
        stages = []
        for name, e in sorted(raw.items(), key=lambda kv: kv[1].get("num", 99)):
            info = STAGE_INFO.get(name) or {}
            chips = []
            if e.get("status") in ("done", "stopped_on_limit"):
                checked = None
                sd = (subs.get(name) or {}).get("dir")
                if name in ("reviews", "text") and sd:
                    checked = (parse_inner(os.path.join(sd, "run.log"), name) or {}).get("total")
                chips = stage_chips(name, e.get("data"), checked)
            warns = [w for w in (e.get("warnings") if isinstance(e.get("warnings"), list) else []) if isinstance(w, str)][:6]
            facts = stage_facts(name, e, subs.get(name), skipped=e.get("status") == "pending" and name in planned, look=bool((st.get("opts") or {}).get("no_write")))
            stages.append({"num": e.get("num"), "name": name, "title": e.get("title"), "status": e.get("status"),
                           "started": e.get("started"), "finished": e.get("finished"), "seconds": e.get("seconds"),
                           "result": _plain_result(e.get("result")), "kb_sha1_before": e.get("kb_sha1_before"),
                           "kb_sha1_after": e.get("kb_sha1_after"), "run_dir": e.get("run_dir"),
                           "phase": info.get("phase"), "short": info.get("short"), "desc": info.get("desc"),
                           "markers": info.get("markers", []), "chips": chips, "warnings": warns,
                           "tile": facts["tile"], "facts": facts["facts"], "tools": facts["tools"], "counts": facts["counts"],
                           "wrote": stage_wrote(e)})
        running = next((s for s in stages if s["status"] == "running"), None)
        inner, sublog = None, None
        if running:
            sub = os.path.join((subs.get(running["name"]) or {}).get("dir") or os.path.join(self.runs, "%s_%s" % (label, running["name"])), "run.log")
            if os.path.exists(sub):
                sublog = sub
            inner = {"stage": running["name"], "elapsed": _secs_since(running["started"]), "last_line": (tail(sub, 1) or [None])[0] if sublog else None,
                     "stop_scope": "model" if running["name"] in MODEL_STOP_STAGES else "stage"}
            if sublog:
                inner.update(parse_inner(sub, running["name"], (st.get("opts") or {}).get("max_models")))
            if inner.get("phase") in (None, "models") or (running["name"] == "audit" and inner.get("phase") == "verify"):
                inner["eta_seconds"] = eta_seconds(inner.get("vdone") if inner.get("phase") == "verify" else inner.get("done"),
                                                   inner.get("vtotal") if inner.get("phase") == "verify" else inner.get("total"), inner.get("elapsed"))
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
        gates = self.run_gates(label, st)
        out = {"label": st.get("label"), "created": st.get("created"), "opts": st.get("opts"), "halt": st.get("halt"),
                "kb_sha1_start": st.get("kb_sha1_start"), "stages": stages, "inner": inner, "log": log,
                "phases": PHASES, "stage_info": STAGE_INFO, "elapsed_run": _secs_since(st.get("created")),
                "summary_info": summ_info,
                "active": label == active, "stop_requested": os.path.exists(os.path.join(d, update.STOP_FILE)),
                "summary_path": summ if os.path.exists(summ) else None, "review_path": review,
                "gates": gates, "changes": self.changes(label), "verdict": verdict(st, gates, label == active),
                "cars": self.cars_added(raw, subs), "totals": self.blanks_total(raw), "saved_by_step": self.saved_by_step(raw, subs),
                "span": self.span_of(st, raw), "variants": self.variants_of(raw, subs), "replayable": replayable(st)}
        out["db_changed"] = gates["db_changed"]
        return out

    # ---- /api/history
    def history(self):
        """One row per update; the `<label>_<stage>` sub-runs of an update are folded into its row (listed in "sub_runs").
        A sub-run whose update folder is gone is still listed, marked "sub_run": true."""
        rows, runs_rows, updates = [], [], set()
        _lk, active = self.active()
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
                    raw = st.get("stages") or {}
                    subs = {n: self.sub_info(d, n, raw.get(n)) for n in SUB_STAGES}
                    gates = self.run_gates(d, st)
                    vd = verdict(st, gates, d == active)
                    specs_data = (raw.get("specs") or {}).get("data") if isinstance((raw.get("specs") or {}).get("data"), dict) else {}
                    pr_url = ((raw.get("pr") or {}).get("data") or {}).get("url") if isinstance((raw.get("pr") or {}).get("data"), dict) else None
                    rows.append({"kind": "update", "label": d, "created": st.get("created"),
                                 "mode": ("look-only" if o.get("no_write") else "write") + (", quick" if o.get("quick") else ""),
                                 "mode_word": "Look only" if o.get("no_write") else "Writes",
                                 "status": (st.get("halt") or {}).get("kind") or ("incomplete" if pend else "finished"),
                                 "outcome": info["outcome"], "tone": vd["tone"], "kb_unchanged": info["kb_unchanged"],
                                 "verdict": vd, "cars": self.cars_added(raw, subs, makes=False), "totals_n": self.blanks_total(raw), "saved_by_step": self.saved_by_step(raw, subs),
                                 "found": _count(specs_data.get("new_models")), "pr": pr_number(pr_url) if isinstance(pr_url, str) else None,
                                 "span": self.span_of(st, raw),
                                 "kb_start": st.get("kb_sha1_start"), "kb_end": ends[-1] if ends else None, "sub_runs": [],
                                 "summary": summ if os.path.exists(summ) else None, "duration": dur, "totals": info["totals"],
                                 "wrote": any(isinstance(e.get("data"), dict) and bool(e["data"].get("wrote")) for e in stg), "write_failed": vd["saves"] == "error", "db_changed": vd["db_changed"],
                                 "grid": grid, "replayable": replayable(st), "work": self.span_of(st, st.get("stages") or {})["work_seconds"]})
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

    def _check_checker(self):
        """409 with the reason when no AI checker can be used (the child would refuse to start)."""
        err, _ = llm.checker_problem(self.cfg)
        if err:
            raise Bad(409, err)

    def _launch(self, tag, args, writes, body, label=None, checks=True):
        cmdline = "./bin/kbpipe " + " ".join(args)
        if checks:
            self._check_checker()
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

    @staticmethod
    def _resume_checks(st, redo=()):
        """Will a run of this update (a new one has options and no stages) still make AI checks? The same question update.run
        asks; unreadable options mean yes."""
        o = st.get("opts") if isinstance(st.get("opts"), dict) else {}
        if o.get("no_verify"):
            return False
        try:
            return update.will_check(st, update.default_stages(), o, redo=redo)
        except (ValueError, AttributeError, TypeError):
            return True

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
        new_opts = {"no_verify": "--no-verify" in args, "quick": "--quick" in args, "skip_stages": sk or []}
        return self._launch(preset, args, preset != "look", body, label=lb, checks=self._resume_checks({"opts": new_opts}))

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
        return self._launch("resume", args, not (st.get("opts") or {}).get("no_write"), body, label=label,  # --no-pr still writes the KB
                            checks=self._resume_checks(st))

    def redo_export(self, body):
        if set(body) - {"label", "confirm"}:
            raise Bad(400, "unknown key")
        label = body.get("label")
        st = self.state(label)
        if st is None:
            raise Bad(404, "no such update")
        o = st.get("opts") or {}
        args = ["update", "--resume", "--redo", "export", "--label", label]
        return self._launch("redo_export", args, not o.get("no_write"), body, label=label,   # --resume also runs every stage not done: it can write the KB even with --no-pr
                            checks=self._resume_checks(st, redo=("export",)))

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
# kbpipe/panel_page/ holds page.html (with the markers below), page.css, pure.js, page.js and the icons. They are put together once at
# import; a missing file or a marker left over stops the import loudly, so the panel never serves a half page.
PAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel_page")


def _page_file(*parts):
    with open(os.path.join(PAGE_DIR, *parts), encoding="utf-8") as f:
        return f.read()


def _sprite():
    """Every icon file as a <symbol id="i-<name>">; the file's own <title> is dropped (the page names things itself)."""
    out, seen = [], set()
    for kind in ("ui", "brand"):
        for fn in sorted(os.listdir(os.path.join(PAGE_DIR, "icons", kind))):
            if not fn.endswith(".svg"):
                continue
            stem = fn[:-4]
            m = re.search(r"<svg[^>]*>(.*)</svg>", _page_file("icons", kind, fn), re.S)
            if not m or stem in seen:
                raise ValueError("panel_page icon %s/%s is not a plain svg or its name is used twice" % (kind, fn))
            seen.add(stem)
            out.append('<symbol id="i-%s" viewBox="0 0 24 24">%s</symbol>' % (stem, re.sub(r"\s+", " ", re.sub(r"<title>.*?</title>", "", m.group(1), flags=re.S)).strip()))
    return "".join(out)


def build_page():
    parts = {"__SPRITE__": _sprite(), "__CSS__": _page_file("page.css"), "__PURE__": _page_file("pure.js"), "__JS__": _page_file("page.js")}
    for k, v in parts.items():
        if "</script" in v.lower() or "</style" in v.lower():
            raise ValueError("%s would end its own tag" % k)
    html = re.sub("|".join(parts), lambda m: parts[m.group(0)], _page_file("page.html"))
    left = [k for k in parts if k in html]
    if left:
        raise ValueError("page marker left over: %s" % left)
    return html


PAGE = build_page()
