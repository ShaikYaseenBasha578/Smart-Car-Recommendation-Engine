"""Panel page redesign: stage info and markers, number chips, outcome sentences, history folding, ETA, phase parsing, and the
page's pure JavaScript helpers (run under node when it is installed)."""
import json
import os
import re
import shutil
import subprocess
import tempfile

import pytest

from kbpipe import panel as P
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)

NAMES = ["preflight", "specs", "brochures", "reviews", "text", "saved", "audit", "export", "checks", "pages", "pr", "images", "summary"]
# markers checked against the code on 2026-12-11 (see the comments in panel.STAGE_INFO)
MARKERS = {"preflight": [], "specs": ["web", "ai", "kb"], "brochures": ["web", "ai", "kb"], "reviews": ["web", "kb"], "text": ["web", "ai", "kb"],
           "saved": ["ai", "kb"], "audit": ["web", "ai"], "export": [], "checks": [], "pages": [], "pr": ["github"], "images": [], "summary": []}
PHASE = {"find": [1, 2, 3], "enrich": [4, 5, 6], "check": [7, 8], "publish": [9, 10, 11, 12, 13]}


def test_progress_serves_the_stage_info_for_all_13_stages(env):
    make_update(env.cfg, "update_a")
    s, r = call(env, "GET", "/api/progress?label=update_a")
    assert s == 200 and [x["name"] for x in r["stages"]] == NAMES
    for x in r["stages"]:
        assert x["markers"] == MARKERS[x["name"]] and x["short"] and x["desc"] and x["phase"] in PHASE and x["chips"] == [] and x["warnings"] == []
        assert x["num"] in PHASE[x["phase"]]
    assert [p["id"] for p in r["phases"]] == ["find", "enrich", "check", "publish"] and set(r["stage_info"]) == set(NAMES)
    assert r["stage_info"]["pr"]["markers"] == ["github"] and r["stage_info"]["specs"]["short"] == "New cars and specs"


def test_the_map_has_its_stage_info_even_before_any_update(env):
    s, r = call(env, "GET", "/api/progress")
    assert s == 200 and r["label"] is None and set(r["stage_info"]) == set(NAMES) and len(r["phases"]) == 4


# ---------------------------------------------------------------- chips
def texts(name, data):
    return [c["text"] for c in P.stage_chips(name, data)]


def test_chips_from_real_shaped_data():
    assert texts("specs", {"run": "r", "ops": 44, "wrote": True, "new_models": 4, "review_items": 12, "filled": 41, "changed": 0, "variants_added": 3}) == [
        "4 new models", "41 empty values filled", "0 values changed", "3 variants added", "12 values need your review"]
    assert texts("specs", {"new_models": 1, "filled": 1, "wrote": True}) == ["1 new model", "1 empty value filled"]
    assert texts("specs", {"new_models": 4, "filled": 41, "changed": 0, "variants_added": 3, "wrote": False}) == [
        "4 new models", "41 empty values can be filled", "0 values to change", "3 variants to add"]
    assert texts("brochures", {"models": ["A", "B"], "cells_kept": 30, "ops": 5, "wrote": True, "filled": 20, "changed": 1}) == [
        "2 models read", "30 cells read", "20 empty values filled", "1 value changed"]
    assert texts("reviews", {"models": 108, "ops": 30, "wrote": False, "numbers_check": {"autocar": {"ok": 9, "checked": 10}, "carwale": {"ok": 5, "checked": 5}}}) == [
        "108 models read", "30 changes staged", "14 of 15 numbers agree"]
    assert texts("text", {"models": 3, "ops": 1, "wrote": True, "text": {"carwale": {"verified": 20, "ok": 18}}}) == ["3 models read", "1 change written", "18 of 20 claims supported"]
    assert texts("saved", {"new_files": 2}) == ["2 saved pages read"]
    assert texts("audit", {"cells": 337, "overall": {"accuracy": 0.9745, "mismatch": 2}}) == ["337 cells audited", "97.5% agree", "2 mismatches"]
    assert texts("export", {"changed_files": ["a", "b"]}) == ["2 files differ from the app"]
    assert texts("checks", {"tests": "812 passed", "golden_regenerated": [], "eval_after": {"zero_violations": 0.98}}) == ["tests: 812 passed", "0.98 queries with no violations"]
    assert texts("pr", {"url": "https://github.com/x/y/pull/71"}) == ["pull request #71 opened"]
    assert texts("images", {"models": 5, "need_human": ["a", "b"], "no_brochure": ["c"]}) == ["2 models with photo candidates", "1 without a brochure"]
    assert texts("preflight", {"disk_free_gb": 95.2, "backup": "x.db"}) == ["95.2 GB free", "backup written"]


@pytest.mark.parametrize("name", NAMES)
def test_chips_with_missing_or_bad_data_give_nothing_and_never_raise(name):
    for bad in (None, {}, [], "x", 7, {"models": "many", "overall": 3, "numbers_check": 5, "text": [1], "changed_files": 4, "cells": None, "url": 3}):
        assert isinstance(P.stage_chips(name, bad), list)
    assert P.stage_chips(name, None) == [] and P.stage_chips(name, {}) == []


def test_progress_chips_come_from_data():
    stages = {n: {"num": i, "title": n, "status": "done"} for i, n in enumerate(NAMES, 1)}
    stages["specs"].update(data={"new_models": 4, "filled": 41, "changed": 0, "variants_added": 3, "ops": 44, "wrote": True},
                           kb_sha1_before="a" * 40, kb_sha1_after="a" * 40, result="a long sentence 99 unparsed")
    stages["saved"].update(data={"new_files": 1}, kb_sha1_before="a" * 40, kb_sha1_after="b" * 40, warnings=["a warning", 3])
    d = P.summarize_update({"opts": {"no_write": False}, "stages": stages, "kb_sha1_start": "a" * 40})
    st2 = dict(stages)
    st2["specs"] = dict(stages["specs"], data=dict(stages["specs"]["data"], wrote=False))
    assert [c["text"] for c in P.summarize_update({"opts": {"no_write": True}, "stages": st2, "kb_sha1_start": "a" * 40})["totals"]] == [
        "4 new models", "41 empty values can be filled", "3 variants to add"]
    assert d["totals"] == [{"key": "new_models", "n": 4, "text": "4 new models"}, {"key": "filled", "n": 41, "text": "41 empty values filled"},
                           {"key": "variants_added", "n": 3, "text": "3 variants added"}]


def test_progress_includes_every_chip_and_warnings(env):
    stages = {n: {"num": i, "title": n, "status": "done"} for i, n in enumerate(NAMES, 1)}
    stages["specs"].update(data={"new_models": 4, "filled": 41, "changed": 0, "variants_added": 3, "wrote": True}, kb_sha1_before="a" * 40, kb_sha1_after="a" * 40)
    stages["saved"].update(warnings=["w1", 3])
    make_update(env.cfg, "update_c", stages=stages)
    r = call(env, "GET", "/api/progress?label=update_c")[1]
    by = {x["name"]: x for x in r["stages"]}
    assert [c["text"] for c in by["specs"]["chips"]] == ["4 new models", "41 empty values filled", "0 values changed", "3 variants added"]
    assert by["saved"]["warnings"] == ["w1"] and by["pr"]["chips"] == []


# ---------------------------------------------------------------- outcome sentences
def upd(opts, status, halt=None, data=None, start="a" * 40, after=None):
    stages = {n: {"num": i, "title": n, "status": status.get(n, "pending"), "data": (data or {}).get(n)} for i, n in enumerate(NAMES, 1)}
    if after:
        stages["specs"].update(kb_sha1_after=after)
    return {"opts": opts, "halt": halt, "stages": stages, "kb_sha1_start": start}


def test_outcome_sentences():
    s = P.summarize_update(upd({"no_write": True}, {"preflight": "done", "specs": "stopped"}, {"stage": "specs", "kind": "stopped_by_owner"}, after="a" * 40))
    assert s["outcome"] == "Look only · stopped by you during stage 2 · knowledge base unchanged" and s["tone"] == "warn" and s["kb_unchanged"]
    s = P.summarize_update(upd({"no_write": True}, {"preflight": "done"}, {"stage": "specs", "kind": "stopped_by_owner"}))
    assert s["outcome"].startswith("Look only · stopped by you before stage 2")
    done = {n: "done" for n in NAMES}
    s = P.summarize_update(upd({"no_write": False}, done, None, {"specs": {"ops": 41, "wrote": True}, "pr": {"url": "https://github.com/x/y/pull/71"}}, after="b" * 40))
    assert s["outcome"] == "Finished · wrote 41 changes · pull request #71" and s["tone"] == "ok" and s["pr_url"].endswith("/71")
    s = P.summarize_update(upd({"no_write": False}, {"preflight": "done", "specs": "failed"}, {"stage": "specs", "kind": "failed", "why": "x"}))
    assert s["outcome"].startswith("Failed at stage 2") and s["tone"] == "bad"
    s = P.summarize_update(upd({"no_write": True}, {"preflight": "done", "specs": "running"}))
    assert s["outcome"].startswith("Look only · running") and s["tone"] == "run"


# ---------------------------------------------------------------- history
def sub_run(env, name):
    os.makedirs(os.path.join(env.cfg["runs_dir"], name))
    json.dump({"started": "2026-12-05T00:00:00Z", "sha1_before": "b" * 40, "write": None, "stopped": None}, open(os.path.join(env.cfg["runs_dir"], name, "run.json"), "w"))


def test_history_folds_sub_runs_into_their_update_and_lists_orphans(env):
    make_update(env.cfg, "update_2026-12-05")
    sub_run(env, "update_2026-12-05_specs")
    sub_run(env, "update_2026-12-05_reviews")
    sub_run(env, "update_gone_audit_2")          # its update folder is gone
    sub_run(env, "run_plain")
    rows = {r["label"]: r for r in call(env, "GET", "/api/history")[1]["rows"]}
    assert set(rows) == {"update_2026-12-05", "update_gone_audit_2", "run_plain"}
    u = rows["update_2026-12-05"]
    assert sorted(u["sub_runs"]) == ["update_2026-12-05_reviews", "update_2026-12-05_specs"] and u["outcome"] and u["mode_word"] == "Look only"
    assert rows["update_gone_audit_2"]["sub_run"] is True and rows["update_gone_audit_2"]["mode_word"] == "Sub-run"
    assert rows["run_plain"]["sub_run"] is False


# ---------------------------------------------------------------- ETA and the log phase
def test_eta_is_hidden_until_there_is_something_to_go_on():
    assert P.eta_seconds(2, 100, 600) is None          # fewer than 3 items
    assert P.eta_seconds(5, 100, 59) is None           # under 60 s
    assert P.eta_seconds(5, 5, 600) is None and P.eta_seconds(None, 10, 600) is None and P.eta_seconds(5, None, 600) is None
    assert P.eta_seconds(5, 108, 1500) == 30900       # 300 s a model, 103 left = 30900 s
    assert P.eta_seconds(3, 4, 61) == 60               # never rounds to nothing
    assert P.eta_seconds(10, 20, 125) % 60 == 0


def test_parse_inner_sees_the_verify_and_gate_phases_and_reviews_models(tmp_path):
    log = tmp_path / "run.log"
    base = '12:00:01 [discover] {"EXISTING": 30, "NEW_MODEL": 3}\n12:00:10 [extract] Tata Nexon: 40 versions, 38 linked\n'
    log.write_text(base + "12:00:20 [verify] 25 of 33 cells checked\n")
    r = P.parse_inner(str(log), "specs")
    assert r["phase"] == "verify" and (r["vdone"], r["vtotal"]) == (25, 33) and r["total"] == 33 and r["done"] == 1
    log.write_text(base + '12:00:20 [verify] 25 of 33 cells checked\n12:00:30 [verify] batch 1: {"n": 1}\n')
    assert P.parse_inner(str(log), "specs")["phase"] == "models"
    log.write_text(base + "12:01:00 [gates] staging passed: {}\n")
    assert P.parse_inner(str(log), "specs")["phase"] == "gates"
    log.write_text("12:00:00 [model] Tata Nexon\n12:00:30 [carwale] x\n12:01:00 [model] Tata Punch\n")
    r = P.parse_inner(str(log), "reviews")
    assert r["done"] == 2 and r["current"] == "Tata Punch" and r["phase"] == "models" and "total" not in r
    log.write_text("12:00:00 [model] 11 of 105 \u00b7 Tata Nexon\n12:01:00 [model] 12 of 105 \u00b7 MG Comet EV\n")
    r = P.parse_inner(str(log), "reviews")
    assert (r["done"], r["total"], r["current"]) == (12, 105, "MG Comet EV")
    assert P.parse_inner(str(tmp_path / "none.log"), "specs") == {}


def test_progress_inner_carries_phase_scope_and_eta(env):
    stages = {n: {"num": i, "title": n, "status": "pending"} for i, n in enumerate(NAMES, 1)}
    stages["specs"].update(status="running", started="2020-01-01T00:00:00Z")
    make_update(env.cfg, "update_e", opts={"no_write": True}, stages=stages)
    sub = os.path.join(env.cfg["runs_dir"], "update_e_specs")
    os.makedirs(sub)
    open(os.path.join(sub, "run.log"), "w").write('12:00:01 [discover] {"EXISTING": 100, "NEW_MODEL": 8}\n' + "".join(
        "12:00:%02d [extract] M%d: 3 versions, 1 linked\n" % (i, i) for i in range(5)))
    i = call(env, "GET", "/api/progress?label=update_e")[1]["inner"]
    assert i["stop_scope"] == "model" and i["done"] == 5 and i["total"] == 108 and i["eta_seconds"] and i["eta_seconds"] % 60 == 0 and i["phase"] == "models"


# ---------------------------------------------------------------- the page
def scripts():
    return re.findall(r"<script[^>]*>(.*?)</script>", P.PAGE, re.S)


def test_page_structure_and_texts():
    page = P.PAGE
    assert page.count("<script") == 2 and "<script src" not in page and "<link" not in page and "@import" not in page and "cdn" not in page.lower()
    assert "Writes the knowledge base" in page and "Look only \u00b7 nothing is written" in page
    assert 'id="rawlines"' in page and "Show raw lines" in page and 'id="rail"' in page and 'id="runcard"' in page and 'id="sentence"' in page
    assert 'id="now"' not in page and 'id="result"' not in page and 'id="map"' not in page          # the old Now card, result card and map are gone
    assert "Knowledge base: free" in page and "in use by run " in page and "busy (another program)" in page and "fingerprint" in page
    for line in ("Reads the sites; writes nothing; uses free AI quotas.", "Writes the KB and opens a PR; free AI quotas only.",
                 "Writes the KB and opens a PR; also uses Claude (Sonnet, Opus)."):
        assert line in page
    how = re.search(r'<dialog id="how".*?</dialog>', page, re.S).group(0)
    body = re.sub(r"<[^>]+>", " ", how[how.index("</h2>"):])
    assert len(re.findall(r"[A-Za-z']+", body)) < 180 and how.count("<p>") == 4
    assert "prefers-reduced-motion:reduce" in page and "@keyframes pulse" in page
    assert "stopped by you" in page and "Stop after this model" in page and "Stopping after the current model." in page and "Stopping when this stage ends" in page


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_page_scripts_are_valid_javascript():
    for src in scripts():
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(src)
        r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        assert r.returncode == 0, r.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_pure_helpers_under_node():
    pure = next(s for s in scripts() if "function localizeLog" in s)
    probe = pure + r"""
var out = {};
var L = localizeLog(["23:59:50 [extract] a", "00:00:10 [extract] b", "[ 2 specs ] runner line", '00:00:20 [discover] {"a": 1}'], "2026-12-12T00:05:00Z");
out.loc = L.map(function(x){return x.text});
out.raw = L[0].raw;
out.bad = localizeLog(["12:00:00 x"], "nonsense")[0].text;
out.json = ['12:00:01 [discover] {"EXISTING": 1}', '12:00:01 [x] [1, 2]', '12:00:01 [extract] Tata Nexon: 40 versions', '[ 2 specs ] runner', '{"k": 1}', 'plain'].map(isJsonLine);
out.vis = visibleLog(['12:00:01 [discover] {"a":1}', '12:00:02 [extract] ok'], false).length + "/" + visibleLog(['12:00:01 [discover] {"a":1}', '12:00:02 [extract] ok'], true).length;
out.eta = [fmtEta(null), fmtEta(30), fmtEta(300), fmtEta(3600), fmtEta(5400 + 600)];
out.now = [
  nowSentence({opts: {no_write: true}, inner: {stage: "specs", done: 5, total: 108, current: "Hyundai Alcazar", phase: "models"}}),
  nowSentence({opts: {}, inner: {stage: "specs", phase: "verify", vdone: 25, vtotal: 33, done: 5, total: 108}}),
  nowSentence({opts: {}, inner: {stage: "specs", phase: "gates"}}),
  nowSentence({opts: {no_write: true}, inner: {stage: "text", phase: "gates"}}),
  nowSentence({opts: {}, inner: {stage: "reviews", done: 3, current: "Tata Punch"}}),
  nowSentence({opts: {}, inner: {stage: "export", elapsed: 95}}),
  nowSentence({opts: {}, inner: null})];
console.log(JSON.stringify(out));
"""
    r = subprocess.run(["node", "-e", probe], capture_output=True, text=True, env=dict(os.environ, TZ="Asia/Kolkata"))
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    # 23:59:50 UTC on 11 Dec is 05:29:50 IST on 12 Dec; 00:00:10 UTC on 12 Dec is 05:30:10 IST
    assert o["loc"][0] == "05:29:50 [extract] a" and o["loc"][1] == "05:30:10 [extract] b" and o["loc"][2] == "[ 2 specs ] runner line"
    assert o["loc"][3] == '05:30:20 [discover] {"a": 1}' and o["raw"] == "23:59:50 [extract] a" and o["bad"] == "12:00:00 x"
    assert o["json"] == [True, True, False, False, True, False] and o["vis"] == "1/2"
    assert o["eta"] == ["", "about 1 min left", "about 5 min left", "about 1 h left", "about 1 h 40 min left"]
    assert o["now"] == ["Reading new cars and specs: model 5 of 108 (Hyundai Alcazar).", "Checking changed numbers with AI: 25 of 33.",
                        "Running the safety gates before writing.", "Running the safety gates on a copy; nothing is written.",
                        "Collecting review scores: model 3 (Tata Punch).",
                        "Exporting to the app (running for 1 min 35 s).", ""]
