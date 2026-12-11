"""`kbpipe panel`: a local control panel (127.0.0.1 only) to start `kbpipe update`, watch its stages and ask it to stop.

It adds no way to write the KB. It starts `python -m kbpipe update ...` as a child process from a fixed allow-list of arguments,
reads the update folder's state.json and logs, and writes STOP_REQUESTED (honoured by the runner between stages).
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
            return {"label": None}
        st = self.state(label)
        if st is None:
            raise Bad(404, "no such update")
        stages = []
        for name, e in sorted((st.get("stages") or {}).items(), key=lambda kv: kv[1].get("num", 99)):
            stages.append({"num": e.get("num"), "name": name, "title": e.get("title"), "status": e.get("status"),
                           "started": e.get("started"), "finished": e.get("finished"), "seconds": e.get("seconds"),
                           "result": e.get("result"), "kb_sha1_before": e.get("kb_sha1_before"),
                           "kb_sha1_after": e.get("kb_sha1_after"), "run_dir": e.get("run_dir")})
        running = next((s for s in stages if s["status"] == "running"), None)
        inner, sublog = None, None
        if running:
            sub = os.path.join(self.runs, "%s_%s" % (label, running["name"]), "run.log")
            if os.path.exists(sub):
                sublog = sub
            inner = {"stage": running["name"], "elapsed": _secs_since(running["started"]), "last_line": (tail(sub, 1) or [None])[0] if sublog else None}
            if running["name"] == "specs":
                sp = parse_specs_log(sub, (st.get("opts") or {}).get("max_models"))
                if sp:
                    inner.update(sp)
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
        return {"label": st.get("label"), "created": st.get("created"), "opts": st.get("opts"), "halt": st.get("halt"),
                "kb_sha1_start": st.get("kb_sha1_start"), "stages": stages, "inner": inner, "log": log,
                "active": label == active, "stop_requested": os.path.exists(os.path.join(d, update.STOP_FILE)),
                "summary_path": summ if os.path.exists(summ) else None, "review_path": review}

    # ---- /api/history
    def history(self):
        rows = []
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
                    rows.append({"kind": "update", "label": d, "created": st.get("created"),
                                 "mode": ("look-only" if o.get("no_write") else "write") + (", quick" if o.get("quick") else ""),
                                 "status": (st.get("halt") or {}).get("kind") or ("incomplete" if pend else "finished"),
                                 "kb_start": st.get("kb_sha1_start"), "kb_end": ends[-1] if ends else None,
                                 "summary": summ if os.path.exists(summ) else None})
                    continue
                rj = _read_json(os.path.join(p, "run.json"))
                if rj:
                    summ = os.path.join(p, "RUN_SUMMARY.md")
                    w = rj.get("write") or {}
                    rows.append({"kind": "run", "label": d, "created": rj.get("started"), "mode": "run",
                                 "status": ("staged only (no write)" if "--no-write" in (rj.get("stopped") or "") else "stopped") if rj.get("stopped") and not w else "ok", "kb_start": rj.get("sha1_before"),
                                 "kb_end": w.get("sha1_after") or rj.get("sha1_before"), "summary": summ if os.path.exists(summ) else None})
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
.wrap{max-width:960px;margin:0 auto;padding:0 24px}
header{border-bottom:1px solid var(--line);background:var(--bg)}
.top{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;padding-top:16px}
h1{font-size:1.375rem;font-weight:750;letter-spacing:-.02em}
#kbline{color:var(--ink-2);font-size:.9375rem}
#kbline .mono{color:var(--ink)}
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
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:8px}
.why{color:var(--warn);font-size:.9375rem;margin-top:8px}
dialog{border:1px solid var(--line-strong);border-radius:14px;background:var(--surface);color:var(--ink);max-width:640px;width:calc(100% - 32px);padding:22px}
dialog::backdrop{background:color-mix(in srgb,var(--ink) 55%,transparent)}
dialog pre{margin:10px 0;padding:10px 12px;background:var(--surface-2);border-radius:8px;white-space:pre-wrap;word-break:break-all}
dialog ul{list-style:disc;padding-left:20px;margin:8px 0 16px;color:var(--ink-2)}
dialog .row{justify-content:flex-end;margin-top:12px}
#stages li{display:grid;grid-template-columns:28px 1fr auto;gap:2px 12px;padding:10px 0;border-bottom:1px solid var(--line)}
#stages svg{width:22px;height:22px;grid-row:1/3;margin-top:2px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#stages .t{font-weight:600}#stages .meta{color:var(--ink-3);font-size:.875rem;text-align:right;white-space:nowrap}
#stages .res{grid-column:2/4;color:var(--ink-2);font-size:.9375rem;overflow-wrap:anywhere}
.s-pending,.s-skipped{color:var(--neutral)}.s-pending .t,.s-skipped .t{color:var(--ink-2)}
.s-running{color:var(--accent-text)}.s-done{color:var(--good)}.s-failed{color:var(--danger)}.s-stopped{color:var(--warn)}
#stages .st{font-size:.875rem;font-weight:600}
.cur{margin:16px 0;padding:14px 16px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.bar{height:10px;background:var(--surface-2);border-radius:99px;overflow:hidden;margin-top:8px}
.bar i{display:block;height:100%;background:var(--accent);border-radius:99px;transition:width .6s cubic-bezier(.2,.7,.2,1)}
@media (prefers-reduced-motion:reduce){.bar i{transition:none}}
#log{font-family:var(--mono);font-size:.8125rem;line-height:1.45;background:var(--surface-2);border:1px solid var(--line);border-radius:10px;padding:10px 12px;height:280px;overflow:auto;white-space:pre-wrap;word-break:break-word;margin-top:8px}
#log .bad{color:var(--danger);font-weight:600}
.callout{margin:16px 0;padding:14px 16px;border-radius:12px;background:var(--warn-soft);color:var(--ink)}
.callout.good{background:var(--good-soft)}.callout.bad{background:var(--danger-soft)}
.callout pre{margin:8px 0;white-space:pre-wrap;word-break:break-all;font-family:var(--mono);font-size:.875rem}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);font-size:.9375rem}
th{color:var(--ink-3);font-weight:600;font-size:.8125rem}
.empty{color:var(--ink-2);padding:16px 0}
@media (max-width:820px){.wrap{padding:0 14px}#stages li{grid-template-columns:28px 1fr}#stages .meta{grid-column:2;text-align:left}#stages .res{grid-column:2}}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<symbol id="i-pending" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/></symbol>
<symbol id="i-running" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" opacity=".35"/><path d="M12 4a8 8 0 0 1 8 8"/></symbol>
<symbol id="i-done" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/></symbol>
<symbol id="i-failed" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M9 9l6 6M15 9l-6 6"/></symbol>
<symbol id="i-stopped" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M10 9v6M14 9v6"/></symbol>
<symbol id="i-skipped" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M8.5 12h7"/></symbol>
</defs></svg>
<header><div class="wrap">
  <div class="top"><h1>kbpipe</h1><p id="kbline" aria-live="polite">Checking the knowledge base...</p></div>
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
    <label class="preset"><input type="radio" name="preset" value="look" aria-label="Look only" checked><div><b>Look only</b><span>Reads the sites and runs every stage on copies. Nothing is written to the KB, pushed or opened.</span></div></label>
    <label class="preset"><input type="radio" name="preset" value="weekly" aria-label="Weekly refresh"><div><b>Weekly refresh</b><span>Writes new and changed specs and reviews to the KB, pushes a branch and opens a pull request. Skips brochures and review text, so no Claude allowance is used.</span></div></label>
    <label class="preset"><input type="radio" name="preset" value="full" aria-label="Full update"><div><b>Full update</b><span>Everything in the weekly refresh, plus brochures and review text, which use Sonnet and Opus.</span></div></label>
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
  <h2 id="ptitle">Progress</h2>
  <p id="pempty" class="empty" hidden>No update yet. Start one from the Start tab.</p>
  <div id="pbody" hidden>
    <ol id="stages"></ol>
    <div class="cur"><div id="curline" aria-live="polite">Idle.</div><div class="bar" id="barw" hidden><i id="bar" style="width:0"></i></div>
      <div class="row"><button class="btn" id="stop" hidden>Stop after this stage</button><span class="hint" id="stopnote"></span></div></div>
    <div id="halt"></div>
    <h2 style="margin-top:20px">Log</h2><div id="log" tabindex="0" role="log" aria-label="Log, last 200 lines"></div>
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

<script>
(function(){
var TOKEN="__TOKEN__";
var STAGES=["preflight","specs","brochures","reviews","text","saved","audit","export","checks","pages","pr","images","summary"];
var $=function(id){return document.getElementById(id)};
var st={status:null,prog:null,tab:"start",down:false,pending:null,lastActive:false,userTab:false};
function el(tag,attrs,kids){var e=document.createElement(tag);for(var k in (attrs||{})){if(k==="class")e.className=attrs[k];else if(k==="text")e.textContent=attrs[k];else e.setAttribute(k,attrs[k])}
  (kids||[]).forEach(function(c){e.appendChild(typeof c==="string"?document.createTextNode(c):c)});return e}
function api(method,path,body){
  return fetch(path,{method:method,headers:{"X-Panel-Token":TOKEN,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined}).then(function(r){
    st.down=false;$("gone").hidden=true;
    return r.json().then(function(j){return {status:r.status,body:j}})
  },function(){st.down=true;$("gone").hidden=false;throw new Error("down")});
}
function fmtTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",second:"2-digit"})}
function fmtDur(s){if(s==null)return "";s=Math.round(s);var m=Math.floor(s/60);return m?m+" min "+(s%60)+" s":s+" s"}
function fmtDate(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})}
function short(h){return h?String(h).slice(0,8):"unknown"}
function fileLink(p,text){return el("a",{href:"/file?path="+encodeURIComponent(p)+"&token="+encodeURIComponent(TOKEN),target:"_blank",rel:"noopener",text:text})}
function showErr(m){var e=$("err");e.textContent=m||"";e.hidden=!m}

/* tabs */
function setTab(t,user){st.tab=t;if(user)st.userTab=true;["start","progress","history"].forEach(function(n){$("p-"+n).hidden=n!==t;$("tab-"+n).setAttribute("aria-selected",n===t?"true":"false")});if(t==="history")loadHist();if(t==="progress")pollProgress()}
Array.prototype.forEach.call(document.querySelectorAll("nav button"),function(b){b.addEventListener("click",function(){setTab(b.dataset.tab,true)})});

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
  st.starting={label:r.body.label||null,prev:st.prog&&st.prog.label,at:Date.now()};st.userTab=false;setTab("progress");renderProgress();pollAll()},function(){})}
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

/* status */
function renderStatus(){var s=st.status;if(!s)return;var parts=[];var run=s.active_label||(s.lock&&s.lock.label)||s.latest_label;
  if(s.lock||s.child_alive)parts.push("Run going: "+(s.active_label||(s.lock&&s.lock.label)||(s.child_alive&&s.latest_label)||"started from this panel"));
  else parts.push(s.kb_busy?"Knowledge base busy":"Knowledge base free");
  if(s.changelog&&s.changelog.date)parts.push("last written "+fmtDate(s.changelog.date));
  var line=el("span",{},[parts.join(" · ")+" · ",el("span",{class:"mono",text:short(s.kb_sha1)})]);
  var k=$("kbline");k.textContent="";k.appendChild(line);k.title=s.kb_busy||"";
  var l=s.llm;$("llm").textContent=l===null?"LLM calls today: not tracked.":"LLM calls today: "+l.filter(function(x){return x.used>0}).map(function(x){return x.backend+" "+x.used+"/"+x.limit}).join(", ")||"none used";
  if(l&&!l.some(function(x){return x.used>0}))$("llm").textContent="LLM calls today: none used yet.";
  var active=!!(s.lock||s.child_alive);
  if(active&&!st.lastActive&&!st.userTab)setTab("progress");
  st.lastActive=active;refreshGo()}

/* progress */
var ICON={pending:"pending",running:"running",done:"done",failed:"failed",stopped_on_limit:"stopped",stopped:"stopped",skipped:"skipped"};
var WORDS={pending:"pending",running:"running",done:"done",failed:"failed",stopped_on_limit:"stopped on a limit",stopped:"stopped by you",skipped:"skipped"};
function stageState(s,halt){if(halt&&halt.stage===s.name&&halt.kind==="stopped_by_owner"&&s.status==="pending")return "stopped";return s.status}
function svg(name){var s=document.createElementNS("http://www.w3.org/2000/svg","svg");s.setAttribute("aria-hidden","true");var u=document.createElementNS("http://www.w3.org/2000/svg","use");u.setAttribute("href","#i-"+name);s.appendChild(u);return s}
function stillStarting(p){var g=st.starting;if(!g)return false;
  if(Date.now()-g.at>20000){st.starting=null;return false}
  var fresh=p&&p.label&&(g.label?(p.label===g.label&&p.active):p.label!==g.prev);
  if(fresh){st.starting=null;return false}
  return true}
function renderProgress(){
  var p=st.prog;
  if(stillStarting(p)){$("pempty").textContent="Starting\u2026";$("pempty").hidden=false;$("pbody").hidden=true;$("ptitle").textContent="Progress";return}
  $("pempty").textContent="No update yet. Start one from the Start tab.";
  if(!p||!p.label){$("pempty").hidden=false;$("pbody").hidden=true;$("ptitle").textContent="Progress";return}
  $("pempty").hidden=true;$("pbody").hidden=false;$("ptitle").textContent="Update "+p.label;
  var ul=$("stages");ul.textContent="";
  p.stages.forEach(function(s){var k=stageState(s,p.halt);var cls="s-"+(ICON[k]==="stopped"?"stopped":k);
    var meta=[s.started?fmtTime(s.started):"",s.seconds!=null?fmtDur(s.seconds):""].filter(Boolean).join(" · ");
    ul.appendChild(el("li",{class:cls},[svg(ICON[k]||"pending"),el("div",{},[el("span",{class:"t",text:s.num+". "+s.title}),el("span",{class:"st",text:" – "+(WORDS[k]||k)})]),el("div",{class:"meta",text:meta}),el("div",{class:"res",text:s.result||""})]))});
  var cur=$("curline"),bar=$("barw"),i=p.inner;bar.hidden=true;
  if(i&&p.active){
    if(i.total){cur.textContent="Model "+i.done+" of "+i.total+(i.current?" · "+i.current:"");bar.hidden=false;$("bar").style.width=Math.min(100,Math.round(100*i.done/i.total))+"%"}
    else cur.textContent="Stage "+i.stage+" running for "+fmtDur(i.elapsed)+(i.last_line?" · "+i.last_line.slice(0,140):"")}
  else cur.textContent=p.active?"Starting\u2026":(p.halt?"":"Not running.");
  $("stop").hidden=!p.active;$("stop").disabled=!!p.stop_requested;
  cur.parentNode.hidden=!p.active&&!!p.halt;   /* the halt callout below says it all; no empty box */
  $("stopnote").textContent=p.stop_requested?"Stop requested. The run stops before the next stage starts.":"";
  renderHalt(p);renderLog(p.log||[])}
function copyBtn(text){var b=el("button",{class:"btn",type:"button",text:"Copy"});b.addEventListener("click",function(){if(navigator.clipboard)navigator.clipboard.writeText(text).then(function(){b.textContent="Copied"},function(){b.textContent="Copy failed"});else b.textContent="Select and copy"});return b}
function renderHalt(p){var h=$("halt");h.textContent="";if(p.active)return;
  var done=p.stages.every(function(s){return s.status==="done"||s.status==="skipped"});
  var stg=p.halt?p.stages.filter(function(x){return x.name===p.halt.stage})[0]:null;
  var at=stg?stg.num+" ("+stg.title+")":(p.halt?p.halt.stage:"");
  var kinds={stopped_by_owner:"You stopped the update before stage "+at+".",stopped_on_limit:"The update stopped on a usage limit at stage "+at+". "+(p.halt&&p.halt.why||""),failed:"The update failed at stage "+at+". "+(p.halt&&p.halt.why||"")};
  var box=el("div",{class:"callout"+(p.halt?(p.halt.kind==="failed"?" bad":""):" good")});
  if(p.halt){box.appendChild(el("p",{text:kinds[p.halt.kind]||("The update stopped at stage "+at+". "+(p.halt.why||""))}));
    var cmd=el("pre",{text:p.halt.resume});box.appendChild(cmd);var r=el("div",{class:"row"},[copyBtn(p.halt.resume)]);
    var b=el("button",{class:"btn primary",type:"button",text:"Resume"});b.addEventListener("click",function(){post("/api/resume",{label:p.label})});r.appendChild(b);box.appendChild(r)}
  else if(done)box.appendChild(el("p",{text:"The update finished."}));
  else return;
  var l=el("p",{class:"hint"},[]);if(p.summary_path){l.appendChild(fileLink(p.summary_path,"Summary"));l.appendChild(document.createTextNode("  "))}
  if(p.review_path)l.appendChild(fileLink(p.review_path,"Review file"));
  var last=p.stages.filter(function(s){return s.kb_sha1_after}).pop();
  box.appendChild(l);box.appendChild(el("p",{class:"hint"},["KB before: ",el("code",{text:short(p.kb_sha1_start)})," · after: ",el("code",{text:short(last&&last.kb_sha1_after)})]));
  h.appendChild(box)}
var BADLINE=/STOP|FAILED|error|Traceback/;
function renderLog(lines){var L=$("log");var atBottom=L.scrollTop+L.clientHeight>=L.scrollHeight-8;L.textContent="";
  lines.forEach(function(t){var d=el("div",{text:t||" "});if(BADLINE.test(t))d.className="bad";L.appendChild(d)});if(atBottom)L.scrollTop=L.scrollHeight}

/* history */
function loadHist(){api("GET","/api/history").then(function(r){var h=$("hist");h.textContent="";var rows=r.body.rows||[];
  if(!rows.length){h.appendChild(el("p",{class:"empty",text:"No updates yet. Start one from the Start tab."}));return}
  var t=el("table",{},[el("thead",{},[el("tr",{},["Label","Date","Mode","Result","KB hash"].map(function(x){return el("th",{text:x})}))])]);var tb=el("tbody");
  rows.forEach(function(x){tb.appendChild(el("tr",{},[el("td",{},[x.summary?fileLink(x.summary,x.label):document.createTextNode(x.label)]),el("td",{text:fmtDate(x.created)}),el("td",{text:x.mode}),el("td",{text:(x.status||"").replace(/_/g," ")}),
    el("td",{class:"mono",text:short(x.kb_start)+" → "+short(x.kb_end)})]))});t.appendChild(tb);h.appendChild(t)},function(){})}

/* polling */
function pollStatus(){return api("GET","/api/status").then(function(r){st.status=r.body;renderStatus()},function(){})}
function pollProgress(){return api("GET","/api/progress").then(function(r){if(r.status===200){st.prog=r.body;renderProgress();refreshGo()}},function(){})}
function pollAll(){return pollStatus().then(pollProgress)}
function loop(){pollAll().then(function(){var s=st.status;var active=s&&(s.lock||s.child_alive);setTimeout(loop,active?2000:10000)},function(){setTimeout(loop,10000)})}
loop();refreshGo();
})();
</script>
</body>
</html>
'''
