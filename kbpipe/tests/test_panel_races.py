"""The page under the DOM stub: playback, races between answers, a dead run. Data comes from the real server."""
import json
import os
import shutil
import subprocess

import pytest

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_panel_dom import STUB, full_run_with_failed_attempts
from kbpipe.tests.test_panel_v4 import done_stages

NODE = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

SCRIPT = r"""
const fs=require('fs');const {boot}=require(process.argv[2]);const F=JSON.parse(fs.readFileSync(process.argv[3]));
const cl=x=>JSON.parse(JSON.stringify(x));
function mk(o){o=o||{};const H=boot(F.html,{stages:F.stages,now:1796000000000,handler:(path,rec)=>{const u=path.split('?')[0];const ov=o.over&&o.over(path,rec);if(ov)return ov;
  if(rec.method==='POST')return{status:200,body:{label:'n'}};
  if(u==='/api/progress'){const m=/label=([^&]*)/.exec(path);const l=m?decodeURIComponent(m[1]):(o.def||F.a);return F.progress[l]?{status:200,body:cl(F.progress[l])}:{status:404,body:{error:'x'}}}
  if(u==='/api/status')return{status:200,body:F.status};if(u==='/api/history')return{status:200,body:F.history};return{status:200,body:{}}}});return H}
const bar=H=>H.text(H.$('sentence'));
const out={};
(async()=>{
 {const H=mk({def:F.a});await H.settle(50);H.click(H.$('replaybtn'));await H.settle(10);const f0=H.fetches.length;
  out.badge=bar(H);
  for(let i=0;i<220;i++){H.advance(300);await H.flush()}
  out.endBar=bar(H);out.fetchesDuringPlayback=H.fetches.length-f0;out.errors=H.errors.length;
  H.click(H.$('ract').children.filter(x=>H.text(x)==='Exit')[0]);await H.settle(10);out.afterExit=bar(H);
  const f1=H.fetches.length;H.advance(10100);await H.flush();out.pollResumed=H.fetches.length>f1}
 {let fail=false;const H=mk({def:F.a,over:(p)=>fail&&p.startsWith('/api/progress?label')?{status:500,body:{error:'boom'}}:null});await H.settle(50);
  fail=true;H.click(H.$('replaybtn'));await H.settle(10);fail=false;out.failedStartBar=bar(H);out.failedStartErr=H.text(H.$('err'));
  const f=H.fetches.length;H.advance(10100);await H.flush();out.failedStartPolls=H.fetches.length>f;out.failedStartPlayback=H.text(H.$('sentence')).indexOf('Playback')>=0}
 {const H=mk({def:F.a});const si=H.g.setInterval,ci=H.g.clearInterval;const live=new Set();H.g.setInterval=(f,m)=>{const i=si(f,m);live.add(i);return i};H.g.clearInterval=i=>{live.delete(i);ci(i)};
  await H.settle(50);const b=H.$('replaybtn');H.click(b);H.click(b);await H.settle(10);out.dblFetches=H.fetches.filter(f=>/label=/.test(f.path)).length;out.dblIntervals=live.size;
  H.click(H.$('ract').children.filter(x=>H.text(x)==='Exit')[0]);await H.settle(10);out.dblAfterExit=live.size}
 {const newest=F.history.rows.filter(r=>r.kind==='update')[0].label;const H=mk({def:newest});await H.settle(50);const real=H.g.fetch;let held=[];
  H.g.fetch=(p,o)=>p.indexOf('label='+F.b)>=0?new Promise(r=>held.push(()=>r(real(p,o)))):real(p,o);
  const s=H.$('runpick');out.values=s.children.map(o=>o.getAttribute('value'));out.selectedFirst=s.value;
  s.value=F.b;s.fire('change');s.value=F.c;s.fire('change');await H.settle(10);const before=bar(H);held.forEach(f=>f());await H.settle(10);
  out.raceBefore=before;out.raceAfter=bar(H);out.raceSelect=s.value;out.raceHeld=held.length}
 {const H=mk({def:F.dead});await H.settle(50);out.dead=bar(H);out.deadTone=H.$('res').getAttribute('data-tone');out.deadTile=H.tiles().images;
  out.deadActs=H.$('ract').children.map(x=>H.text(x))}
 {const H=mk({def:F.a});await H.settle(50);H.click(H.$('replaybtn'));await H.settle(10);const t=H.$('ract').children[0];t.focus();H.click(t);await H.flush();
  out.focusKept=H.doc.activeElement===H.$('ract').children[0];out.toggled=H.text(H.$('ract').children[0])}
 console.log(JSON.stringify(out));
})().catch(e=>console.log(JSON.stringify({crash:String(e&&e.stack||e)})));
"""


def build(env, tmp_path):
    a = full_run_with_failed_attempts(env, "u_a")
    make_update(env.cfg, "u_b", opts={"no_write": False}, stages=done_stages(), halt=None)
    dead = done_stages()
    dead["images"]["status"] = "running"
    dead["summary"]["status"] = "pending"
    make_update(env.cfg, "u_dead", opts={"no_write": False}, stages=dead)
    c = make_update(env.cfg, "u_c", opts={"no_write": True}, stages=done_stages())
    labels = [a, "u_b", "u_dead", "u_c"]
    prog = {lb: call(env, "GET", "/api/progress?label=" + lb)[1] for lb in labels}
    status = call(env, "GET", "/api/status")[1]
    data = {"html": P.PAGE.replace("__TOKEN__", "tok").replace("__STAGES__", P.STAGE_DEFS), "stages": json.loads(P.STAGE_DEFS), "progress": prog,
            "history": call(env, "GET", "/api/history")[1], "status": dict(status, lock=None, active_label=None, child_alive=False), "a": a, "b": "u_b", "c": "u_c", "dead": "u_dead"}
    p = tmp_path / "fx.json"
    json.dump(data, open(p, "w"))
    return str(p)


@NODE
def test_playback_races_and_dead_run(env, tmp_path):
    fx = build(env, tmp_path)
    r = subprocess.run(["node", "-e", SCRIPT, "x", STUB, fx], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert "crash" not in o, o
    assert o["badge"] and o["fetchesDuringPlayback"] == 0 and o["errors"] == 0           # playback sends nothing
    assert o["pollResumed"] is True
    assert o["failedStartPolls"] is True and o["failedStartPlayback"] is False and o["failedStartErr"]   # a failed start returns to normal and keeps polling
    assert o["dblFetches"] == 1 and o["dblIntervals"] == 1 and o["dblAfterExit"] == 0      # a double click starts one playback, leaks no timer
    assert all(v for v in o["values"]) and o["selectedFirst"] == o["values"][0]             # real labels, the shown run is selected
    assert o["raceHeld"] >= 1 and o["raceAfter"] == o["raceBefore"] and o["raceSelect"] == "u_c"   # a late answer for an earlier pick is dropped
    assert o["dead"].startswith("The run ended unexpectedly during Photos") and o["deadTone"] == "warn"
    assert "Resume" in o["deadActs"] and "ended unexpectedly" in (o["deadTile"]["aria"] or "")
    assert o["focusKept"] is True and o["toggled"] in ("Continue", "Pause")                  # Pause/Continue keep keyboard focus
