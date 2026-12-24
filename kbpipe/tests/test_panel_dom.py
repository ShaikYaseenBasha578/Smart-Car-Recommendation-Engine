"""Panel v4 under node with a small DOM stub (panel_dom.js): the page script is the real one, the data is what the real server returns."""
import json
import os
import shutil
import subprocess

import pytest

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_panel_ui import NAMES
from kbpipe.tests.test_panel_v3 import run_json
from kbpipe.tests.test_panel_v4 import done_stages

NODE = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
STUB = os.path.join(os.path.dirname(__file__), "panel_dom.js")
SHA_A, SHA_B = "7e5478c5" + "0" * 32, "37b583ab" + "0" * 32


def full_run_with_failed_attempts(env, label="u_full", same_sha=False):
    """The shape of update_full_2026-11-17: brochures attempts 1 and 2 recorded `write stopped`, attempt 3 wrote cleanly; the database moved."""
    st = done_stages()
    for n, e in st.items():
        e["kb_sha1_before"] = e["kb_sha1_after"] = SHA_A if same_sha or NAMES.index(n) < 2 else SHA_B
    st["specs"]["data"] = {"wrote": False}
    make_update(env.cfg, label, opts={"no_write": False}, stages=st)
    state = json.load(open(os.path.join(env.cfg["runs_dir"], label, "state.json")))
    state["kb_sha1_start"] = SHA_A
    json.dump(state, open(os.path.join(env.cfg["runs_dir"], label, "state.json"), "w"))
    run_json(env, label + "_brochures", stopped="write stopped: unable to open database file", started="2026-11-17T07:51:44Z")
    run_json(env, label + "_brochures_2", stopped="write stopped: unable to open database file", started="2026-11-17T13:02:57Z")
    run_json(env, label + "_brochures_3", write={"sha1_before": SHA_B, "sha1_after": SHA_B, "backup": "/x/pre.db", "integrity_check": "ok", "prod_equals_staging": True, "rows": 0},
             started="2026-11-17T13:24:22Z")
    return label


# ---------------------------------------------------------------- server: attempts and db_changed
def test_run_gates_reads_every_attempt_in_order_and_names_the_folder(env):
    lb = full_run_with_failed_attempts(env)
    r = call(env, "GET", "/api/progress?label=" + lb)[1]
    g = r["gates"]
    assert [(f["attempt"], f["attempt_no"]) for f in g["failures"]] == [(lb + "_brochures", 1), (lb + "_brochures_2", 2)]
    assert [(w["attempt"], w["sha1_after"][:8]) for w in g["writes"]] == [(lb + "_brochures_3", "37b583ab")]
    assert r["db_changed"] is True and g["db_changed"] is True


def test_attempt_folders_ignore_stopped_copies_and_symlinks_outside_runs_dir(env, tmp_path):
    lb = "u_att"
    make_update(env.cfg, lb, stages=done_stages())
    run_json(env, lb + "_specs_stopped_20261117", stopped="write stopped: should not count")
    out = tmp_path / "outside"
    out.mkdir()
    json.dump({"stopped": "write stopped: outside"}, open(out / "run.json", "w"))
    os.symlink(str(out), os.path.join(env.cfg["runs_dir"], lb + "_specs_2"))
    assert call(env, "GET", "/api/progress?label=" + lb)[1]["gates"]["failures"] == []


def test_db_changed_is_true_false_or_unknown_never_guessed(env):
    full_run_with_failed_attempts(env, "u_t")
    make_update(env.cfg, "u_same", opts={"no_write": False}, stages=done_stages())               # every fingerprint equal to the start
    st = json.load(open(os.path.join(env.cfg["runs_dir"], "u_same", "state.json")))
    st["kb_sha1_start"] = "a" * 40
    for e in st["stages"].values():
        e["kb_sha1_after"] = "a" * 40
    json.dump(st, open(os.path.join(env.cfg["runs_dir"], "u_same", "state.json"), "w"))
    make_update(env.cfg, "u_unk", opts={"no_write": False}, stages=done_stages())                  # no fingerprints at all
    st = json.load(open(os.path.join(env.cfg["runs_dir"], "u_unk", "state.json")))
    st["kb_sha1_start"] = None
    json.dump(st, open(os.path.join(env.cfg["runs_dir"], "u_unk", "state.json"), "w"))
    make_update(env.cfg, "u_look", opts={"no_write": True}, stages=done_stages())
    got = {lb: call(env, "GET", "/api/progress?label=" + lb)[1]["db_changed"] for lb in ("u_t", "u_same", "u_unk", "u_look")}
    assert got == {"u_t": True, "u_same": False, "u_unk": None, "u_look": False}


def test_history_row_matches_the_progress_view(env):
    lb = full_run_with_failed_attempts(env)
    row = [r for r in call(env, "GET", "/api/history")[1]["rows"] if r["label"] == lb][0]
    assert row["write_failed"] is True and row["db_changed"] is True and row["tone"] == "warn"
    lb2 = full_run_with_failed_attempts(env, "u_same", same_sha=True)
    row2 = [r for r in call(env, "GET", "/api/history")[1]["rows"] if r["label"] == lb2][0]
    assert row2["write_failed"] is True and row2["db_changed"] is False and row2["tone"] == "bad"


# ---------------------------------------------------------------- the bar, the hubs, the strip and History agree
@NODE
def test_result_bar_hubs_strip_and_history_never_contradict(env):
    probe_src = ""
    for f in ("pure.js",):
        probe_src += open(os.path.join(os.path.dirname(P.__file__), "panel_page", f)).read()
    cases = {}
    for key, same in (("changed", False), ("unchanged", True)):
        lb = full_run_with_failed_attempts(env, "u_" + key, same_sha=same)
        p = call(env, "GET", "/api/progress?label=" + lb)[1]
        h = [r for r in call(env, "GET", "/api/history")[1]["rows"] if r["label"] == lb][0]
        cases[key] = {"p": p, "h": h}
    probe = probe_src + """
var C=%s,out={};
Object.keys(C).forEach(function(k){var p=C[k].p,r=resultView(p,"finished"),hv=hubViews(p,{finished:true}),cells=stripCells(p).map(function(c){return c.title});
  out[k]={tone:r.tone,sentence:r.sentence,line:r.line,gate:hv.gate,db:hv.db,hist:histResult(C[k].h),htone:histTone(C[k].h),cells:cells,sel:gateTrouble(p)}});
console.log(JSON.stringify(out));""" % json.dumps(cases)
    o = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout)
    c, u = o["changed"], o["unchanged"]
    assert c["tone"] == "warn" and c["sentence"] == "Run finished, but a save reported an error" and c["line"].startswith("The database did change.")
    assert c["gate"]["note"] == "Error recorded" and c["gate"]["k"] == "warn" and c["db"]["note"] == "Changed" and c["db"]["k"] == "warn"
    assert c["htone"] == "warn" and c["hist"] == "Finished, but a save reported an error" and c["sel"] is True
    assert u["tone"] == "bad" and u["sentence"] == "A save failed" and u["line"] == "The database was not changed."
    assert u["gate"]["note"] == "Save failed" and u["gate"]["k"] == "bad" and u["db"]["note"] == "Not changed"
    assert u["htone"] == "bad" and u["hist"].startswith("A save failed")
    assert not any("filled" in t or "added" in t for t in u["cells"])         # nothing is shown as added when nothing was saved
    for v in o.values():
        assert v["tone"] != "ok" and "Nothing needed saving" not in v["sentence"]


@NODE
def test_result_bar_for_every_case():
    pure = open(os.path.join(os.path.dirname(P.__file__), "panel_page", "pure.js")).read()
    probe = pure + r"""
function stg(name,status,counts){return {name:name,num:1,status:status,counts:counts||null,facts:[],tools:[],warnings:[],wrote:null}}
function vd(o){var dc=o.dc===undefined?null:o.dc,W=o.writes||[],a=o.audit,run="finished",at=null;
  if(o.halt){run=o.halt.kind==="stopped_by_owner"?"stopped":(o.halt.kind==="stopped_on_limit"?"limit":"failed");at=o.halt.stage}
  return {run:run,at:at,db_changed:dc,saves:(o.fail||[]).length?"error":((o.unread||[]).length||W.some(function(w){return !w.sha1_after})?"unreadable":(W.length?"ok":"none")),
    audit:a?(a.mismatch>0?"wrong":(a.match>0?"ok":"unverified")):"none",audit_counts:a||null,outside:false,
    nothing_saved:(dc===true||W.length||o.wrote)?"kept":(dc===false&&!(o.fail||[]).length&&!(o.unread||[]).length?"none":"unknown"),label:"",todo:[],error_steps:[],look:!!o.look}}
function mk(o){var p={label:"l",opts:{no_write:!!o.look},halt:o.halt||null,active:false,db_changed:o.dc===undefined?null:o.dc,verdict:vd(o),
  gates:{writes:o.writes||[],failures:o.fail||[],unreadable:o.unread||[]},cars:o.cars||null,totals:o.totals||{filled:null,changed:null,wrote:!!o.wrote},
  span:{work_seconds:60,wall_seconds:60,resumes:0},summary_info:{},stages:[stg("audit",o.audit?"done":"skipped",o.audit||null),stg("pr","done")]};return p}
var ok={sha1_before:"a",sha1_after:"b"},F=[{stage:"brochures",attempt:"x_brochures",attempt_no:1,message:"write stopped: boom"}];
var R={
 failChanged:resultView(mk({fail:F,dc:true}),"finished"),failSame:resultView(mk({fail:F,dc:false}),"finished"),failUnknown:resultView(mk({fail:F,dc:null}),"finished"),
 unread:resultView(mk({unread:["audit"],dc:false}),"finished"),noSha:resultView(mk({writes:[{sha1_before:"a",sha1_after:null}],dc:true,wrote:true}),"finished"),
 mismatch:resultView(mk({audit:{n:10,match:9,mismatch:1,unchecked:0},dc:true,wrote:true,writes:[ok]}),"finished"),
 nothing:resultView(mk({dc:false}),"finished"),unknown:resultView(mk({dc:null}),"finished"),
 good:resultView(mk({audit:{n:10,match:10,mismatch:0,unchecked:0},dc:true,wrote:true,writes:[ok],cars:{total:2}}),"finished"),
 look:resultView(mk({look:true,dc:false}),"finished"),
 limit:resultView(mk({halt:{stage:"audit",kind:"stopped_on_limit",why:""}}),"halted")};
var p3=mk({dc:true,wrote:true,writes:[ok]});p3.stages[0].status="stopped_on_limit";p3.verdict.run="limit";p3.verdict.at="audit";
R.noHaltLimit=resultView(p3,"halted");
R.why=shortWhy("the app worktree /Users/x/carrec_worktrees/recsys-v3 has uncommitted changes that kbpipe would overwrite so it stopped before doing anything else at all",60);
console.log(JSON.stringify(R));"""
    r = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout)
    assert (r["failChanged"]["tone"], r["failChanged"]["sentence"]) == ("warn", "Run finished, but a save reported an error")
    assert r["failChanged"]["line"] == "The database did change. Open Safety gate to see what was recorded."
    assert (r["failSame"]["tone"], r["failSame"]["sentence"], r["failSame"]["line"]) == ("bad", "A save failed", "The database was not changed.")
    assert (r["failUnknown"]["tone"], r["failUnknown"]["line"]) == ("bad", "Whether the database changed is not known.")
    assert (r["unread"]["tone"], r["unread"]["sentence"]) == ("warn", "Run finished, but a save record could not be read")
    assert r["noSha"]["tone"] == "warn"
    assert (r["mismatch"]["tone"], r["mismatch"]["sentence"]) == ("warn", "Run finished; the audit found 1 wrong value")
    assert (r["nothing"]["tone"], r["nothing"]["sentence"]) == ("ok", "Run finished. Nothing needed saving.")
    assert (r["unknown"]["tone"], r["unknown"]["sentence"]) == ("ok", "Run finished.")
    assert r["good"]["tone"] == "ok" and "sample check passed" in r["good"]["sentence"] and "and checked" not in r["good"]["sentence"]
    assert r["look"]["tone"] == "ok" and r["limit"]["tone"] == "warn" and r["noHaltLimit"]["tone"] == "warn"
    assert r["why"].startswith("The app worktree recsys-v3 has") and "/" not in r["why"] and not r["why"].endswith(" ") and r["why"].endswith("…")


# ---------------------------------------------------------------- the page under a DOM stub
def fixtures(env, tmp_path):
    full = full_run_with_failed_attempts(env, "u_dom")
    stopped = {n: {"num": i, "title": n, "status": "pending"} for i, n in enumerate(NAMES, 1)}
    stopped["preflight"]["status"] = "done"
    stopped["preflight"]["kb_sha1_after"] = "a" * 40
    make_update(env.cfg, "u_stop", stages=stopped, opts={"no_write": False}, halt={"stage": "specs", "kind": "stopped_by_owner", "why": "x", "resume": "./bin/kbpipe update --resume --label u_stop"})
    run = done_stages()
    run["audit"]["status"] = "running"
    for n in ("export", "checks", "pages", "pr", "images", "summary"):
        run[n]["status"] = "pending"
    make_update(env.cfg, "u_run", stages=run, opts={"no_write": False})
    sub = os.path.join(env.cfg["runs_dir"], "u_run_audit")
    os.makedirs(sub)
    open(os.path.join(sub, "run.log"), "w").write("13:22:25 [verify] 200 of 337 cells checked\n")
    prog = {lb: call(env, "GET", "/api/progress?label=" + lb)[1] for lb in ("u_dom", "u_stop", "u_run")}
    status = call(env, "GET", "/api/status")[1]
    idle = dict(status, lock=None, active_label=None, child_alive=False)
    busy = dict(status, lock={"pid": os.getpid(), "label": "u_run", "cmd": "x", "started": "2026-12-12T00:00:00Z"}, active_label="u_run")
    prog["u_run"]["active"] = True
    page = P.PAGE.replace("__TOKEN__", "tok").replace("__STAGES__", P.STAGE_DEFS)
    data = {"html": page, "progress": prog, "history": call(env, "GET", "/api/history")[1], "status": idle, "overview": call(env, "GET", "/api/overview")[1],
            "stages": json.loads(P.STAGE_DEFS), "idle": "u_stop", "current_for": {"resume": "u_stop", "stop": "u_run", "redo": "u_dom", "survive": "u_run"},
            "status_for": {"resume": idle, "stop": busy, "redo": idle, "survive": busy}}
    data["progress"][""] = prog["u_stop"]
    path = tmp_path / "fx.json"
    json.dump(data, open(path, "w"))
    return str(path)


def run_scenario(name, path):
    r = subprocess.run(["node", STUB, name, path], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


@NODE
def test_new_run_sheet_posts_the_chosen_options_then_confirms(env, tmp_path):
    o = run_scenario("sheet", fixtures(env, tmp_path))
    assert o["errors"] == [] and o["open"] is True
    assert o["first"] == [{"preset": "weekly", "options": {"max_models": 3, "skip_stages": ["audit"], "no_pr": True, "label": "mine"}}]
    assert o["dlgOpen"] is True and o["dlgCmd"] == "kbpipe update --quick" and "writes the database" in o["goText"].lower()
    assert o["posts"][1][1]["confirm"] is True and o["posts"][1][0] == "/api/start" and o["sheetClosed"] is True


@NODE
def test_a_refused_start_says_why_inside_the_open_sheet(env, tmp_path):
    o = run_scenario("refused", fixtures(env, tmp_path))
    msg = "No AI checker is available: X."
    assert o["errors"] == [] and o["open"] is True and o["now"] == msg and o["later"] == msg and o["reopened"] == ""


@NODE
def test_resume_stop_and_redo_flows(env, tmp_path):
    fx = fixtures(env, tmp_path)
    r = run_scenario("resume", fx)
    assert r["found"] and r["posts"][0] == ["/api/resume", {"label": "u_stop"}] and r["posts"][1] == ["/api/resume", {"label": "u_stop", "confirm": True}]
    s = run_scenario("stop", fx)
    assert s["label"] == "Stop after this step" and s["posts"] == [["/api/stop", {}]] and s["errors"] == []
    d = run_scenario("redo", fx)
    assert d["found"] and d["barActs"] == [] and d["posts"][0][0] == "/api/redo-export" and d["posts"][1][1]["confirm"] is True      # not in the result bar, in the Export panel


@NODE
def test_quit_needs_two_clicks_within_four_seconds(env, tmp_path):
    o = run_scenario("quit", fixtures(env, tmp_path))
    assert o["afterFirst"] == 0 and "again" in o["firstText"].lower() and o["posts"] == ["/api/quit"] and o["gone"] is True and o["slowPosts"] == 0


@NODE
def test_history_table_renders_outcomes_that_agree_with_the_bar(env, tmp_path):
    o = run_scenario("history", fixtures(env, tmp_path))
    assert o["errors"] == [] and o["replayBtns"] >= 0
    full = [r for r in o["rows"] if "u_dom" in r][0]
    assert "Finished, but a save reported an error" in full and "Finished ·" not in full


@NODE
def test_focus_open_details_and_selection_survive_polls(env, tmp_path):
    o = run_scenario("survive", fixtures(env, tmp_path))
    u, c = o["unchanged"], o["changedLog"]
    assert o["errors"] == [] and u["polls"] >= 3 and u["posts"] == 0
    assert u["before"]["active"] and u["before"]["pressed"] == "true"
    assert u["active"] and u["open"] and u["same"] and u["pressed"] == "true"          # nothing rebuilt when the data did not change
    assert c["active"] and c["open"] and c["same"]                                      # a changed log line does not rebuild the step panel
