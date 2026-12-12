"""One server verdict decides what a run was; these tests pin the cases that used to be guessed in the page."""
import json
import os

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_panel_v3 import run_json
from kbpipe.tests.test_panel_v4 import done_stages

A, B = "a" * 40, "b" * 40


def prog(env, label):
    s, r = call(env, "GET", "/api/progress?label=" + label)
    assert s == 200
    return r


def test_a_step_left_running_by_a_dead_run_is_ended_unexpectedly(env):
    st = done_stages()
    st["images"]["status"] = "running"
    for n in ("summary",):
        st[n]["status"] = "pending"
    make_update(env.cfg, "u_dead", opts={"no_write": False}, stages=st)
    v = prog(env, "u_dead")["verdict"]
    assert v["run"] == "ended" and v["at"] == "images" and v["tone"] == "warn" and v["label"] == "Ended unexpectedly"
    row = [r for r in call(env, "GET", "/api/history")[1]["rows"] if r["label"] == "u_dead"][0]
    assert row["verdict"]["run"] == "ended" and row["tone"] == "warn"


def test_a_pending_summary_means_the_run_did_not_finish(env):
    st = done_stages()
    st["summary"]["status"] = "pending"
    make_update(env.cfg, "u_nosum", opts={"no_write": False}, stages=st)
    assert prog(env, "u_nosum")["verdict"]["run"] == "unfinished"


def test_db_changed_checks_writes_first_and_no_write_last():
    st = {"opts": {"no_write": True}, "kb_sha1_start": A,
          "stages": {"specs": {"num": 2, "status": "done", "started": "x", "kb_sha1_before": A, "kb_sha1_after": B, "data": {"wrote": True}},
                     "reviews": {"num": 4, "status": "done", "started": "x", "kb_sha1_before": B, "kb_sha1_after": B}}}
    assert P.db_changed(st) is True                                    # wrote, then was resumed look-only
    st2 = {"opts": {"no_write": False}, "kb_sha1_start": A,
           "stages": {"specs": {"num": 2, "status": "done", "started": "x", "kb_sha1_before": A, "kb_sha1_after": A},
                      "reviews": {"num": 4, "status": "running", "started": "x"}}}
    assert P.db_changed(st2) is None                                   # a started step left no after-fingerprint
    assert P.db_changed(dict(st2, opts={"no_write": True}, stages={"specs": st2["stages"]["specs"]})) is False
    assert P.db_changed({"opts": {}, "stages": {"specs": {"num": 2, "status": "done", "started": "x", "kb_sha1_before": A, "kb_sha1_after": B}}, "kb_sha1_start": A}) is True


def test_a_write_whose_checks_failed_is_a_save_error(env):
    st = done_stages()
    for e in st.values():
        e["kb_sha1_before"] = e["kb_sha1_after"] = A
    make_update(env.cfg, "u_int", opts={"no_write": False}, stages=st)
    run_json(env, "u_int_brochures", write={"sha1_before": A, "sha1_after": B, "integrity_check": "malformed", "prod_equals_staging": True, "rows": 3})
    v = prog(env, "u_int")["verdict"]
    assert v["saves"] == "error" and v["tone"] != "ok" and "brochures" in v["error_steps"]
    run_json(env, "u_int_brochures", write={"sha1_before": A, "sha1_after": B, "integrity_check": "ok", "prod_equals_staging": False, "rows": 3})
    assert prog(env, "u_int")["verdict"]["saves"] == "error"


def test_audit_needs_a_match_and_no_mismatch(env):
    def audit_state(label, n, match, mismatch):
        st = done_stages()
        st["audit"]["data"] = {"overall": {"n": n, "match": match, "mismatch": mismatch}}
        for e in st.values():
            e["kb_sha1_before"] = e["kb_sha1_after"] = A
        make_update(env.cfg, label, opts={"no_write": False}, stages=st)
        return prog(env, label)["verdict"]["audit"]
    assert audit_state("u_a1", 10, 10, 0) == "ok"
    assert audit_state("u_a2", 10, 0, 0) == "unverified"
    assert audit_state("u_a3", 10, 9, 1) == "wrong"


def test_totals_sum_only_steps_that_wrote_and_say_what_was_ready_but_not_saved():
    stages = {"specs": {"status": "done", "data": {"wrote": True, "filled": 5, "changed": 0, "confirmed": 1}},
              "brochures": {"status": "done", "data": {"wrote": False, "filled": 7, "changed": 0, "confirmed": 1}}}
    t = P.Panel.blanks_total(stages)
    assert t["filled"] == 5 and t["ready"] == 7 and t["wrote"] is True


def test_a_created_that_is_not_a_string_breaks_nothing(env):
    make_update(env.cfg, "u_odd", opts={"no_write": False}, stages=done_stages())
    p = os.path.join(env.cfg["runs_dir"], "u_odd", "state.json")
    s = json.load(open(p))
    s["created"] = 12345
    json.dump(s, open(p, "w"))
    assert call(env, "GET", "/api/progress?label=u_odd")[0] == 200
    assert call(env, "GET", "/api/history")[0] == 200
    assert call(env, "GET", "/api/overview")[0] == 200
    assert call(env, "GET", "/api/status")[0] == 200


def test_left_for_you_comes_from_the_records(env):
    st = done_stages(pr={"url": "https://github.com/x/y/pull/41"}, images={"need_human": 5}, specs={"review_items": 392, "wrote": False})
    for e in st.values():
        e["kb_sha1_before"] = e["kb_sha1_after"] = A
    make_update(env.cfg, "u_todo", opts={"no_write": False}, stages=st)
    todo = prog(env, "u_todo")["verdict"]["todo"]
    assert {"kind": "pr", "n": "41", "url": "https://github.com/x/y/pull/41"} in todo or any(t["kind"] == "pr" for t in todo)
    assert any(t["kind"] == "photos" and t["n"] == 5 for t in todo) and any(t["kind"] == "review" and t["n"] == 392 for t in todo)
    make_update(env.cfg, "u_none", opts={"no_write": False}, stages=done_stages())
    assert prog(env, "u_none")["verdict"]["todo"] == []


def test_decisions_are_listed_apart_from_changes(env):
    make_update(env.cfg, "u_dec", opts={"no_write": False}, stages=done_stages())
    d = os.path.join(env.cfg["runs_dir"], "u_dec_specs")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "REVIEW_x.md"), "w").write("## M-1 Tata Sierra\n## M-2 Kia Syros\n")
    ch = prog(env, "u_dec")["changes"]
    assert ch["rows"] == [] and ch["decisions"]["total"] == 2


def test_a_run_that_wrote_and_was_resumed_look_only_is_never_called_nothing_saved(env):
    import shutil
    import subprocess
    st = done_stages()
    for e in st.values():
        e["kb_sha1_before"] = e["kb_sha1_after"] = B
    st["specs"]["kb_sha1_before"], st["specs"]["kb_sha1_after"] = A, B
    st["specs"]["data"] = {"wrote": True, "filled": 5, "changed": 0, "confirmed": 1, "new_models": 3}
    st["pr"]["status"] = st["images"]["status"] = st["summary"]["status"] = "pending"
    st["audit"]["status"] = "stopped"
    make_update(env.cfg, "u_wr", opts={"no_write": True}, stages=st,
                halt={"stage": "audit", "kind": "stopped_by_owner", "why": "x", "resume": "x"})
    p = prog(env, "u_wr")
    v = p["verdict"]
    assert v["db_changed"] is True and v["look"] is False and v["nothing_saved"] == "kept"
    fin = done_stages()
    for e in fin.values():
        e["kb_sha1_before"] = e["kb_sha1_after"] = B
    fin["specs"]["kb_sha1_before"] = A
    fin["specs"]["data"] = {"wrote": True, "filled": 5, "changed": 0}
    make_update(env.cfg, "u_wr2", opts={"no_write": True}, stages=fin)
    p2 = prog(env, "u_wr2")
    assert p2["verdict"]["label"] == "Finished" and p2["verdict"]["look"] is False
    if shutil.which("node"):
        pure = open(os.path.join(os.path.dirname(P.__file__), "panel_page", "pure.js")).read()
        probe = pure + "var P=%s,Q=%s;console.log(JSON.stringify({a:resultView(P,'halted'),b:resultView(Q,'finished'),c:stripCells(Q).map(function(c){return c.title+' '+(c.sub||'')})}))" % (json.dumps(p), json.dumps(p2))
        o = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout)
        assert o["a"]["line"] == "Saved steps are kept"
        assert "Nothing was saved" not in json.dumps(o) and "not added" not in json.dumps(o) and "Look-only" not in o["b"]["sentence"]
