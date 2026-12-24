"""Amendment 4 of PLAN_KBPIPE_HOLD_REJECTED_2026-12-24: the database says whether an attempt saved. Runner and stages are real;
web pages and verdicts are mocked."""
import json
import os
import sqlite3
from datetime import datetime, timedelta

import pytest

from kbpipe import holds, kb, pipeline, reviews, update, update_stages, write
from kbpipe.tests.test_hold_attempts import STAGES, added, summary, upd, world
from kbpipe.tests.test_hold_memory import holds_file, q, run
from kbpipe.tests.test_hold_release import fails_once, interrupt
from kbpipe.tests.test_reviews import _setup
from kbpipe.tests.test_update import opts

SPECS_AUDIT = [STAGES[0], STAGES[2], STAGES[3]]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Every change-set gets its own second, as real runs (minutes long) do."""
    class Tick(datetime):
        n = 0

        @classmethod
        def now(cls, tz=None):
            Tick.n += 1
            return datetime.now(tz) + timedelta(seconds=Tick.n)
    for mod in (pipeline, reviews):
        monkeypatch.setattr(mod, "datetime", Tick)


def go(cfg, stages=STAGES, **kw):
    state, rc = update.run(cfg, opts(label="u1", **kw), stages=stages, echo=lambda *_: None)
    return state["stages"], rc


def changed(cfg, step):
    """The "What changed" lines of the summary that are about one attempt folder."""
    part = summary(cfg).split("## What changed in the KB")[1].split("\n## ")[0]
    return "\n".join(l for l in part.split("\n") if "u1_%s/" % step in l)


def not_saved(cfg, step):
    line = changed(cfg, step)
    assert "not saved:" in line and "filled" not in line and "cells by accepted source" not in line, line
    return line


def test_a_failed_save_is_said_and_the_resume_is_audited(cfg, kbfile, monkeypatch):
    world(cfg, kbfile, monkeypatch)
    fails_once(monkeypatch, write, "promote", kb.Stop("busy"))
    st, rc = go(cfg)
    assert rc != 0 and "write stopped: busy" in not_saved(cfg, "specs")
    st, rc = go(cfg, resume=True)
    assert rc == 0 and st["audit"]["data"]["cells"] == added(kbfile) > 0
    not_saved(cfg, "specs")
    assert "filled" in changed(cfg, "specs_2")


def test_a_kill_before_the_save_is_said_and_the_resume_is_audited(cfg, kbfile, monkeypatch):
    world(cfg, kbfile, monkeypatch)
    real = write.promote
    monkeypatch.setattr(write, "promote", interrupt)
    with pytest.raises(KeyboardInterrupt):
        go(cfg)
    monkeypatch.setattr(write, "promote", real)
    st, rc = go(cfg, resume=True)
    assert rc == 0 and st["audit"]["data"]["cells"] == added(kbfile) > 0
    assert "killed" in not_saved(cfg, "specs")


def test_rows_another_run_saved_under_the_same_ids_are_not_this_updates(cfg, kbfile, monkeypatch):
    web = world(cfg, kbfile, monkeypatch)
    fails_once(monkeypatch, write, "promote", kb.Stop("busy"))
    go(cfg, SPECS_AUDIT)
    run(cfg, "other")                                     # saves the same values: same row ids, its own change-set time
    assert added(kbfile) > 0
    web.asked[:] = []
    st, rc = go(cfg, SPECS_AUDIT, resume=True)
    assert rc == 0 and st["audit"]["data"]["cells"] == 0, st["audit"]["result"]
    not_saved(cfg, "specs")


@pytest.mark.parametrize("reads_staging", [True, False])
def test_a_look_only_update_counts_the_rows_of_the_database_it_audits(cfg, kbfile, monkeypatch, reads_staging):
    world(cfg, kbfile, monkeypatch)
    if reads_staging:     # pipeline.run does not hand back its staging path today (as before), so hand it over here
        monkeypatch.setattr(update_stages, "_staging", lambda R, ctx: os.path.join(ctx.cfg["runs_dir"], R["run"], "staging.db"))
    st, rc = go(cfg, no_write=True)
    assert rc == 0 and q(kbfile, "v.id") == "no variant"
    assert (st["audit"]["data"]["cells"] > 0) == reads_staging, st["audit"]["result"]
    assert "filled" in changed(cfg, "specs") and "not saved" not in summary(cfg)


def test_specs_and_brochure_attempts_are_both_audited(cfg, kbfile, monkeypatch):
    web = world(cfg, kbfile, monkeypatch)
    web.oem = {"airbags": 6}
    st, rc = go(cfg)
    assert rc == 0 and st["audit"]["data"]["cells"] == added(kbfile) > 0
    conn = kb.ro(kbfile)
    for step in ("specs", "brochures"):
        assert update_stages.audit_mod.saved_pids(os.path.join(cfg["runs_dir"], "u1_" + step), conn), step
        assert "filled" in changed(cfg, step)
    conn.close()
    assert "not saved" not in summary(cfg) and "cannot tell" not in summary(cfg)


@pytest.mark.parametrize("fail", [False, True])
def test_the_review_steps_write_no_evidence_rows_and_say_what_they_know(cfg, tmp_path, monkeypatch, fail):
    db = _setup(monkeypatch, cfg, tmp_path)
    folder = tmp_path / "saved"
    folder.mkdir()
    posts = "".join('<div id="post_message_%d">Post %d: the Nexon service cost is high and the AC failed on my car number %d at the '
                    'service centre.</div>' % (i, i, i) for i in range(22))
    (folder / "a.html").write_text('<!-- saved from url=(0070)https://example.invalid/forum/thread-1-tata-nexon-review.html -->'
                                   '<html><head><title>Tata Nexon ownership review</title></head><body>%s</body></html>' % posts)
    cfg["reviews"] = dict(cfg["reviews"], saved_pages_dir=str(folder))
    before = sqlite3.connect(db).execute("select count(*) from field_provenance").fetchone()[0]
    if fail:
        monkeypatch.setattr(write, "promote", lambda *a: (_ for _ in ()).throw(kb.Stop("busy")))
    stages = [update.Stage("reviews", 4, "r", update_stages.reviews_numbers), update.Stage("saved", 6, "p", update_stages.saved_pages),
              STAGES[2], STAGES[3]]
    st, rc = go(cfg, stages[:1] + stages[2:] if fail else stages)
    assert sqlite3.connect(db).execute("select count(*) from field_provenance").fetchone()[0] == before
    if fail:
        assert "cannot tell whether it was saved: write stopped: busy" in changed(cfg, "reviews")
    else:
        assert rc == 0, st
        for step in ("reviews", "saved"):
            assert "change(s) written" in changed(cfg, step) or "filled" in changed(cfg, step), changed(cfg, step)
        assert "not saved" not in summary(cfg) and "cannot tell" not in summary(cfg)


def test_a_failed_backup_write_is_named_and_does_not_stop_the_save(cfg, kbfile, monkeypatch):
    web = world(cfg, kbfile, monkeypatch)
    web.bad = {"airbags"}
    os.makedirs(holds_file(cfg) + ".bak")                # a folder in the way: only the backup cannot be written
    R = run(cfg, "a")
    assert R["write"] and "holds.json.bak could not be written" in R["holds_warning"] and os.path.isfile(holds_file(cfg))


@pytest.mark.parametrize("bak", [True, False])
def test_the_damaged_message_names_the_backup_only_when_it_exists(cfg, kbfile, monkeypatch, bak):
    world(cfg, kbfile, monkeypatch)
    run(cfg, "a")
    if not bak:
        os.remove(holds_file(cfg) + ".bak")
    with open(holds_file(cfg), "w") as f:
        f.write("{")
    said = run(cfg, "b")["stopped"]
    assert (".bak" in said) == bak and "releases every held and rejected value" in said


def test_a_held_item_of_a_set_aside_attempt_is_pointed_to(cfg, kbfile, monkeypatch):
    web = world(cfg, kbfile, monkeypatch)
    web.bad, web.broken = {"fuel_type"}, {"engine_cc", "power_bhp", "torque_nm", "price_ex_showroom", "airbags", "sunroof",
                                          "cruise_control", "paddle_shifters", "wireless_charging", "heads_up_display",
                                          "drivetrain", "seating_capacity"}
    st, rc = go(cfg)
    kept = [d for d in os.listdir(cfg["runs_dir"]) if d.startswith("u1_specs_stopped_")]
    assert len(kept) == 1
    said = "still waiting from a set-aside attempt in `runs/%s/REVIEW_u1_specs.md`" % kept[0]
    assert said in summary(cfg)
    web.bad, web.broken = set(), set()
    go(cfg, resume=True)
    assert said in summary(cfg)


def test_when_the_kb_cannot_be_read_a_recorded_write_still_counts(cfg, kbfile, monkeypatch):
    world(cfg, kbfile, monkeypatch)
    go(cfg)
    monkeypatch.setattr(kb, "copy_for_read", lambda *a, **k: (_ for _ in ()).throw(kb.Stop("held")))
    ctx = update.Ctx(cfg, os.path.join(cfg["runs_dir"], "u1"), opts(label="u1"), {"label": "u1", "stages": {}, "created": "x"},
                     lambda *_: None, [])
    update_stages.summary(ctx)
    assert "filled" in changed(cfg, "specs") and "cannot tell" not in summary(cfg) and "not saved" not in summary(cfg)
