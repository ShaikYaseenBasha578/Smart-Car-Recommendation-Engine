"""Second review: the verdict is the only source of words. Server cases (N2, N4, N5, L-b/c/d), page cases through node (N1, N3, N6, N7, N8)
and one table-driven consistency test that renders every view for twelve run shapes."""
import json
import os
import shutil
import subprocess

import pytest

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_panel_dom import STUB, SHA_A, SHA_B, full_run_with_failed_attempts
from kbpipe.tests.test_panel_v3 import run_json
from kbpipe.tests.test_panel_v4 import done_stages

NODE = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
PURE = os.path.join(os.path.dirname(P.__file__), "panel_page", "pure.js")
A, B = "a" * 40, "b" * 40


def prog(env, label):
    s, r = call(env, "GET", "/api/progress?label=" + label)
    assert s == 200
    return r


def fp(st, before, after, names=None):
    for n, e in st.items():
        if names is None or n in names:
            e["kb_sha1_before"], e["kb_sha1_after"] = before, after


def node_json(probe):
    out = subprocess.run(["node", "-e", open(PURE).read() + probe], capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


# ---------------------------------------------------------------- server
def test_n2_a_running_step_has_no_valid_after_fingerprint():
    st = {"opts": {"no_write": False}, "kb_sha1_start": A,
          "stages": {"specs": {"num": 2, "status": "done", "started": "x", "kb_sha1_before": A, "kb_sha1_after": A},
                     "reviews": {"num": 4, "status": "running", "started": "x", "kb_sha1_before": A, "kb_sha1_after": B}}}   # B is stale, left from before a resume
    assert P.db_changed(st) is None


def test_n4_outside_needs_no_failure_no_unreadable_and_no_step_that_changed_it_itself(env):
    st = done_stages()
    fp(st, A, A)
    make_update(env.cfg, "u_out_fail", opts={"no_write": False}, stages=st)
    run_json(env, "u_out_fail_specs", stopped="write stopped: boom")
    s = json.load(open(os.path.join(env.cfg["runs_dir"], "u_out_fail", "state.json")))
    s["kb_sha1_start"] = B
    json.dump(s, open(os.path.join(env.cfg["runs_dir"], "u_out_fail", "state.json"), "w"))
    v = prog(env, "u_out_fail")["verdict"]
    assert v["db_changed"] is True and v["outside"] is False          # a failed save is on record: not "outside"
    st2 = done_stages()
    fp(st2, A, A)
    st2["specs"]["kb_sha1_after"] = B                                  # this step moved it itself
    make_update(env.cfg, "u_out_step", opts={"no_write": False}, stages=st2)
    assert prog(env, "u_out_step")["verdict"]["outside"] is False


def test_n5_audit_ok_needs_zero_mismatch_and_at_least_80_percent(env):
    def audit(label, data):
        st = done_stages()
        st["audit"]["data"] = data
        fp(st, A, A)
        make_update(env.cfg, label, opts={"no_write": False}, stages=st)
        return prog(env, label)["verdict"]["audit"]
    assert audit("u_n5a", {"overall": {"n": 337, "match": 1, "mismatch": 0}}) == "unverified"
    assert audit("u_n5b", {"overall": {"n": 337, "match": 333}}) == "unverified"            # mismatch not recorded: unknown, not zero
    assert audit("u_n5c", {"overall": {"n": 10, "match": 8, "mismatch": 0}}) == "ok"
    assert audit("u_n5d", {"overall": {"n": 10, "match": 7, "mismatch": 0}}) == "unverified"


def test_lb_lc_ld_attempt_wording_and_the_attempt_the_checklist_judges(env):
    st = done_stages()
    fp(st, A, A)
    make_update(env.cfg, "u_lb", opts={"no_write": False}, stages=st)
    run_json(env, "u_lb_brochures", stopped="write stopped: only attempt")
    v = prog(env, "u_lb")["verdict"]
    assert "also" not in v["summary"] and "1 attempt reported an error" in v["summary"]       # L-b
    run_json(env, "u_lb_brochures", stopped="write stopped: a")
    run_json(env, "u_lb_brochures_2", write={"sha1_before": A, "sha1_after": None, "integrity_check": "ok", "prod_equals_staging": True})
    assert "saved its changes" not in prog(env, "u_lb")["verdict"]["summary"]                  # L-c: no final fingerprint
    # L-d: attempt 1 saved, attempt 2 found nothing: the checklist judges attempt 1 (the last with something to save)
    run_json(env, "u_lb_brochures", write={"sha1_before": A, "sha1_after": B, "integrity_check": "ok", "prod_equals_staging": True})
    run_json(env, "u_lb_brochures_2", write={"sha1_before": B, "sha1_after": B, "integrity_check": "ok", "prod_equals_staging": True})
    ws = {w["attempt_no"]: w for w in prog(env, "u_lb")["gates"]["writes"]}
    assert ws[1]["final"] is True and ws[2]["final"] is False


# ---------------------------------------------------------------- page, through node
@NODE
def test_n6_n7_n8_words_from_the_verdict(env):
    # N6: a write record whose fingerprints are equal: never "Database updated"
    st = done_stages()
    fp(st, A, A)
    make_update(env.cfg, "u_eq", opts={"no_write": False}, stages=st)
    run_json(env, "u_eq_specs", write={"sha1_before": A, "sha1_after": A, "backup": "/x/b.db", "integrity_check": "ok", "prod_equals_staging": True, "rows": 0})
    p_eq = prog(env, "u_eq")
    # N7: a look-only run that found 107 fillable blanks
    st2 = done_stages(specs={"wrote": False, "filled": 107, "changed": 2, "confirmed": 5, "new_models": 4}, brochures={"wrote": False, "filled": 0, "changed": 0, "confirmed": 0})
    fp(st2, A, A)
    make_update(env.cfg, "u_look107", opts={"no_write": True}, stages=st2)
    p_look = prog(env, "u_look107")
    # N8: unreadable and audit cases in History
    st3 = done_stages()
    st3["audit"]["data"] = {"overall": {"n": 10, "match": 9, "mismatch": 1}}
    fp(st3, A, A)
    make_update(env.cfg, "u_wrong", opts={"no_write": False}, stages=st3)
    st4 = done_stages()
    fp(st4, A, A)
    make_update(env.cfg, "u_unr", opts={"no_write": False}, stages=st4)
    os.makedirs(os.path.join(env.cfg["runs_dir"], "u_unr_specs"), exist_ok=True)
    open(os.path.join(env.cfg["runs_dir"], "u_unr_specs", "run.json"), "w").write("{bad")
    rows = {r["label"]: r for r in call(env, "GET", "/api/history")[1]["rows"]}
    o = node_json("var E=%s,L=%s,W=%s,U=%s;console.log(JSON.stringify({eq:resultView(E,'finished').sentence,strip:stripCells(L).map(function(c){return c.title}),hw:histResult(W),hu:histResult(U)}))"
                  % (json.dumps(p_eq), json.dumps(p_look), json.dumps(rows["u_wrong"]), json.dumps(rows["u_unr"])))
    assert "Database updated" not in o["eq"] and "already in the database" in o["eq"]
    assert any("107 blanks would be filled" in t for t in o["strip"])
    assert o["hw"] != "Finished" and "wrong" in o["hw"].lower()
    assert "could not be read" in o["hu"]


SCRIPT = r"""
const fs=require('fs');const {boot}=require(process.argv[2]);const F=JSON.parse(fs.readFileSync(process.argv[3]));
const cl=x=>JSON.parse(JSON.stringify(x));
function mk(o){o=o||{};return boot(F.html,{stages:F.stages,now:1796000000000,handler:(path,rec)=>{const u=path.split('?')[0];
  if(rec.method==='POST')return{status:200,body:{label:'n'}};
  if(o.rec)o.rec.push(path);
  if(u==='/api/progress'){const m=/label=([^&]*)/.exec(path);const l=m?decodeURIComponent(m[1]):(o.def||F.def);return F.progress[l]?{status:200,body:cl(F.progress[l])}:{status:404,body:{error:'x'}}}
  if(u==='/api/status')return{status:200,body:o.status||F.status};if(u==='/api/history')return{status:200,body:F.history};return{status:200,body:{}}}})}
(async()=>{const out={};
 if(F.mode==='table'){
  for(const lb of F.labels){const H=mk({def:lb});await H.settle(50);
   const r={bar:H.text(H.$('sentence'))+' | '+H.text(H.$('line')),tone:H.$('res').getAttribute('data-tone'),tiles:H.tiles(),strip:H.text(H.$('out')),picker:H.$('runpick').children.filter(o=>o.selected||o.attrs.value===lb).map(o=>H.text(o)).join('|')};
   H.click(H.$('cols').querySelector('[data-n="db"]'));await H.flush();r.dbpanel=H.text(H.$('side'));
   H.click(H.$('cols').querySelector('[data-n="gate"]'));await H.flush();r.gatepanel=H.text(H.$('side'));
   H.click(H.doc.querySelector('#tab-history'));await H.settle(10);
   const tr=H.$('hist').querySelectorAll('tr').filter(t=>H.text(t).indexOf(lb)>=0)[0];r.hist=tr?H.text(tr):'';
   out[lb]=r}
 }
 if(F.mode==='playback'){const H=mk({def:F.def});await H.settle(50);H.click(H.$('replaybtn'));await H.settle(10);
  const seen=[];for(let i=0;i<8;i++){H.advance(1200);await H.flush();const t=H.tiles();seen.push({bar:H.text(H.$('sentence')),notes:Object.keys(t).map(k=>k+': '+t[k].aria)})}
  out.seen=seen}
 if(F.mode==='newest'){const rec=[];const H=mk({def:F.def,rec,status:F.busy});await H.settle(50);const s=H.$('runpick');
  s.value=F.newest;s.fire('change');await H.settle(10);out.paths=rec.filter(p=>p.indexOf('/api/progress')===0);out.picker=s.value}
 console.log(JSON.stringify(Object.assign(out,{errors:H0err()})));
 function H0err(){return 0}
})().catch(e=>console.log(JSON.stringify({crash:String(e&&e.stack||e)})));
"""


def page_data(env):
    status = call(env, "GET", "/api/status")[1]
    return {"html": P.PAGE.replace("__TOKEN__", "tok").replace("__STAGES__", P.STAGE_DEFS), "stages": json.loads(P.STAGE_DEFS),
            "history": call(env, "GET", "/api/history")[1], "status": dict(status, lock=None, active_label=None, child_alive=False)}


def run_node(data, tmp_path):
    p = tmp_path / ("fx%d.json" % len(os.listdir(tmp_path)))
    json.dump(data, open(p, "w"))
    r = subprocess.run(["node", "-e", SCRIPT, "x", STUB, str(p)], capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert "crash" not in o, o["crash"]
    return o


@NODE
def test_n1_mid_playback_future_steps_wait_they_are_not_left_out(env, tmp_path):
    lb = full_run_with_failed_attempts(env, "u_pb")
    data = dict(page_data(env), mode="playback", def_=lb, progress={lb: prog(env, lb)}, **{"def": lb})
    o = run_node(data, tmp_path)
    mid = o["seen"][2]
    notes = {n.split(": ", 1)[0]: n.lower() for n in mid["notes"]}
    assert "not in this run" not in notes["pr"] and "waiting" in notes["pr"] and "not in this run" not in notes["export"]


@NODE
def test_n3_the_newest_run_opens_while_an_older_one_is_active(env, tmp_path):
    st = done_stages()
    fp(st, A, A)
    st["audit"]["status"] = "running"
    make_update(env.cfg, "u_old_active", opts={"no_write": False}, stages=st)
    make_update(env.cfg, "u_newest", opts={"no_write": False}, stages=done_stages())
    s = json.load(open(os.path.join(env.cfg["runs_dir"], "u_newest", "state.json")))
    s["created"] = "2027-01-01T00:00:00Z"
    json.dump(s, open(os.path.join(env.cfg["runs_dir"], "u_newest", "state.json"), "w"))
    busy = dict(call(env, "GET", "/api/status")[1], lock={"pid": os.getpid(), "label": "u_old_active", "cmd": "x", "started": "2026-12-12T00:00:00Z"}, active_label="u_old_active", child_alive=True)
    rows = [r["label"] for r in call(env, "GET", "/api/history")[1]["rows"] if r["kind"] == "update"]
    assert rows[0] == "u_newest"
    data = dict(page_data(env), mode="newest", busy=busy, newest="u_newest", progress={"u_old_active": prog(env, "u_old_active"), "u_newest": prog(env, "u_newest")}, **{"def": "u_old_active"})
    o = run_node(data, tmp_path)
    assert any("label=u_newest" in p for p in o["paths"][-1:]), o["paths"]      # the chosen label is always sent
    assert o["picker"] == "u_newest"


# ---------------------------------------------------------------- one table, twelve shapes
def shapes(env):
    out = {}

    def add(key, label, **kw):
        out[key] = label
        return label

    def basic(label, mutate=None, opts=None, halt=None, writes=None):
        st = done_stages()
        fp(st, A, A)
        if mutate:
            mutate(st)
        make_update(env.cfg, label, opts=opts or {"no_write": False}, stages=st, halt=halt)
        for sub, rec in (writes or {}).items():
            run_json(env, label + "_" + sub, **rec)
        return label

    ok_write = {"specs": {"write": {"sha1_before": A, "sha1_after": B, "backup": "/x/b.db", "integrity_check": "ok", "prod_equals_staging": True, "rows": 3}}}

    def moved(st):
        fp(st, B, B)
        st["preflight"]["kb_sha1_before"] = st["preflight"]["kb_sha1_after"] = A
        st["specs"]["kb_sha1_before"], st["specs"]["kb_sha1_after"] = A, B
        st["specs"]["data"] = {"wrote": True, "filled": 5, "changed": 0, "new_models": 2}
        st["audit"]["data"] = {"overall": {"n": 10, "match": 10, "mismatch": 0}}
    add("finished_ok", basic("s_ok", moved, writes=ok_write))
    add("look_only", basic("s_look", lambda st: st["specs"].update(data={"wrote": False, "filled": 107, "changed": 0, "new_models": 4}), opts={"no_write": True, "quick": True}))
    add("wrote_then_look", basic("s_wtl", moved, opts={"no_write": True}, writes=ok_write))
    add("failed_changed", full_run_with_failed_attempts(env, "s_fc"))
    add("failed_unchanged", full_run_with_failed_attempts(env, "s_fu", same_sha=True))

    def unknown(st):
        st["reviews"]["status"] = "running"
        st["reviews"].pop("kb_sha1_after")
        for n in ("text", "saved", "audit", "export", "checks", "pages", "pr", "images", "summary"):
            st[n]["status"] = "pending"
    add("failed_unknown", basic("s_fk", unknown, writes={"specs": {"stopped": "write stopped: boom"}}))
    add("unreadable", basic("s_un"))
    os.makedirs(os.path.join(env.cfg["runs_dir"], "s_un_specs"), exist_ok=True)
    open(os.path.join(env.cfg["runs_dir"], "s_un_specs", "run.json"), "w").write("{bad")

    def dead(st):
        st["images"]["status"] = "running"
        st["summary"]["status"] = "pending"
    add("dead", basic("s_dead", dead))

    def dead_resume(st):
        dead(st)
        st["images"]["kb_sha1_before"], st["images"]["kb_sha1_after"] = A, B       # stale, left from before the resume
    add("dead_after_resume", basic("s_dr", dead_resume))

    def stopped(st):
        for n in ("audit", "export", "checks", "pages", "pr", "images", "summary"):
            st[n]["status"] = "pending"
    add("stopped", basic("s_stop", stopped, halt={"stage": "audit", "kind": "stopped_by_owner", "why": "x", "resume": "x"}))
    add("limit", basic("s_lim", stopped, halt={"stage": "audit", "kind": "stopped_on_limit", "why": "x", "resume": "x"}))
    add("equal_fingerprints", basic("s_eq"))

    def outside(st):
        st["reviews"]["kb_sha1_before"] = st["reviews"]["kb_sha1_after"] = B
    add("outside_change", basic("s_out", outside))
    return out


@NODE
def test_every_view_agrees_with_the_verdict_for_twelve_shapes(env, tmp_path):
    labels = shapes(env)
    progress = {lb: prog(env, lb) for lb in labels.values()}
    data = dict(page_data(env), mode="table", labels=list(labels.values()), progress=progress, **{"def": labels["finished_ok"]})
    o = run_node(data, tmp_path)
    for key, lb in labels.items():
        v, r = progress[lb]["verdict"], o[lb]
        views = {"bar": r["bar"], "gate": r["tiles"]["gate"]["aria"], "db": r["tiles"]["db"]["aria"], "dbpanel": r["dbpanel"], "gatepanel": r["gatepanel"],
                 "strip": r["strip"], "picker": r["picker"], "hist": r["hist"]}
        low = {k: x.lower() for k, x in views.items()}
        where = "%s: %s" % (key, json.dumps(views))
        if v["nothing_saved"] != "none":
            for k in ("bar", "dbpanel", "strip", "hist"):
                assert "nothing was saved" not in low[k] and "nothing needed saving" not in low[k] and "not added" not in low[k], (k, where)
        if v["db_changed"] is not True:
            for k in ("bar", "db", "dbpanel"):
                assert "database updated" not in low[k] and "db, changed" not in low[k], (k, where)
        if v["db_changed"] is True:
            for k in ("bar", "dbpanel"):
                assert "not changed" not in low[k] and "nothing needed saving" not in low[k], (k, where)
        if v["db_changed"] is None:
            assert "unchanged" not in low["hist"] and "not changed" not in low["db"], where
            assert "(unchanged)" not in low["dbpanel"], where      # F1: a stale fingerprint of a killed step proves nothing
        if v["run"] == "ended":
            assert "ended unexpectedly" in low["bar"] and "ended unexpectedly" in low["picker"] and "ended unexpectedly" in low["hist"], where
            assert r["tone"] == "warn" and "ended unexpectedly" in r["tiles"][v["at"]]["aria"].lower(), where
        if v["saves"] == "error":
            assert r["tone"] in ("warn", "bad") and ("error recorded" in low["gate"] or "save failed" in low["gate"]) and (v["run"] != "finished" or "save error" in low["picker"]), where
        if v["saves"] == "unreadable":
            assert r["tone"] == "warn" and "could not be read" in low["bar"], where
        if not v["look"]:
            assert "look-only run finished" not in low["bar"] and "look only" not in low["picker"], where
        if v["look"]:
            assert "database updated" not in low["bar"], where
        if v["run"] == "finished" and (v["audit"] in ("wrong", "unverified") or v["outside"] or v["saves"] == "unreadable"):
            word = "outside" if v["outside"] else ("could not be read" if v["saves"] == "unreadable" else ("wrong value" if v["audit"] == "wrong" else "check"))
            assert r["tone"] == "warn" and word in low["hist"], where            # History says what the bar says
        if v["run"] in ("stopped", "limit"):
            assert r["tone"] == "warn" and ("stopped" in low["picker"] or "paused" in low["picker"]), where
        if v["outside"]:
            assert "outside" in low["bar"] and "outside" in low["dbpanel"], where
