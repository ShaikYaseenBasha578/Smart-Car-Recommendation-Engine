"""Panel UI v4: the per-stage facts the map shows, the run-wide numbers, replay, and the page files."""
import glob
import json
import os
import re
import shutil
import subprocess

import pytest

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_panel_ui import NAMES, scripts
from kbpipe.tests.test_panel_v3 import run_json

NODE = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
PAGE_DIR = os.path.join(os.path.dirname(P.__file__), "panel_page")


def done_stages(**data):
    st = {n: {"num": i, "title": n, "status": "done", "seconds": 10, "started": "2026-12-11T10:00:00Z", "finished": "2026-12-11T10:01:00Z"} for i, n in enumerate(NAMES, 1)}
    for k, v in data.items():
        st[k]["data"] = v
    return st


# ---------------------------------------------------------------- stage_facts
def test_stage_facts_for_real_shaped_data():
    f = P.stage_facts("specs", {"status": "done", "data": {"new_models": 16, "ops": 9, "review_items": 0, "wrote": True},
                                "result": "2605 blank cell(s) filled, 0 stored value(s) changed, 23244 confirmed"},
                      {"rj": {"stats": {"models_added": 13, "variants_added": 155}, "verify": {"overall": {"n": 468, "match": 467}}}, "models": ["gemini-3.8-flash"]})
    assert f["tile"] == "13 cars added" and ["Blanks filled", "2,605"] in f["facts"] and ["Values checked", "467 of 468 match"] in f["facts"]
    assert len(f["facts"]) <= 4 and "gemini" in f["tools"]
    a = P.stage_facts("audit", {"status": "done", "data": {"by_group": {"x": {"n": 337, "match": 333, "mismatch": 0, "unreachable": 2, "verifier_error": 2}}}})
    assert a["tile"] == "333 of 337 match" and a["counts"] == {"n": 337, "match": 333, "mismatch": 0, "unchecked": 4}
    assert ["Wrong", "0"] in a["facts"] and ["Could not be checked", "4"] in a["facts"]      # a real zero is shown; the unchecked ones are not called wrong


def test_stage_facts_never_invents_a_number():
    for name in NAMES:
        for entry in (None, {}, {"status": "done"}, {"status": "done", "data": "x"}, {"status": "done", "data": {"wrote": "yes", "n": [], "by_group": 4}},
                      {"status": "done", "data": {"new_models": "many", "ops": None}}, {"status": "pending"}, {"status": "running"}, "junk", 7):
            f = P.stage_facts(name, entry, sub_run="junk")
            assert set(f) == {"tile", "facts", "tools", "counts"} and isinstance(f["facts"], list) and len(f["facts"]) <= 4
            assert all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) for y in x) for x in f["facts"])
            assert not any(v in ("0", "NaN", "None", "null") and k in ("New cars found", "Blanks filled") for k, v in f["facts"])
    assert P.stage_facts("specs", {"status": "done", "data": {}})["tile"] in (None, "Done", "Updated")       # nothing known: no number is made up
    assert P.stage_facts("audit", {"status": "done", "data": {}})["counts"] is None


def test_stage_facts_only_a_finished_stage_has_a_tile_and_a_skipped_one_has_no_tools():
    for status in ("pending", "running", "failed", "stopped"):
        f = P.stage_facts("specs", {"status": status, "data": {"new_models": 3}})
        assert f["tile"] is None and f["facts"] == []
    assert P.stage_facts("specs", {"status": "skipped"})["tools"] == []
    assert P.stage_facts("specs", {"status": "pending"}, skipped=True)["tools"] == []
    assert P.stage_facts("specs", {"status": "pending"})["tools"]                           # planned: the default tools are listed


def test_tools_come_from_the_models_used_else_the_defaults():
    assert P.tools_from_models(["gemini-3.5-flash-lite", "openai/gpt-oss-120b"]) == ["gemini", "groq"]
    assert P.tools_from_models([]) == [] and P.tools_from_models(None) == []
    assert P.stage_facts("brochures", {"status": "done", "data": {}}, {"models": ["sonnet"]})["tools"] == ["claude"]


# ---------------------------------------------------------------- /api/progress facts
def test_progress_carries_facts_and_run_numbers(env):
    make_update(env.cfg, "u_f", opts={"no_write": False}, stages=done_stages(specs={"new_models": 3, "wrote": True}))
    d = run_json(env, "u_f_specs", stats={"models_added": 2, "variants_added": 11}, coverage_before={"variants": 1464}, coverage_after={"variants": 1475})
    json.dump({"ops": [{"op": "add_model", "make": "Tata", "model": "Punch"}, {"op": "add_model", "make": "Tata", "model": "Nexon"},
                       {"op": "add_model", "make": "Kia", "model": "Seltos"}, {"op": "add_variant", "make": "Kia", "model": "Seltos"}]},
              open(os.path.join(d, "changeset.json"), "w"))
    r = call(env, "GET", "/api/progress?label=u_f")[1]
    s = {x["name"]: x for x in r["stages"]}
    assert s["specs"]["wrote"] is True and s["specs"]["tile"] and isinstance(s["specs"]["facts"], list) and s["specs"]["tools"]
    assert r["variants"] == {"before": 1464, "after": 1475}
    assert r["cars"]["total"] == 2 and r["cars"]["variants"] == 11     # the stats say 2 models, 11 variants
    assert r["span"]["work_seconds"] == 130 and r["replayable"] is True
    assert set(("cars", "totals", "span", "variants", "replayable")) <= set(r)


def test_progress_leaves_out_what_it_cannot_know(env):
    make_update(env.cfg, "u_n")
    r = call(env, "GET", "/api/progress?label=u_n")[1]
    assert not r.get("cars") and not r.get("variants") and r["replayable"] is False
    assert r["span"].get("work_seconds") in (None, 0) or r["span"]["work_seconds"] == 0
    assert all(x["tile"] is None for x in r["stages"])


def test_cars_added_is_cached_capped_and_contained(env, monkeypatch, tmp_path):
    make_update(env.cfg, "u_c", opts={"no_write": False}, stages=done_stages(specs={"new_models": 1, "wrote": True}))
    d = run_json(env, "u_c_specs", stats={"models_added": 1})
    cs = os.path.join(d, "changeset.json")
    json.dump({"ops": [{"op": "add_model", "make": "MG", "model": "Windsor"}]}, open(cs, "w"))
    r1 = call(env, "GET", "/api/progress?label=u_c")[1]
    assert r1["cars"]["makes"] == [{"make": "MG", "n": 1}]
    # cached by (mtime, size): a second read does not parse the file again
    calls = []
    real = P._read_json
    monkeypatch.setattr(P, "_read_json", lambda p, *a, **k: calls.append(p) or real(p, *a, **k))
    call(env, "GET", "/api/progress?label=u_c")
    assert not [c for c in calls if c.endswith("changeset.json")]
    # over the cap: the total still comes from the stats, the makers are left out
    monkeypatch.setattr(P, "CARS_CAP", 10)
    env.pn._acache.clear()
    r2 = call(env, "GET", "/api/progress?label=u_c")[1]
    assert r2["cars"]["total"] == 1 and r2["cars"]["makes"] == []


def test_a_sub_run_symlinked_outside_runs_dir_is_ignored(env, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    json.dump({"stats": {"models_added": 99}}, open(outside / "run.json", "w"))
    make_update(env.cfg, "u_l", opts={"no_write": False}, stages=done_stages(specs={"new_models": 1, "wrote": True}))
    os.symlink(str(outside), os.path.join(env.cfg["runs_dir"], "u_l_specs"))
    r = call(env, "GET", "/api/progress?label=u_l")[1]
    assert not r.get("cars") or r["cars"]["total"] != 99
    assert env.pn.sub_dir("u_l", "specs") is None


def test_replayable_in_progress_and_history(env):
    make_update(env.cfg, "u_ok", stages=done_stages())
    halted = done_stages()
    halted["pr"]["status"] = "failed"
    make_update(env.cfg, "u_bad", stages=halted)
    make_update(env.cfg, "u_halt", stages=done_stages(), halt={"stage": "pr", "kind": "failed", "why": "x", "resume": "r"})
    few = {n: {"num": i, "title": n, "status": "pending"} for i, n in enumerate(NAMES, 1)}
    for n in NAMES[:3]:
        few[n]["status"] = "done"
    make_update(env.cfg, "u_few", stages=few)
    rows = {r["label"]: r for r in call(env, "GET", "/api/history")[1]["rows"]}
    assert rows["u_ok"]["replayable"] is True
    assert rows["u_bad"]["replayable"] is False and rows["u_halt"]["replayable"] is False and rows["u_few"]["replayable"] is False
    assert rows["u_ok"]["work"] == 130
    assert call(env, "GET", "/api/progress?label=u_ok")[1]["replayable"] is True
    assert call(env, "GET", "/api/progress?label=u_bad")[1]["replayable"] is False


def test_progress_and_history_never_touch_the_kb(env, monkeypatch):
    from kbpipe import kb

    def boom(*a, **k):
        raise AssertionError("the panel must not read the KB for progress or history")
    for n in ("sha1", "check_free"):
        if hasattr(kb, n):
            monkeypatch.setattr(kb, n, boom)
    make_update(env.cfg, "u_k", stages=done_stages())
    assert call(env, "GET", "/api/progress?label=u_k")[0] == 200 and call(env, "GET", "/api/history")[0] == 200


# ---------------------------------------------------------------- replay plan under node
@NODE
def test_replay_plan_numbers():
    pure = next(s for s in scripts() if "function localizeLog" in s)
    probe = pure + r"""
function mk(secs){return secs.map(function(s,i){return s===null?{name:"x"+i,num:i+1,status:"skipped"}:{name:"x"+i,num:i+1,status:"done",seconds:s}})}
var nov=[1.6,4784.5,22.1,72.5,null,null,2007.5,146.4,447.9,3.3,5.5,19.7,0.2];
var p=replayPlan(mk(nov)),q=replayPlan(mk([0.2,0.4,1])),w=replayPlan(mk([1,100000])),z=replayPlan(mk(new Array(40).fill(5000)));
console.log(JSON.stringify({n:p.length,total:replayTotal(p),min:Math.min.apply(null,p.map(function(x){return x.ms})),max:Math.max.apply(null,p.map(function(x){return x.ms})),
  q:q.map(function(x){return x.ms}),wmax:Math.max.apply(null,w.map(function(x){return x.ms})),ztotal:replayTotal(z),skipped:p.some(function(x){return x.name==="x4"||x.name==="x5"}),
  contiguous:p.every(function(x,i){return x.start===(i?p[i-1].end:0)}),end:[replayAt(p,0).i,replayAt(p,replayTotal(p)-1).i,replayAt(p,replayTotal(p)).ended]}));
"""
    o = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout)
    assert o["n"] == 11 and not o["skipped"] and o["contiguous"]                    # the November run: 11 steps ran, 2 were skipped
    assert 50000 <= o["total"] <= 60000 and o["ztotal"] <= 60000                    # about a minute at most, however long the run was
    assert o["q"] == [3000, 3000, 3000] or min(o["q"]) >= 3000 - 1                  # a quick step still shows for 3 s
    assert o["min"] >= 2000 and o["wmax"] <= 9000
    assert o["end"] == [0, 10, True]


@NODE
def test_result_view_never_says_checked_without_proof():
    pure = next(s for s in scripts() if "function localizeLog" in s)
    probe = pure + r"""
function stg(name,status,data){return {name:name,num:1,status:status,data:data||null,seconds:5,facts:[],tools:[],warnings:[],wrote:null}}
var base={label:"l",opts:{no_write:false},halt:null,active:false,gates:{writes:[]},cars:{total:3,makes:[]},totals:{filled:10,changed:0,wrote:true},span:{work_seconds:100,wall_seconds:200,resumes:0},
  summary_info:{pr_url:"https://github.com/x/y/pull/1"},stages:[stg("audit","done",{}),stg("pr","done")]};
base.stages[0].counts=null;
function V(au,ac){return {run:"finished",db_changed:true,saves:"ok",audit:au,audit_counts:ac,nothing_saved:"kept",outside:false,todo:[]}}
function with_(v){var p=JSON.parse(JSON.stringify(base));p.verdict=v;return resultView(p,"finished")}
var a=with_(V("unknown",null)),b=with_(V("wrong",{n:10,match:9,mismatch:1})),z=with_(V("unverified",{n:10,match:0,mismatch:0})),c=with_(V("ok",{n:10,match:10,mismatch:0}));
console.log(JSON.stringify({a:a.sentence,b:b.sentence,bt:b.tone,z:z.sentence,zt:z.tone,c:c.sentence,ct:c.tone}));
"""
    o = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout)
    assert "checked" not in o["a"]                                  # no audit numbers: not called checked
    assert "checked" not in o["b"] and o["bt"] == "warn"            # a mismatch: a warning, not a success
    assert "sample check passed" in o["c"] and "and checked" not in o["c"] and o["ct"] == "ok"
    assert "could not verify any value" in o["z"] and o["zt"] == "warn"      # n>0 but match==0: never a success


# ---------------------------------------------------------------- the page files
def test_page_is_built_from_the_files_with_two_scripts():
    for f in ("page.html", "page.css", "pure.js", "page.js"):
        assert os.path.isfile(os.path.join(PAGE_DIR, f))
    page = P.PAGE
    assert page.count("<script") == 2 and '<script id="pure">' in page
    for marker in ("__CSS__", "__SPRITE__", "__PURE__", "__JS__"):
        assert marker not in page
    assert "__TOKEN__" in page and "__STAGES__" in page             # replaced per request, not at import
    served = P.PAGE.replace("__TOKEN__", "tok").replace("__STAGES__", P.STAGE_DEFS)
    assert "__TOKEN__" not in served and "__STAGES__" not in served


def test_page_has_no_external_resource_no_html_injection_and_no_build_step():
    page = P.PAGE
    assert not re.search(r"""(?:src|href)=["']https?:""", page) and "url(http" not in page and "fetch(\"http" not in page
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert bad not in page
    assert not glob.glob(os.path.join(PAGE_DIR, "package.json")) and not glob.glob(os.path.join(PAGE_DIR, "node_modules"))


def test_every_icon_file_is_used_and_every_reference_resolves():
    files = {os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(PAGE_DIR, "icons", "*", "*.svg"))}
    sprite = set(re.findall(r'<symbol id="i-([\w-]+)"', P.PAGE))
    assert sprite == files and len(sprite) == len(files)
    src = "\n".join(open(os.path.join(PAGE_DIR, f)).read() for f in ("page.html", "page.js", "pure.js"))
    used = set(re.findall(r'#i-([\w-]+)', src))
    # names the scripts pass to ic("name") or put in tables
    used |= {m for m in re.findall(r'ic\("([\w-]+)"', src)}
    used |= {m for m in re.findall(r'"([\w-]+)"', open(os.path.join(PAGE_DIR, "pure.js")).read()) if m in files}
    used |= {m for m in re.findall(r'"([\w-]+)"', open(os.path.join(PAGE_DIR, "page.js")).read()) if m in files}
    assert files <= used, "icon files nothing refers to: %s" % sorted(files - used)
    assert used & set(re.findall(r'#i-([\w-]+)', src)) <= files
    for ref in set(re.findall(r'#i-([\w-]+)', P.PAGE)):
        assert ref in sprite, ref
    assert os.path.isfile(os.path.join(PAGE_DIR, "icons", "README.md"))


def test_brand_icons_are_used_as_their_owners_allow():
    gh = open(os.path.join(PAGE_DIR, "icons", "brand", "github.svg")).read()
    assert "<path" in gh and "fill=" not in gh.replace('fill="currentColor"', "")      # the mark is unmodified; colour comes only from the page
    css = open(os.path.join(PAGE_DIR, "page.css")).read()
    assert "c-ink" in css                                           # GitHub is drawn in plain ink (black or white), never a brand colour
    assert "c-git" not in css


def test_page_css_rules():
    css = open(os.path.join(PAGE_DIR, "page.css")).read()
    assert re.findall(r"[a-z-]*gradient\(", css) == ["radial-gradient("]
    assert set(re.findall(r"font-size:([\d.]+rem)", css)) <= {".8125rem", ".875rem", ".9375rem", "1rem", "1.125rem", "1.3125rem"}
    assert not re.search(r"font-size:\s*\d+px", css) and "@import" not in css and "url(" not in css.replace("url(#", "")
    assert "prefers-color-scheme:dark" in css and "prefers-reduced-motion" in css and "outline:3px" in css


def hex_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def lum(c):
    f = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def ratio(a, b):
    la, lb = lum(hex_rgb(a)), lum(hex_rgb(b))
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_text_colours_meet_aa_in_light_and_dark():
    css = open(os.path.join(PAGE_DIR, "page.css")).read()
    root = css[css.index(":root{"):]
    light = dict(re.findall(r"--([\w-]+):(#[0-9a-fA-F]{3,6})", root[:root.index("}")]))
    dm = css[css.index("prefers-color-scheme:dark"):]
    dark = dict(light)
    dark.update(dict(re.findall(r"--([\w-]+):(#[0-9a-fA-F]{3,6})", dm[:dm.index("}")])))
    for name, tokens in (("light", light), ("dark", dark)):
        for fg, bg in (("ink", "page"), ("ink", "card"), ("ink2", "card"), ("ink2", "page"), ("ink2", "well"), ("btnt", "btn"), ("run", "card"), ("ok", "card"), ("warn", "card"), ("bad", "card"),
                       ("ok", "okbg"), ("warn", "warnbg"), ("bad", "badbg"), ("run", "runbg")):
            assert fg in tokens and bg in tokens, (fg, bg)
            assert ratio(tokens[fg], tokens[bg]) >= 4.5, (name, fg, bg, ratio(tokens[fg], tokens[bg]))
        for fg in ("line2", "gem", "cla", "sql", "pyt", "hyu", "kia", "mah", "suz", "tat"):           # outlines and logos need 3:1
            assert ratio(tokens[fg], tokens["card"]) >= 3.0, (name, fg, ratio(tokens[fg], tokens["card"]))


@NODE
def test_the_replay_guard_blocks_every_request(tmp_path):
    """Source check only: api() refuses while st.replay is set, before the one fetch. That nothing leaves the page during playback is tested
    behaviourally in test_panel_races.py."""
    src = open(os.path.join(PAGE_DIR, "page.js")).read()
    m = re.search(r"function api\(method,path,body\)\{\s*if\(st\.replay\)return Promise\.reject", src)
    assert m, "api() must refuse while st.replay is set, before it reaches fetch"
    assert src.index("fetch(", m.end()) > m.end()
    assert src.count("fetch(") == 1                                  # one door out of the page, and it is behind the guard
