"""Control panel: token / Host / Origin checks, the start allow-list, confirmation for write runs, the lock, progress parsing,
file serving. A real server on 127.0.0.1 with a fake spawn: no kbpipe process is started."""
import http.client
import json
import os
import threading
import types
from http.server import ThreadingHTTPServer

import pytest

from kbpipe import panel as P
from kbpipe import update
from kbpipe.tests.test_runlock import write_lock

SPECS_LOG = """12:00:01 [discover] {"EXISTING": 100, "NEW_MODEL": 8, "REVIEW_MODEL": 3}
12:00:09 [extract] Toyota Innova Hycross: 3 problems here
12:00:10 [extract] Toyota Innova Hycross: 12 versions, 10 linked on both sites
12:00:20 [extract] Tata Nexon: 40 versions, 38 linked on both sites
12:00:30 [extract] Tata Nexon: 40 versions, 38 linked on both sites
12:00:40 [extract] Tata Punch: 9 versions, 9 linked on both sites
"""


class Fake:
    pid = 4242

    def __init__(self):
        self.alive = True

    def poll(self):
        return None if self.alive else 0


@pytest.fixture
def env(cfg):
    spawned = []

    def spawn(args, out):
        spawned.append(args)
        return Fake()
    cfg["prod_db"] = os.path.join(os.path.dirname(cfg["runs_dir"]), "kb.db")
    open(cfg["prod_db"], "wb").write(b"kb")
    os.makedirs(cfg["runs_dir"], exist_ok=True)
    pn = P.Panel(cfg, spawn=spawn)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), P.make_handler(pn))
    pn.server, pn.port = srv, srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield types.SimpleNamespace(pn=pn, cfg=cfg, spawned=spawned)
    srv.shutdown()
    srv.server_close()


def call(env, method, path, body=None, headers=None, token=True, host=None):
    c = http.client.HTTPConnection("127.0.0.1", env.pn.port, timeout=5)
    h = {"Host": host or "127.0.0.1:%d" % env.pn.port}
    if token:
        h["X-Panel-Token"] = env.pn.token
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw)
    except ValueError:
        return r.status, raw.decode()


def make_update(cfg, label="update_2026-12-11", opts=None, stages=None, halt=None):
    d = os.path.join(cfg["runs_dir"], label)
    os.makedirs(d, exist_ok=True)
    st = {"label": label, "created": "2026-12-11T10:00:00Z", "kb_sha1_start": "a" * 40, "opts": opts or {"no_write": True, "quick": True},
          "halt": halt, "stages": stages or {n: {"num": i, "title": n.title(), "status": "pending"} for i, n in enumerate(
              ["preflight", "specs", "brochures", "reviews", "text", "saved", "audit", "export", "checks", "pages", "pr", "images", "summary"], 1)}}
    json.dump(st, open(os.path.join(d, "state.json"), "w"))
    return d


# ---------------------------------------------------------------- security
def test_page_is_served_with_the_token_and_api_needs_it(env):
    s, page = call(env, "GET", "/", token=False)
    assert s == 200 and env.pn.token in page
    assert call(env, "GET", "/api/status", token=False)[0] == 403
    assert call(env, "GET", "/api/status", headers={"X-Panel-Token": "wrong"})[0] == 403
    assert call(env, "GET", "/api/status")[0] == 200


def test_host_and_origin_must_be_our_own(env):
    assert call(env, "GET", "/api/status", host="evil.example:%d" % env.pn.port)[0] == 403         # DNS rebinding
    assert call(env, "GET", "/api/status", host="127.0.0.1:1")[0] == 403
    assert call(env, "GET", "/api/status", headers={"Origin": "http://evil.example"})[0] == 403
    assert call(env, "GET", "/api/status", headers={"Origin": "http://127.0.0.1:%d" % env.pn.port})[0] == 200
    assert call(env, "GET", "/api/status", host="localhost:%d" % env.pn.port)[0] == 200
    assert call(env, "GET", "/", token=False, host="evil.example")[0] == 403


def test_post_body_limit_and_json(env):
    s, _ = call(env, "POST", "/api/start", {"preset": "look", "pad": "x" * 5000})
    assert s == 413
    c = http.client.HTTPConnection("127.0.0.1", env.pn.port)
    c.request("POST", "/api/start", body=b"not json", headers={"Host": "127.0.0.1:%d" % env.pn.port, "X-Panel-Token": env.pn.token, "Content-Length": "8"})
    assert c.getresponse().status == 400


# ---------------------------------------------------------------- start allow-list
@pytest.mark.parametrize("body", [
    {"preset": "nope"}, {"preset": "look", "extra": 1}, {"preset": "look", "options": {"rm": "-rf"}},
    {"preset": "look", "options": {"label": "bad label!"}}, {"preset": "look", "options": {"label": "../x"}},
    {"preset": "look", "options": {"skip_stages": ["nonsense"]}}, {"preset": "look", "options": {"max_models": 0}},
    {"preset": "look", "options": {"max_models": 501}}, {"preset": "look", "options": {"max_models": True}},
    {"preset": "look", "options": {"no_pr": "yes"}}])
def test_start_rejects_anything_off_the_allow_list(env, body):
    s, _ = call(env, "POST", "/api/start", body)
    assert s == 400 and env.spawned == []


def test_look_preset_starts_without_confirmation(env):
    s, r = call(env, "POST", "/api/start", {"preset": "look", "options": {"max_models": 5, "skip_stages": ["saved", "images"], "no_verify": True, "label": "t1"}})
    assert s == 200 and r["pid"] == 4242
    assert env.spawned == [["update", "--no-write", "--quick", "--max-models", "5", "--skip-stages", "saved,images", "--no-verify", "--label", "t1"]]


def test_write_preset_without_confirm_is_428_with_the_command(env):
    s, r = call(env, "POST", "/api/start", {"preset": "weekly", "options": {"no_pr": True}})
    assert s == 428 and r["command"] == "./bin/kbpipe update --quick --no-pr" and r["kb_sha1"] and r["may_do"] and env.spawned == []
    s, r = call(env, "POST", "/api/start", {"preset": "full", "confirm": True})
    assert s == 200 and env.spawned == [["update"]]


def test_start_refused_while_the_lock_is_held_or_own_child_alive(env):
    write_lock(env.cfg, os.getppid())
    assert call(env, "POST", "/api/start", {"preset": "look"})[0] == 409
    os.remove(os.path.join(env.cfg["runs_dir"], "kbpipe.lock"))
    assert call(env, "POST", "/api/start", {"preset": "look"})[0] == 200
    assert call(env, "POST", "/api/start", {"preset": "look"})[0] == 409          # the child is alive
    env.pn.child.alive = False
    assert call(env, "POST", "/api/start", {"preset": "look"})[0] == 200


def test_resume_and_redo_export_confirmation_follows_the_stored_opts(env):
    make_update(env.cfg, "update_a", opts={"no_write": True, "quick": True})
    s, _ = call(env, "POST", "/api/resume", {"label": "update_a"})
    assert s == 200 and env.spawned[-1] == ["update", "--resume", "--label", "update_a"]
    env.pn.child.alive = False
    make_update(env.cfg, "update_b", opts={"quick": True})
    s, r = call(env, "POST", "/api/resume", {"label": "update_b"})
    assert s == 428 and r["command"].endswith("update --resume --label update_b")
    s, _ = call(env, "POST", "/api/redo-export", {"label": "update_b"})
    assert s == 428
    s, _ = call(env, "POST", "/api/redo-export", {"label": "update_b", "confirm": True})
    assert s == 200 and env.spawned[-1] == ["update", "--resume", "--redo", "export", "--label", "update_b"]
    assert call(env, "POST", "/api/redo-export", {"label": "../x"})[0] == 400


# ---------------------------------------------------------------- stop
def test_stop_writes_the_request_file_only_for_an_active_update(env):
    assert call(env, "POST", "/api/stop", {})[0] == 409
    d = make_update(env.cfg, "update_live")
    from kbpipe import runlock
    runlock.acquire(env.cfg, "update_live", "kbpipe update")
    try:
        s, r = call(env, "POST", "/api/stop", {})
        assert s == 200 and r["label"] == "update_live"
        assert json.load(open(os.path.join(d, update.STOP_FILE)))["by"] == "panel"
        assert call(env, "GET", "/api/progress")[1]["stop_requested"] is True
    finally:
        runlock.release(env.cfg)


# ---------------------------------------------------------------- progress
def test_specs_log_parser_on_a_saved_sample(tmp_path):
    p = tmp_path / "run.log"
    p.write_text(SPECS_LOG)
    r = P.parse_specs_log(str(p))
    assert r == {"total": 108, "done": 3, "current": "Tata Punch"}                 # distinct models; the problem line does not count
    assert P.parse_specs_log(str(p), max_models=50)["total"] == 50
    assert P.parse_specs_log(str(tmp_path / "none.log")) is None


def test_progress_reports_the_running_stage_and_log(env):
    cfg = env.cfg
    stages = {n: {"num": i, "title": n.title(), "status": "done" if i < 2 else "pending"} for i, n in enumerate(
        ["preflight", "specs", "brochures", "reviews", "text", "saved", "audit", "export", "checks", "pages", "pr", "images", "summary"], 1)}
    stages["specs"].update(status="running", started="2026-12-11T10:01:00Z")
    make_update(cfg, "update_x", opts={"no_write": True, "max_models": 60}, stages=stages)
    sub = os.path.join(cfg["runs_dir"], "update_x_specs")
    os.makedirs(sub)
    open(os.path.join(sub, "run.log"), "w").write(SPECS_LOG)
    s, r = call(env, "GET", "/api/progress?label=update_x")
    assert s == 200 and [x["name"] for x in r["stages"]][:2] == ["preflight", "specs"] and len(r["stages"]) == 13
    assert r["inner"]["total"] == 60 and r["inner"]["done"] == 3 and r["inner"]["current"] == "Tata Punch" and r["log"][-1].endswith("9 linked on both sites")
    assert call(env, "GET", "/api/progress?label=..%2Fetc")[0] == 400
    assert call(env, "GET", "/api/progress?label=missing")[0] == 404


def test_history_lists_updates_and_plain_runs(env):
    make_update(env.cfg, "update_h", halt={"stage": "specs", "kind": "stopped_by_owner"})
    os.makedirs(os.path.join(env.cfg["runs_dir"], "run_1"))
    json.dump({"started": "2026-11-13T00:00:00Z", "sha1_before": "b" * 40, "write": None, "stopped": None}, open(os.path.join(env.cfg["runs_dir"], "run_1", "run.json"), "w"))
    s, r = call(env, "GET", "/api/history")
    labels = {x["label"]: x for x in r["rows"]}
    assert s == 200 and labels["update_h"]["status"] == "stopped_by_owner" and labels["update_h"]["mode"] == "look-only, quick" and "run_1" in labels
    assert r["rows"][0]["label"] == "update_h"                                       # newest first


def test_status_has_hash_lock_and_llm(env):
    s, r = call(env, "GET", "/api/status")
    assert s == 200 and len(r["kb_sha1"]) == 40 and r["lock"] is None and r["child_alive"] is False and isinstance(r["llm"], list)


# ---------------------------------------------------------------- /file
def test_file_serves_only_allowed_types_inside_runs_dir(env):
    d = make_update(env.cfg, "update_f")
    open(os.path.join(d, "UPDATE_SUMMARY.md"), "w").write("# hi")
    open(os.path.join(d, "data.csv"), "w").write("a,b")
    outside = os.path.join(os.path.dirname(env.cfg["runs_dir"]), "secret.md")
    open(outside, "w").write("no")
    t = env.pn.token
    assert call(env, "GET", "/file?path=%s&token=%s" % (os.path.join(d, "UPDATE_SUMMARY.md"), t), token=False) == (200, "# hi")
    assert call(env, "GET", "/file?path=update_f/UPDATE_SUMMARY.md&token=%s" % t, token=False)[0] == 200
    assert call(env, "GET", "/file?path=%s&token=%s" % (os.path.join(d, "data.csv"), t), token=False)[0] == 403
    assert call(env, "GET", "/file?path=%s&token=%s" % (outside, t), token=False)[0] == 403
    assert call(env, "GET", "/file?path=../secret.md&token=%s" % t, token=False)[0] == 403
    assert call(env, "GET", "/file?path=update_f/state.json&token=bad", token=False)[0] == 403
    os.symlink(outside, os.path.join(d, "link.md"))
    assert call(env, "GET", "/file?path=update_f/link.md&token=%s" % t, token=False)[0] == 403


def test_quit_stops_the_server(env):
    assert call(env, "POST", "/api/quit", {})[0] == 200


def test_progress_follows_a_custom_label_while_the_child_runs_and_history_lists_it(env):
    make_update(env.cfg, "update_2026-01-01")
    s, _ = call(env, "POST", "/api/start", {"preset": "look", "options": {"label": "paneltest"}})
    assert s == 200 and env.pn.child_label == "paneltest"
    make_update(env.cfg, "paneltest")                                  # the child creates it; no lock yet, as in the live failure
    assert call(env, "GET", "/api/progress")[1]["label"] == "paneltest"
    assert call(env, "GET", "/api/status")[1]["latest_label"] == "paneltest"
    env.pn.child.alive = False
    assert call(env, "GET", "/api/progress")[1]["label"] in ("paneltest", "update_2026-01-01")   # newest by created
    assert "paneltest" in {r["label"] for r in call(env, "GET", "/api/history")[1]["rows"]}


def test_default_label_is_found_as_the_new_folder_and_latest_ignores_the_update_prefix(env):
    make_update(env.cfg, "old_one")
    s, _ = call(env, "POST", "/api/start", {"preset": "look"})
    assert s == 200 and env.pn.child_label is None
    d = make_update(env.cfg, "update_2026-12-12")
    st = json.load(open(os.path.join(d, "state.json")))
    st["created"] = "2026-12-12T00:00:00Z"
    json.dump(st, open(os.path.join(d, "state.json"), "w"))
    assert call(env, "GET", "/api/progress")[1]["label"] == "update_2026-12-12"
    env.pn.child.alive = False
    make_update(env.cfg, "zz_custom")
    assert env.pn.latest_label() == "update_2026-12-12"                 # newest by created, not by name or prefix


def test_page_controls_have_accessible_names():
    import re
    page = P.PAGE
    for i in ("o-nopr", "o-noverify", "o-max", "o-label"):
        assert re.search(r'<input[^>]*id="%s"' % i, page) and 'for="%s"' % i in page
        assert not re.search(r'<input[^>]*id="%s"[^>]*aria-label=' % i, page)          # the visible label names it; an aria-label would override it
    radios = re.findall(r'<input type="radio"[^>]*>', page)
    assert len(radios) == 3 and all("aria-describedby" in r and "aria-label=" not in r for r in radios)
    assert 'id:id' in page and "x[2]" in page and '"aria-label":"Skip "' not in page
    assert 'Run going: ' in page


def test_resume_and_redo_ask_for_confirmation_when_the_stored_run_wrote_even_with_no_pr(env):
    make_update(env.cfg, "update_np", opts={"no_write": False, "no_pr": True})
    for path, body in (("/api/resume", {"label": "update_np"}), ("/api/redo-export", {"label": "update_np"})):
        s, r = call(env, "POST", path, body)
        assert s == 428 and r["command"] and env.spawned == []


def test_labels_made_only_of_dots_are_rejected(env):
    for lb in (".", "..", "..."):
        assert call(env, "POST", "/api/start", {"preset": "look", "options": {"label": lb}})[0] == 400
        assert call(env, "GET", "/api/progress?label=%s" % lb)[0] == 400
        assert call(env, "POST", "/api/redo-export", {"label": lb})[0] == 400
    assert P.good_label("a.b") and not P.good_label("..")


def test_bad_content_length_is_400(env):
    import socket
    for cl in ("-5", "abc", "1.5", None):
        sk = socket.create_connection(("127.0.0.1", env.pn.port), timeout=5)
        head = "POST /api/stop HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nX-Panel-Token: %s\r\n" % (env.pn.port, env.pn.token)
        if cl is not None:
            head += "Content-Length: %s\r\n" % cl
        sk.sendall((head + "Connection: close\r\n\r\n").encode())
        first = sk.recv(200).split(b"\r\n")[0]
        sk.close()
        assert b" 400 " in first, (cl, first)


def test_history_shows_staged_only_for_a_no_write_run(env):
    for name, stopped in (("run_nw", "--no-write: staged and gated, the KB was not touched"), ("run_bad", "gates failed on staging")):
        os.makedirs(os.path.join(env.cfg["runs_dir"], name))
        json.dump({"started": "2026-11-13T00:00:00Z", "sha1_before": "b" * 40, "write": None, "stopped": stopped},
                  open(os.path.join(env.cfg["runs_dir"], name, "run.json"), "w"))
    rows = {r["label"]: r for r in call(env, "GET", "/api/history")[1]["rows"]}
    assert rows["run_nw"]["status"] == "staged only (no write)" and rows["run_bad"]["status"] == "stopped"


def test_page_has_the_polish():
    page = P.PAGE
    assert "Resume continues with that stage." in page and "Nothing from that stage was kept." in page and "No run in progress." in page
    assert "dialog::backdrop{background:color-mix(in srgb,var(--ink)" in page
    assert "st.starting=" in page and "Starting\u2026" in page


def test_start_response_carries_the_label(env):
    s, r = call(env, "POST", "/api/start", {"preset": "look", "options": {"label": "lbl1"}})
    assert s == 200 and r["label"] == "lbl1"
