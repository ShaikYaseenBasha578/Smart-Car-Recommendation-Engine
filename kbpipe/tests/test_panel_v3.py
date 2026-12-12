"""Panel UI v3: the proof numbers (from run files only), the History summary and grid, the What-changed reader, and page checks."""
import json
import os
import re
import shutil
import subprocess
import tempfile

import pytest

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_panel_ui import NAMES, scripts


def run_json(env, name, **kw):
    d = os.path.join(env.cfg["runs_dir"], name)
    os.makedirs(d, exist_ok=True)
    rj = {"run": name, "started": "2026-12-05T00:00:00Z", "stopped": None, "write": None}
    rj.update(kw)
    json.dump(rj, open(os.path.join(d, "run.json"), "w"))
    return d


# ---------------------------------------------------------------- overview
def test_overview_is_empty_without_any_run_files(env):
    s, r = call(env, "GET", "/api/overview")
    assert s == 200 and r == {}
    assert call(env, "GET", "/api/overview", token=False)[0] == 403


def test_overview_numbers_and_their_sources(env):
    run_json(env, "u1_specs", started="2026-12-01T00:00:00Z", coverage_before={"variants": 1600, "models": 100, "makes": 12})
    run_json(env, "u2_specs", started="2026-12-05T00:00:00Z", coverage_before={"variants": 1619, "models": 105}, coverage_after={"variants": 1622, "models": 106},
             verify={"overall": {"n": 40, "match": 38, "mismatch": 2, "accuracy": 0.95}}, write={"sha1_before": "a" * 40, "sha1_after": "b" * 40})
    run_json(env, "u3_specs", started="2026-12-09T00:00:00Z", coverage_before={"variants": 1622}, verify={"overall": {"n": 0, "match": 0}})
    stages = {n: {"num": i, "title": n, "status": "done", "finished": "2026-12-09T01:00:00Z"} for i, n in enumerate(NAMES, 1)}
    make_update(env.cfg, "u3", opts={"no_write": True}, stages=stages)
    o = call(env, "GET", "/api/overview")[1]
    assert o["variants"]["n"] == 1622 and o["variants"]["run"] == "u3_specs" and o["variants"]["which"] == "before" and o["variants"]["at"] == "2026-12-09T00:00:00Z"
    assert o["agreement"]["n"] == 40 and o["agreement"]["match"] == 38 and o["agreement"]["pct"] == 95.0 and o["agreement"]["run"] == "u2_specs"   # the run with n > 0
    assert o["last_refresh"] == {"label": "u3", "at": "2026-12-09T01:00:00Z", "mode": "look"}
    assert o["writes"] == {"writes": 1, "verified": 1, "failed": 0, "unknown": 0, "runs": 1}


def test_overview_omits_what_it_cannot_know_and_never_returns_zero_by_default(env):
    run_json(env, "x_specs", coverage_before={"models": 105}, verify={"overall": {"n": 0}})        # no variants field, no checked numbers
    make_update(env.cfg, "u_open")                                                                  # pending stages: not a finished update
    o = call(env, "GET", "/api/overview")[1]
    assert "variants" not in o and "agreement" not in o and "last_refresh" not in o
    assert o["writes"]["writes"] == 0 and o["writes"]["runs"] == 1


def test_a_failed_write_is_counted_from_write_stopped(env):
    run_json(env, "w1_specs", stopped="write stopped: the KB changed during backup")
    run_json(env, "w2_specs", write={"sha1_before": "a" * 40, "sha1_after": None})
    run_json(env, "w3_specs", stopped="gates failed on staging; nothing was merged (x)")           # nothing was attempted
    w = call(env, "GET", "/api/overview")[1]["writes"]
    assert w["failed"] == 1 and w["writes"] == 1 and w["verified"] == 0


def test_the_panel_never_opens_the_kb():
    src = open(P.__file__).read()
    assert "sqlite3" not in src and ".connect(" not in src and "kb.ro(" not in src and "kb.open" not in src


# ---------------------------------------------------------------- history
def test_history_summary_and_grid(env):
    done = {n: {"num": i, "title": n, "status": "done", "seconds": 1, "started": "2026-12-11T10:00:00Z", "finished": "2026-12-11T10:01:00Z"} for i, n in enumerate(NAMES, 1)}
    done["brochures"]["status"] = "skipped"
    done["specs"]["data"] = {"wrote": True, "ops": 3}
    make_update(env.cfg, "u_w", opts={"no_write": False}, stages=done)
    stopped = {n: {"num": i, "title": n, "status": "pending"} for i, n in enumerate(NAMES, 1)}
    stopped["preflight"]["status"] = "done"
    make_update(env.cfg, "u_s", stages=stopped, halt={"stage": "specs", "kind": "stopped_by_owner", "why": "x", "resume": "r"})
    run_json(env, "u_w_specs", write={"sha1_after": "b" * 40}, started="2026-12-05T10:00:00Z")
    run_json(env, "u_s_specs", stopped="write stopped: boom")
    h = call(env, "GET", "/api/history")[1]
    assert h["summary"] == {"runs": 2, "wrote": 1, "failed_writes": 1, "writes": 1, "all_verified": True, "unknown": 0}
    rows = {r["label"]: r for r in h["rows"]}
    assert rows["u_w"]["wrote"] and rows["u_s"]["write_failed"] and rows["u_w"]["duration"] == 60 and rows["u_s"]["duration"] is None
    g = {c["name"]: c["status"] for c in rows["u_w"]["grid"]}
    assert len(rows["u_w"]["grid"]) == 13 and g["brochures"] == "skipped" and g["pr"] == "done"
    assert {c["name"]: c["status"] for c in rows["u_s"]["grid"]}["specs"] == "stopped"


def test_history_has_no_summary_without_updates(env):
    assert call(env, "GET", "/api/history")[1]["summary"] is None


# ---------------------------------------------------------------- what changed
CS = {"run": "r", "ops": [{"op": "add_model", "make": "Honda", "model": "Alpha"}, {"op": "add_variant", "make": "Honda", "model": "Alpha", "name": "Core"},
                          {"op": "cell", "make": "Honda", "model": "Alpha", "variant": "Core", "field": "power_bhp", "value": "162", "expect_old": "None"},
                          {"op": "cell", "make": "Honda", "model": "Alpha", "variant": "Core", "field": "transmission", "value": "Automatic", "expect_old": "Automatic"}] +
       [{"op": "cell", "make": "M", "model": "N", "variant": "v%d" % i, "field": "price", "value": str(i + 1), "expect_old": str(i)} for i in range(6)]}


def test_changes_reads_the_first_five_rows_and_links_the_file(env):
    make_update(env.cfg, "u_c")
    d = os.path.join(env.cfg["runs_dir"], "u_c_specs")
    os.makedirs(d)
    json.dump(CS, open(os.path.join(d, "changeset.json"), "w"))
    ch = call(env, "GET", "/api/progress?label=u_c")[1]["changes"]
    assert len(ch["rows"]) == 5 and ch["total"] == 9                      # the confirming cell (old == new) is not a change
    assert ch["rows"][0] == "New model: Honda Alpha" and ch["rows"][2] == "Honda Alpha Core · power bhp: blank → 162"
    assert call(env, "GET", "/file?path=%s&token=%s" % (ch["file"], env.pn.token))[0] == 200


def test_no_change_file_hides_the_section_and_falls_back_to_the_review_file(env):
    make_update(env.cfg, "u_n")
    assert call(env, "GET", "/api/progress?label=u_n")[1]["changes"] is None
    d = os.path.join(env.cfg["runs_dir"], "u_n_specs")
    os.makedirs(d)
    open(os.path.join(d, "REVIEW_x.md"), "w").write("# Review\n\n## M-1 · FACELIFT · Honda Elevate\ntext\n## M-2 · Thar\n")
    ch = call(env, "GET", "/api/progress?label=u_n")[1]["changes"]
    assert ch["rows"] == [] and ch["decisions"]["total"] == 2 and ch["decisions"]["rows"][0].startswith("M-1")   # decisions are their own list, never counted as changes


def test_changes_path_containment(env, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    json.dump(CS, open(outside / "changeset.json", "w"))
    make_update(env.cfg, "u_l")
    os.symlink(str(outside), os.path.join(env.cfg["runs_dir"], "u_l_specs"))            # a sub-run folder that points outside runs_dir
    assert env.pn.changes("u_l") is None
    for bad in ("..", "../x", "a/b", "", None):
        assert env.pn.changes(bad) is None


# ---------------------------------------------------------------- the 428 names the file
def test_write_confirmation_names_the_db_path_and_the_claude_line_only_for_full(env):
    s, r = call(env, "POST", "/api/start", {"preset": "weekly", "options": {}})
    assert s == 428 and r["db_path"] == env.cfg["prod_db"] and not any("Sonnet" in t for t in r["may_do"]) and not any("--no-pr" in t for t in r["may_do"])
    s, r = call(env, "POST", "/api/start", {"preset": "full", "options": {}})
    assert s == 428 and any("Sonnet" in t for t in r["may_do"]) and env.spawned == []


def test_reviews_chip_says_checked_and_re_read():
    assert [c["text"] for c in P.stage_chips("reviews", {"models": 0, "ops": 0, "wrote": False}, 105)][0] == "105 checked · 0 re-read"
    assert [c["text"] for c in P.stage_chips("reviews", {"models": 3}, None)][0] == "3 models read"
    assert len(P.stage_chips("specs", {"new_models": 4, "filled": 4, "changed": 1, "variants_added": 3, "review_items": 2, "wrote": True})) == 5   # no cap


# ---------------------------------------------------------------- the page
def test_page_roles_and_rules():
    page = P.PAGE
    assert 'role="tablist"' in page and 'role:"progressbar"' in page and 'aria-controls="p-run"' in page and 'aria-controls="p-history"' in page
    assert "ArrowRight" in page and "ArrowLeft" in page and '"Home"' in page and '"End"' in page and "tabIndex=on?0:-1" in page
    assert "innerHTML" not in page and "outerHTML" not in page and "insertAdjacentHTML" not in page
    assert "<link" not in page and "@import" not in page
    css = page[page.index("<style>"):page.index("</style>")]
    assert set(re.findall(r"gradient\(", css)) == {"gradient("} and re.findall(r"[a-z-]*gradient\(", css) == ["radial-gradient("]   # only the map's dotted ground
    assert set(re.findall(r"font-size:([\d.]+rem)", css)) <= {".8125rem", ".875rem", ".9375rem", "1rem", "1.125rem", "1.3125rem"}
    assert not re.search(r"font-size:\d+px", css) and set(re.findall(r"font-weight:(\d+)", css)) <= {"400", "550", "600", "620", "650"}
    assert "text-wrap:balance" in css and "prefers-reduced-motion:no-preference" in css      # motion only when the visitor has not asked for less
    assert "outline:3px" in css                                                       # the focus ring
    assert page.index('id="res"') < page.index('id="map"') < page.index('id="side"') < page.index('id="out"')   # keyboard order: result, map, step, strip


def test_page_write_presets_carry_warnings():
    page = P.PAGE
    assert "Start: writes the database" in page and "Start look-only run" in page
    nv = re.search(r'<p class="risk" id="r-nv">(.*?)</p>', page, re.S)
    assert nv and "Turns off a safety check" in nv.group(1)                        # the verifier warning sits in its own element
    pf = re.search(r'el\("p",\{class:"risk",id:"r-pf"\},\[(.*?)\]\)', page, re.S)
    assert pf and "Turns off the backup step" in pf.group(1)                       # and so does the backup warning
    assert "Writes the database at" in page and 'id="dlg-db"' in page
    assert 'id="w-weekly"' in page and 'id="w-full"' in page and "Quick look" in page and "Weekly refresh" in page and "Full update" in page
    assert "kbpipe.story" not in page and "localStorage" not in page and "Show the story" not in page   # the story is gone


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_new_pure_helpers_under_node():
    pure = next(s for s in scripts() if "function localizeLog" in s)
    probe = pure + r"""
console.log(JSON.stringify({
  skips: [plannedSkips({skip_stages: ["audit,export", "pr"], quick: true}), plannedSkips({no_pr: true}), plannedSkips(null)],
  plain: [plainOutcome("Look only · stopped by you during stage 4"), plainOutcome("Finished · wrote 3 changes")],
  sum: [histSummary({runs: 41, wrote: 5, failed_writes: 0, writes: 5, all_verified: true}), histSummary({runs: 1, wrote: 1, failed_writes: 1, writes: 1, all_verified: false}), histSummary(null)],
  fmt: [fmtInt(1622), fmtDur(6), fmtDur(190)]}));
"""
    o = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout)
    assert o["skips"] == [["audit", "export", "pr", "brochures", "text", "saved"], [], []]
    assert o["plain"] == ["Stopped by you during stage 4", "Finished · wrote 3 changes"]
    assert o["sum"] == ["41 runs · 5 changed the database · 0 saves reported an error · every write verified", "1 run · 1 changed the database · 1 save reported an error", ""]
    assert o["fmt"] == ["1,622", "6 s", "3 min 10 s"]


# ---------------------------------------------------------------- v3.1: the reviewer's and the re-audit's findings
def test_a_failed_write_in_any_stage_is_reported_even_when_another_write_succeeded(env):
    make_update(env.cfg, "u_g")
    run_json(env, "u_g_specs", write={"sha1_before": "a" * 40, "sha1_after": "b" * 40, "backup": "/x/pre.db", "integrity_check": "ok", "prod_equals_staging": True, "rows": 4})
    run_json(env, "u_g_brochures", stopped="write stopped: the KB changed during backup")
    g = call(env, "GET", "/api/progress?label=u_g")[1]["gates"]
    assert len(g["writes"]) == 1 and [(f["stage"], f["message"], f["attempt"]) for f in g["failures"]] == [("brochures", "write stopped: the KB changed during backup", "u_g_brochures")]
    assert g["write_failed"].startswith("Brochures: write stopped") and g["writes"][0]["backup"] == "pre.db"
    page = P.PAGE                      # the client checks the failures before it trusts a write
    assert page.index("F.length){it(\"bad\",\"One transaction\"") < page.index("allSha)it(\"ok\",\"One transaction\"")


def test_unverified_batches_are_counted_and_bad_shapes_do_not_500(env):
    make_update(env.cfg, "u_v")
    run_json(env, "u_v_specs", verify_batches=[{"batch": 1, "overall": {"n": 10, "match": 9, "mismatch": 1}}, {"batch": 2, "error": "quota"}, {"batch": 3}, "junk", 5])
    g = call(env, "GET", "/api/progress?label=u_v")[1]["gates"]
    assert g["verify"] == {"n": 10, "match": 9, "mismatch": 1} and g["unverified_batches"] == 4
    assert "not run: AI quota ran out" in P.PAGE


def test_malformed_run_folders_degrade_instead_of_failing(env):
    run_json(env, "bad1_specs", verify_batches="x", write="y", stage=[1], coverage_before="z", coverage_after=3, started=5, verify=[1])
    run_json(env, "bad2_specs", verify={"overall": {"n": "7", "match": None}}, write={"backup": 3, "rows": "many"}, stopped=7)
    make_update(env.cfg, "bad1", stages={"preflight": 5, "specs": {"num": "two", "status": "done", "warnings": "w", "data": 3}, "pr": {"num": 11}}, opts="x", halt=[1])
    for path in ("/api/overview", "/api/history", "/api/progress?label=bad1", "/api/progress?label=bad1_specs"):
        assert call(env, "GET", path)[0] in (200, 404), (path, call(env, "GET", path))
    os.makedirs(os.path.join(env.cfg["runs_dir"], "bad3"))
    open(os.path.join(env.cfg["runs_dir"], "bad3", "state.json"), "w").write("[1, 2")
    assert call(env, "GET", "/api/overview")[0] == 200 and call(env, "GET", "/api/history")[0] == 200


def test_variant_count_uses_coverage_after_only_when_the_run_wrote(env):
    run_json(env, "a_specs", started="2026-12-08T00:00:00Z", coverage_before={"variants": 1619}, coverage_after={"variants": 1622}, write=None)    # a staging copy
    v = call(env, "GET", "/api/overview")[1]["variants"]
    assert v["n"] == 1619 and v["which"] == "before"
    run_json(env, "b_specs", started="2026-12-09T00:00:00Z", coverage_before={"variants": 1619}, coverage_after={"variants": 1625},
             write={"sha1_before": "a" * 40, "sha1_after": "b" * 40})
    v = call(env, "GET", "/api/overview")[1]["variants"]
    assert v["n"] == 1625 and v["which"] == "after"


def test_changes_cache_and_size_cap(env, monkeypatch):
    make_update(env.cfg, "u_big")
    d = os.path.join(env.cfg["runs_dir"], "u_big_specs")
    os.makedirs(d)
    json.dump(CS, open(os.path.join(d, "changeset.json"), "w"))
    assert env.pn.changes("u_big")["total"] == 9
    assert not any(isinstance(v[1], dict) for v in env.pn._chcache.values())          # only the rows are kept, not the parsed file
    monkeypatch.setattr(P, "READ_CAP", 100)
    env.pn._chcache.clear()
    ch = env.pn.changes("u_big")
    assert ch["too_large"] is True and ch["rows"] == [] and ch["file"].endswith("changeset.json")


def test_history_grid_shows_planned_skips_and_the_dialog_has_no_production_wording(env):
    stages = {n: {"num": i, "title": n, "status": "pending"} for i, n in enumerate(NAMES, 1)}
    stages["preflight"]["status"] = "done"
    make_update(env.cfg, "u_p", opts={"no_write": True, "quick": True, "skip_stages": ["audit,export"]}, stages=stages)
    g = {c["name"]: c["status"] for c in call(env, "GET", "/api/history")[1]["rows"][0]["grid"]}
    assert g["brochures"] == "skipped" and g["audit"] == "skipped" and g["export"] == "skipped" and g["specs"] == "pending"
    r = call(env, "POST", "/api/start", {"preset": "weekly", "options": {}})[1]
    assert not any("production" in t.lower() for t in r["may_do"])
    assert P._plain_result("done. Resume with exactly: `./bin/kbpipe update --resume`") == "done."


def test_page_announces_and_keeps_focus():
    page = P.PAGE
    assert page.count("focusCard()") >= 3 and "Stop requested. Stopping after the current" in page and 'announce(what+". Starting' in page
    assert 'o-max").value=""' in page and "r.focus()" in page                       # the sheet resets to Look only on every open
    assert 'id="why"' in page and 'id="announce"' in page and 'aria-live="polite"' in page


# ---------------------------------------------------------------- v3.2: caps and unreadable records
def test_a_big_run_json_is_still_read_and_an_unreadable_one_is_unknown(env, monkeypatch):
    monkeypatch.setattr(P, "READ_CAP", 50)                       # the cap is for change-sets only
    make_update(env.cfg, "u_k")
    run_json(env, "u_k_specs", write={"sha1_before": "a" * 40, "sha1_after": "b" * 40}, coverage_before={"variants": 1600, "pad": "x" * 500})
    d = os.path.join(env.cfg["runs_dir"], "u_k_brochures")
    os.makedirs(d)
    open(os.path.join(d, "run.json"), "w").write('{"write": {"sha1_af')          # cut off: not valid JSON
    o = call(env, "GET", "/api/overview")[1]
    assert o["writes"]["writes"] == 1 and o["writes"]["unknown"] == 1 and o["variants"]["n"] == 1600
    g = call(env, "GET", "/api/progress?label=u_k")[1]["gates"]
    assert len(g["writes"]) == 1 and g["unreadable"] == ["brochures"]
    assert "could not read run record" in P.PAGE and "unk" in P.PAGE
    assert call(env, "GET", "/api/history")[1]["summary"]["all_verified"] is False


def test_too_large_change_file_is_marked_and_fmtint_never_says_zero_for_unknown():
    page = P.PAGE
    assert "c.too_large" in page and "too large to show" in page
    pure = next(s for s in scripts() if "function localizeLog" in s)
    if shutil.which("node"):
        out = subprocess.run(["node", "-e", pure + "console.log(JSON.stringify([fmtInt(null),fmtInt(undefined),fmtInt(0),fmtInt(1622)]))"], capture_output=True, text=True, check=True).stdout
        assert json.loads(out) == ["—", "—", "0", "1,622"]


def test_wording_and_announce_state():
    assert [c["text"] for c in P.stage_chips("reviews", {"models": 0, "ops": 0})][-1] == "no changes to write"
    assert [c["text"] for c in P.stage_chips("specs", {"review_items": 1})] == ["1 value needs your review"]
    page = P.PAGE
    assert "a forced message never changes what the poll has already said" in page
    assert 'text:"Resume"' in page and "Copy command" in page
