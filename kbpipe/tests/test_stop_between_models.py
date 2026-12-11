"""O1: the owner's stop is honoured between models inside the specs, reviews and text stages (never once staging has begun)."""
import glob
import json
import os
import sqlite3

from kbpipe import brochure, discover, extract, kb, pipeline, plan, report, reviews, update, update_stages, write
from kbpipe.tests.test_update import fake_stages, opts
from kbpipe.tests.test_reviews import _setup


def _items(n):
    return [{"kind": "EXISTING", "make": "Tata", "model": "M%d" % i, "key": "m%d" % i, "in_kb": True, "reason": "x"} for i in range(n)]


def _fake_pipeline_world(monkeypatch, n_models, on_model=None, staged=None):
    """Replace the network and planning parts of pipeline.run: n_models fake models, each one calls on_model(i)."""
    monkeypatch.setattr(discover, "listings", lambda cfg, fetcher, log: ({}, []))
    monkeypatch.setattr(discover, "classify", lambda cfg, conn, lst, failed: _items(n_models))
    seen = []

    def bundle(it, cfg, fetcher, log, state):
        seen.append(it["model"])
        if on_model:
            on_model(len(seen))
        return {"problems": [], "versions": [{"fields_cd": {}}], "changed": True, "fingerprint": "f"}
    monkeypatch.setattr(extract, "model_bundle", bundle)
    monkeypatch.setattr(brochure, "enrich", lambda *a, **k: None)
    monkeypatch.setattr(brochure, "confirm_links", lambda *a, **k: None)

    def plan_model(it, b, conn, cfg, P):
        P["ops"].append({"op": "add_model", "make": it["make"], "model": it["model"], "body_type": "SUV", "note": "t"})
    monkeypatch.setattr(plan, "plan_model", plan_model)

    def stage(cfg, cs, run_dir, before, log):
        (staged if staged is not None else []).append(len(cs["ops"]))
        return True, {"staging": before, "before": before, "gates": {}}
    monkeypatch.setattr(write, "stage", stage)
    monkeypatch.setattr(write, "promote", lambda cfg, cs, run_dir, st, log: {"sha1_before": "a" * 40, "sha1_after": "b" * 40, "backup": "b.db", "history_tag": "t", "integrity_check": "ok", "prod_equals_staging": True})
    monkeypatch.setattr(report, "append_changelog", lambda *a, **k: None)
    return seen


def _stop_file(update_dir):
    with open(os.path.join(update_dir, update.STOP_FILE), "w") as f:
        json.dump({"requested": "now"}, f)


def test_pipeline_default_runs_every_model_and_ignores_no_callback(cfg, kbfile, monkeypatch):
    staged = []
    seen = _fake_pipeline_world(monkeypatch, 3, staged=staged)
    cfg["prod_db"] = kbfile
    R = pipeline.run(cfg, no_verify=True, audit="none", label="d1", echo=lambda *_: None)
    assert seen == ["M0", "M1", "M2"] and R["processed"] == 3 and not R.get("stopped_by_owner") and staged == [3]


def test_pipeline_stops_before_the_next_model_and_never_stages(cfg, kbfile, monkeypatch):
    staged = []
    flag = {"stop": False}
    seen = _fake_pipeline_world(monkeypatch, 3, on_model=lambda i: flag.update(stop=(i == 2)), staged=staged)
    cfg["prod_db"] = kbfile
    sha = kb.sha1(kbfile)
    R = pipeline.run(cfg, no_verify=True, audit="none", label="s1", echo=lambda *_: None, should_stop=lambda: flag["stop"])
    assert seen == ["M0", "M1"] and R["stopped_by_owner"] and R["stopped"] == "stopped by you after model 2 of 3"
    assert staged == [] and R["write"] is None and kb.sha1(kbfile) == sha
    assert not os.path.exists(os.path.join(cfg["runs_dir"], "s1", "RUN_SUMMARY.md"))     # so a re-run reuses the folder
    assert json.load(open(os.path.join(cfg["runs_dir"], "s1", "run.json")))["stopped_by_owner"]


def test_a_stop_that_arrives_after_staging_began_does_not_interrupt_the_write(cfg, kbfile, monkeypatch):
    flag, calls = {"stop": False}, []
    staged = []
    _fake_pipeline_world(monkeypatch, 2, staged=staged)
    orig = write.stage

    def stage_then_ask(cfg_, cs, run_dir, before, log):
        flag["stop"] = True            # the owner presses Stop while the gates run
        return orig(cfg_, cs, run_dir, before, log)
    monkeypatch.setattr(write, "stage", stage_then_ask)
    cfg["prod_db"] = kbfile

    def should_stop():
        calls.append(flag["stop"])
        return flag["stop"]
    R = pipeline.run(cfg, no_verify=True, audit="none", label="a1", echo=lambda *_: None, should_stop=should_stop)
    assert R["write"] and R["write"]["sha1_after"] == "b" * 40 and not R.get("stopped_by_owner") and staged == [2]
    assert calls == [False, False]      # asked once per model, never after write.stage began


def _specs_ctx(cfg, update_dir, label="u1"):
    state = {"label": label, "stages": {}, "created": "2026-12-11T00:00:00Z"}
    ctx = update.Ctx(cfg, update_dir, opts(no_write=False, no_verify=True), state, lambda *_: None, [])
    return ctx


def test_update_marks_specs_stopped_consumes_the_request_and_resume_reruns_it(cfg, kbfile, monkeypatch):
    staged = []
    n = {"calls": 0, "arm": True}
    cfg["prod_db"] = kbfile
    cfg["max_new_models_per_run"] = 10
    holder = {}
    _fake_pipeline_world(monkeypatch, 3, on_model=lambda i: (n.update(calls=n["calls"] + 1), _stop_file(holder["dir"]) if n["calls"] == 2 and n["arm"] else None), staged=staged)
    monkeypatch.setattr(update_stages, "_summarise_pipeline", lambda *a: ("", ""))
    calls = []
    stages = fake_stages(calls)
    stages[1] = update.Stage("specs", 2, "Specs", lambda ctx: (holder.setdefault("dir", ctx.update_dir), update_stages.specs(ctx))[1])
    sha = kb.sha1(kbfile)
    state, rc = update.run(cfg, opts(no_verify=True), stages=stages, echo=lambda *_: None, sha_fn=lambda: kb.sha1(kbfile))
    d = os.path.join(cfg["runs_dir"], "u1")
    assert rc == 4 and state["stages"]["specs"]["status"] == update.STAGE_STOPPED == "stopped"
    h = state["halt"]
    assert h == {"stage": "specs", "kind": "stopped_by_owner", "why": "stopped by you after model 2 of 3", "resume": "./bin/kbpipe update --resume --label u1"}
    assert kb.sha1(kbfile) == sha and staged == [] and "brochures" not in calls
    assert not os.path.exists(os.path.join(d, update.STOP_FILE)) and len(glob.glob(os.path.join(d, "stop_request_*.json"))) == 1
    assert state["stages"]["audit"]["status"] == update.PENDING
    kept = glob.glob(os.path.join(cfg["runs_dir"], "u1_specs_stopped_*"))
    assert len(kept) == 1 and os.path.exists(os.path.join(kept[0], "run.json")) and not os.path.exists(os.path.join(cfg["runs_dir"], "u1_specs"))
    # resume: the stage starts again from its first model and finishes
    n["calls"], n["arm"] = 0, False
    state, rc = update.run(cfg, opts(resume=True, no_verify=True), stages=stages, echo=lambda *_: None, sha_fn=lambda: kb.sha1(kbfile))
    assert rc == 0 and state["stages"]["specs"]["status"] == update.DONE and n["calls"] == 3 and staged == [3]
    assert state["halt"] is None
    assert os.path.exists(os.path.join(cfg["runs_dir"], "u1_specs", "RUN_SUMMARY.md")) and len(glob.glob(os.path.join(cfg["runs_dir"], "u1_specs_stopped_*"))) == 1


def _two_model_kb(db):
    c = sqlite3.connect(db)
    c.executescript("""insert into model(id,manufacturer_id,name,body_type) values (2,1,'Punch','SUV');
        insert into generation(id,model_id,name) values (2,2,'Gen 1 (V6 Import)');
        insert into variant(id,model_id,generation_id,powertrain_id,name,full_name,transmission,drivetrain,price_ex_showroom)
        values (3,2,2,1,'Pure','Tata Punch Pure','Manual','FWD',600000);""")
    c.commit()
    c.close()


def test_reviews_stops_between_models_and_writes_nothing(monkeypatch, cfg, tmp_path):
    db = _setup(monkeypatch, cfg, tmp_path)
    _two_model_kb(db)
    sha = kb.sha1(db)

    def forbid(*a, **k):
        raise AssertionError("staged after a stop")
    monkeypatch.setattr(write, "stage", forbid)
    asked = []

    def should_stop():
        asked.append(1)
        return len(asked) >= 2          # fine before the first model, stop before the second
    R = reviews.run(cfg, no_write=False, label="r1", no_text=True, echo=lambda *_: None, should_stop=should_stop)
    assert R["stopped_by_owner"] and R["stopped"] == "stopped by you after model 1 of 2" and R["write"] is None and len(R["not_reached"]) == 1
    assert kb.sha1(db) == sha and not os.path.exists(os.path.join(cfg["runs_dir"], "r1", "RUN_SUMMARY.md"))


def test_reviews_stage_reports_stopped_and_text_stage_too(monkeypatch, cfg, tmp_path):
    db = _setup(monkeypatch, cfg, tmp_path)
    _two_model_kb(db)
    ctx = _specs_ctx(cfg, str(tmp_path))
    ctx.should_stop = lambda: True
    for fn in (update_stages.reviews_numbers, update_stages.reviews_text):
        r = fn(ctx)
        assert r["status"] == update.STAGE_STOPPED and r["why"] == "stopped by you after model 0 of 2"


def test_reviews_write_in_progress_is_not_interrupted_and_default_is_unchanged(monkeypatch, cfg, tmp_path):
    db = _setup(monkeypatch, cfg, tmp_path)
    flag, asked = {"stop": False}, []
    orig = write.stage

    def stage_then_ask(*a, **k):
        flag["stop"] = True
        return orig(*a, **k)
    monkeypatch.setattr(write, "stage", stage_then_ask)

    def should_stop():
        asked.append(flag["stop"])
        return flag["stop"]
    R = reviews.run(cfg, only=["Nexon"], no_write=False, label="w1", verify_all=True, echo=lambda *_: None, should_stop=should_stop)
    assert R["write"] and not R.get("stopped_by_owner") and asked == [False]
    R2 = reviews.run(cfg, only=["Nexon"], no_write=True, label="w2", echo=lambda *_: None)      # should_stop=None: as before
    assert not R2.get("stopped_by_owner")


def test_stale_stop_file_is_not_a_stop():
    import tempfile, time
    with tempfile.TemporaryDirectory() as d:
        s = update.make_should_stop(d, time.time())
        assert s() is False
        json.dump({"requested": "2020-01-01T00:00:00Z"}, open(os.path.join(d, update.STOP_FILE), "w"))
        assert s() is False
        json.dump({"requested": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 5))}, open(os.path.join(d, update.STOP_FILE), "w"))
        assert s() is True


# ---------------------------------------------------------------- a resume cannot skip the verifier gate
def _gate_world(cfg, tmp_path, cached_value, n=6):
    from kbpipe import fields as F
    group = F.GROUPS[0]
    cells = [{"variant_id": "v%d" % i, "field_name": "f", "full_name": "c", "value": 5, "group": group, "cls": "aggregator", "source": "x",
              "source_url": "u", "raw_payload": ""} for i in range(n)]
    vdir = str(tmp_path / "verify")
    os.makedirs(vdir)
    with open(os.path.join(vdir, "results.jsonl"), "w") as f:
        for c in cells:
            row = {"variant_id": c["variant_id"], "field": "f", "group": group, "source_class": "aggregator", "verdict": "mismatch", "batch": "old"}
            if cached_value is not None:
                row["kb_value"] = cached_value
            f.write(json.dumps(row) + "\n")
    cfg.update(verify_batch_min=n, verify_batch_fraction=1.0, verify_stop_min_n=3, verify_bar=0.9)
    return cells, vdir, group


def _batch(cfg, monkeypatch, cells, vdir, checked):
    import random
    P = {"ops": [], "flags": [], "obs": {}}
    R = {"verify_batches": [], "stopped_groups": {}}
    monkeypatch.setattr(pipeline, "_planned_cells", lambda ops, obs, mark: list(cells))

    def fake_check(cell, *a, **k):
        checked.append(cell["variant_id"])
        return {"variant_id": cell["variant_id"], "field": cell["field_name"], "group": cell["group"], "source_class": "aggregator",
                "kb_value": cell["value"], "verdict": "match"}
    monkeypatch.setattr(pipeline.verify, "check_cell", fake_check)
    pipeline._verify_batch(cfg, P, 0, None, {}, vdir, R, random.Random(1), lambda *a: None)
    return R


def test_a_batch_whose_cells_are_all_cached_with_low_accuracy_still_stops_the_group(cfg, tmp_path, monkeypatch):
    cells, vdir, group = _gate_world(cfg, tmp_path, cached_value=5)
    checked = []
    R = _batch(cfg, monkeypatch, cells, vdir, checked)
    assert checked == [] and group in R["stopped_groups"]


def test_a_cached_verdict_for_another_value_or_without_a_value_is_checked_again(cfg, tmp_path, monkeypatch):
    for cached in (7, None):
        d = tmp_path / ("c%s" % cached)
        d.mkdir()
        cells, vdir, group = _gate_world(cfg, d, cached_value=cached)
        checked = []
        R = _batch(cfg, monkeypatch, cells, vdir, checked)
        assert sorted(checked) == sorted(c["variant_id"] for c in cells) and group not in R["stopped_groups"]


def test_summarise_counts_a_rechecked_cell_once_by_its_latest_verdict():
    from kbpipe import verify
    rows = [{"variant_id": 1, "field": "power_bhp", "group": g, "source_class": "aggregator", "verdict": v}
            for g, v in [("engine", "mismatch"), ("engine", "match")]]
    rows.append({"variant_id": 2, "field": "power_bhp", "group": "engine", "source_class": "aggregator", "verdict": "match"})
    out = verify.summarise(rows)
    assert out["overall"]["n"] == 2 and out["overall"]["match"] == 2 and out["overall"]["mismatch"] == 0
