"""Amendment 2 of PLAN_KBPIPE_HOLD_REJECTED_2026-12-24: one release rule. A held value stays out until the owner approves it
(and the KB holds it), rejects it (for good), a check answers match where there is no item to tick, or the KB already has it.
Runs, stages and apply-review are real; web pages and verdicts are mocked."""
import glob
import json
import os
import random
import shutil

import pytest

from kbpipe import discover, holds, kb, pipeline, plan, review, update, update_stages, verify, write
from kbpipe.tests.test_hold_memory import BASE, Web, decide, flags, holds_file, items, q, run
from kbpipe.tests.test_update import opts


class Site(Web):
    """Web, plus `silent` fields: the AI answers that the source does not state them."""

    def __init__(self, mp, cfg, db):
        self.silent = set()
        super().__init__(mp, cfg, db)

    def check(self, c, *a, **k):
        r = super().check(c)
        return dict(r, verdict="unreachable", answered=True) if c["field_name"] in self.silent else r


STAGES = [update.Stage("specs", 2, "s", update_stages.specs), update.Stage("brochures", 3, "b", update_stages.brochures)]


def upd(cfg, label="u1", stages=STAGES, **kw):
    return update.run(cfg, opts(label=label, **kw), stages=stages, echo=lambda *_: None)


def tick(cfg, folder, what, ids=None):
    """Tick `what` on every check item of a run folder (whatever the folder is called) and apply."""
    md = glob.glob(os.path.join(cfg["runs_dir"], folder, "REVIEW_*.md"))[0]
    with open(md) as f:
        text = f.read()
    for i in ids or [i["id"] for i in items(cfg, folder) if i["ops"]]:
        text = text.replace("- [ ] %s %s" % (what, i), "- [x] %s %s" % (what, i))
    with open(md, "w") as f:
        f.write(text)
    return review.apply(cfg, md, echo=lambda *_: None)


def memory(cfg):
    with open(holds_file(cfg)) as f:
        return json.load(f)["held"]


def folders(cfg, like):
    return sorted(d for d in os.listdir(cfg["runs_dir"]) if d.startswith(like))


def interrupt(*a, **k):
    raise KeyboardInterrupt()


def killed_after_save(cfg, mp, **kw):
    cfg["planted_errors"] = 20
    real = verify.planted
    mp.setattr(verify, "planted", interrupt)
    with pytest.raises(KeyboardInterrupt):
        upd(cfg, **kw)
    mp.setattr(verify, "planted", real)
    cfg["planted_errors"] = 0


def fails_once(mp, obj, name, error):
    real, n = getattr(obj, name), []

    def f(*a, **k):
        n.append(1)
        if len(n) == 1:
            raise error
        return real(*a, **k)
    mp.setattr(obj, name, f)


def stop_after_one_model(cfg, mp):
    cfg["verify_every_models"] = 1
    real = discover.classify
    mp.setattr(discover, "classify", lambda *a: real(*a) + [dict(real(*a)[0], model="Zed", key="zed")])
    calls = []

    def stop():
        calls.append(1)
        return len(calls) == 3          # before model 1, before its batch, then before model 2
    real_stop = update.make_should_stop
    mp.setattr(update, "make_should_stop", lambda *a: stop)
    state, rc = upd(cfg)
    assert state["stages"]["specs"]["status"] == update.STAGE_STOPPED, state["stages"]
    mp.setattr(update, "make_should_stop", real_stop)


# ---------------------------------------------------------------- the invariant
WHAT = {"single": ("airbags", "bad", "v.airbags", 6), "whole": ("fuel_type", "bad", "v.id", None),
        "unchecked": ("airbags", "broken", "v.airbags", 6)}
EVENTS = ["killed_after_save", "memory_write_fails", "kb_save_fails", "owner_stop", "look_only_then_saving", "folder_deleted",
          "resume", "second_update"]


def in_kb(db, col, value):
    got = q(db, col)
    return got != "no variant" and (value is None or got == value)


def has_ticket(cfg, field):
    for p in glob.glob(os.path.join(cfg["runs_dir"], "*", "pending.json")):
        with open(p) as f:
            if any(i["ops"] and field in [c[1] for c in i.get("causes", [])] for i in json.load(f)["items"]):
                return True
    return False


@pytest.mark.parametrize("later", ["match", "silent", "broken"])
@pytest.mark.parametrize("event", EVENTS)
@pytest.mark.parametrize("what", sorted(WHAT))
def test_no_held_value_reaches_the_kb(cfg, kbfile, monkeypatch, what, event, later):
    field, how, col, value = WHAT[what]
    web = Site(monkeypatch, cfg, kbfile)
    setattr(web, how, {field})
    final = dict(label="u1", resume=True)
    if event == "killed_after_save":
        killed_after_save(cfg, monkeypatch)
    elif event == "memory_write_fails":
        fails_once(monkeypatch, holds.Memory, "record", OSError("disk full"))
        upd(cfg)
        assert q(kbfile, "v.id") == "no variant", "nothing may be saved when the memory cannot be written"
    elif event == "kb_save_fails":
        fails_once(monkeypatch, write, "promote", kb.Stop("busy"))
        upd(cfg)
    elif event == "owner_stop":
        stop_after_one_model(cfg, monkeypatch)
    elif event == "look_only_then_saving":
        run(cfg, "a", no_write=True)
        final = dict(label="u1")
    elif event == "folder_deleted":
        run(cfg, "a")
        shutil.rmtree(os.path.join(cfg["runs_dir"], "a"))
        final = dict(label="u1")
    elif event == "resume":
        upd(cfg, stages=STAGES[:1])
    else:
        upd(cfg)
        final = dict(label="u2")
    assert not in_kb(kbfile, col, value), "kept out by the first run"
    ticket = has_ticket(cfg, field)
    web.bad, web.broken, web.silent = set(), {field} if later == "broken" else set(), {field} if later == "silent" else set()
    state, rc = upd(cfg, **final)
    if in_kb(kbfile, col, value):
        # A match releases a value with no tick box. "Not stated" is a working check, so it releases only a group that was
        # never rejected (unchecked). After a failed memory write nothing was saved and nothing is remembered: the resume is
        # a first check of these values, under the ordinary per-group rules.
        first = event == "memory_write_fails"
        assert not ticket and (later == "match" or first or later == "silent" and what == "unchecked"), \
            "ticket=%s after a %s answer" % (ticket, later)


@pytest.mark.parametrize("what", ["single", "whole"])
def test_an_approved_value_reaches_the_kb_and_leaves_the_memory(cfg, kbfile, monkeypatch, what):
    field, how, col, value = WHAT[what]
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {field}
    run(cfg, "a")
    assert tick(cfg, "a", "approve")["write"] and in_kb(kbfile, col, value)
    web.bad = set()
    run(cfg, "b")
    assert memory(cfg) == []


# ---------------------------------------------------------------- one test per finding
def test_a_resume_after_a_saving_run_was_killed_gets_a_new_folder(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad, web.broken = {"airbags"}, {"price_ex_showroom"}
    killed_after_save(cfg, monkeypatch)
    before = {n: open(os.path.join(cfg["runs_dir"], "u1_specs", n)).read() for n in ("pending.json", "REVIEW_u1_specs.md")}
    web.bad, web.broken = {"price_ex_showroom"}, set()
    upd(cfg, stages=STAGES[:1], resume=True)
    assert folders(cfg, "u1_specs") == ["u1_specs", "u1_specs_2"]
    assert before == {n: open(os.path.join(cfg["runs_dir"], "u1_specs", n)).read() for n in before}
    assert tick(cfg, "u1_specs_2", "approve")["write"]           # its R001 is the price
    web.bad = set()
    upd(cfg, resume=True)
    assert q(kbfile, "v.price_ex_showroom") == 664990 and q(kbfile, "v.airbags") is None
    state, _ = update.load_state(os.path.join(cfg["runs_dir"], "u1")), None
    assert state["stages"]["specs"]["run_dir"].endswith("u1_specs_2")
    ctx = update.Ctx(cfg, cfg["runs_dir"], opts(label="u1"), state, lambda *_: None, [])
    assert ctx.attempt_dirs("specs")[-1].endswith("u1_specs_2")


def test_two_emptied_new_models_do_not_crash(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad, web.broken = {"fuel_type"}, {"engine_cc", "power_bhp", "torque_nm"}
    real = web.model_bundle

    def two(*a):
        b = real(*a)
        v = dict(b["versions"][0], name="Other Petrol Manual", cd_name="Other Petrol Manual", cw_id=1)
        for s in ("obs_cw", "obs_cd"):
            v[s] = dict(v[s], raw_name="Other Petrol Manual", url=v[s]["url"] + "1", payload={"k": "2"})
        b["versions"].append(v)
        return b
    monkeypatch.setattr(pipeline.extract, "model_bundle", two)
    cfg["verify_min_completed"] = 0.3
    state, rc = upd(cfg)
    assert rc == 0, state["halt"]


def test_a_failed_memory_write_stops_the_save_and_leaves_no_tick_box(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    fails_once(monkeypatch, holds.Memory, "record", OSError("disk full"))
    state, rc = upd(cfg)
    assert rc != 0 and state["stages"]["specs"]["status"] == update.FAILED and "holds.json" in state["stages"]["specs"]["result"]
    assert q(kbfile, "v.id") == "no variant" and [i for i in items(cfg, "u1_specs") if i["ops"]] == []


@pytest.mark.parametrize("bad", ["airbags", "sunroof"])
def test_a_reject_on_a_run_that_did_not_save_counts(cfg, kbfile, monkeypatch, bad):
    web = Site(monkeypatch, cfg, kbfile)
    value = web.values.pop(bad)
    run(cfg, "first")                                  # the variant exists, so a single rejection has a tick box
    web.values[bad] = value
    web.bad = {bad}
    run(cfg, "a", no_write=True)
    assert tick(cfg, "a", "reject")["rejected"]
    web.bad = set()
    run(cfg, "b")
    assert "OWNER_REJECTED" in flags(cfg, "b")


def test_an_owner_reject_on_a_look_only_whole_variant_counts_and_outlives_the_folder(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"fuel_type"}
    run(cfg, "a", no_write=True)
    assert tick(cfg, "a", "reject")["rejected"]
    web.bad = set()
    run(cfg, "b")
    assert q(kbfile, "v.id") == "no variant"
    shutil.rmtree(os.path.join(cfg["runs_dir"], "a"))
    run(cfg, "c")
    assert q(kbfile, "v.id") == "no variant" and "OWNER_REJECTED" in flags(cfg, "c")


@pytest.mark.parametrize("answer", ["silent", "broken"])
def test_only_a_match_releases_a_rejected_value(cfg, kbfile, monkeypatch, answer):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    run(cfg, "a", no_write=True)
    web.bad = set()
    setattr(web, answer, {"airbags"})
    cfg["verify_min_completed"] = 0.3
    run(cfg, "b")
    assert q(kbfile, "v.airbags") is None and q(kbfile, "v.price_ex_showroom") == 664990 and memory(cfg)
    setattr(web, answer, set())
    run(cfg, "c")
    assert q(kbfile, "v.airbags") == 6 and memory(cfg) == []


@pytest.mark.parametrize("answer", ["bad", "broken"])
def test_cells_picked_only_for_the_memory_do_not_count(cfg, kbfile, monkeypatch, answer):
    web = Site(monkeypatch, cfg, kbfile)
    safety = ("abs", "airbags", "esc", "hill_assist", "rear_camera")
    web.values.update({f: 1 for f in safety if f != "airbags"})
    web.bad = {"hill_assist", "rear_camera"}
    cfg.update(verify_batch_min=100, verify_batch_fraction=1.0)
    run(cfg, "a", no_write=True)
    cfg.update(verify_batch_min=1, verify_batch_fraction=0.0, verify_stop_min_n=1, verify_min_completed=0.9)

    class Last(random.Random):                    # the sample (three per group) never draws the remembered cells itself
        def shuffle(self, rows):
            rows.sort(key=lambda c: (c.get("field_name") in ("hill_assist", "rear_camera"), str(c.get("field_name", c.get("field")))))
    monkeypatch.setattr(pipeline.random, "Random", Last)
    web.bad = set()
    setattr(web, answer, {"hill_assist", "rear_camera"})
    R = run(cfg, "b")
    assert R["write"] and not R["stopped_groups"] and not R.get("unchecked_groups"), R["stopped"]
    assert [q(kbfile, "v." + f) for f in safety] == [1, 6, 1, None, None]


def test_an_item_that_is_gone_is_said_and_a_match_releases_it(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    run(cfg, "a")
    shutil.rmtree(os.path.join(cfg["runs_dir"], "a"))
    web.bad = set()
    R = run(cfg, "b")
    assert "gone" in R["holds_warning"] and q(kbfile, "v.airbags") == 6 and memory(cfg) == []


def test_an_owner_stop_keeps_the_rejections_found_so_far(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    stop_after_one_model(cfg, monkeypatch)
    assert [(e["variant"].split("|")[1], e["field"]) for e in memory(cfg)] == [("Punch", "airbags")]


def test_entries_do_not_linger_once_the_kb_holds_the_value(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"fuel_type"}
    run(cfg, "a", no_write=True)
    assert tick(cfg, "a", "approve")["write"]
    web.bad = set()
    assert [run(cfg, x, full=False)["processed"] for x in "bc"][1] == 0 and memory(cfg) == []


@pytest.mark.parametrize("what", ["approve", "reject"])
def test_a_decision_in_a_folder_renamed_stopped_counts(cfg, kbfile, monkeypatch, what):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad, web.broken = {"fuel_type"}, set(BASE) - {"fuel_type", "transmission"}
    state, rc = upd(cfg)
    kept = folders(cfg, "u1_specs_stopped_")
    assert len(kept) == 1 and q(kbfile, "v.id") == "no variant"
    tick(cfg, kept[0], what)
    web.bad, web.broken = set(), set()
    R = run(cfg, "b")
    assert (q(kbfile, "v.id") == "no variant") == (what == "reject"), R["stopped"]


@pytest.mark.parametrize("damage", ["{not json", '{"held": 5}', '{"held": [{}], "unchecked": []}'])
def test_a_damaged_memory_stops_a_saving_run_and_not_a_look_only_one(cfg, kbfile, monkeypatch, damage):
    Site(monkeypatch, cfg, kbfile)
    os.makedirs(cfg["cache_dir"], exist_ok=True)
    with open(holds_file(cfg), "w") as f:
        f.write(damage)
    state, rc = upd(cfg)
    assert state["stages"]["specs"]["status"] == update.FAILED and holds_file(cfg) in state["stages"]["specs"]["result"]
    assert q(kbfile, "v.id") == "no variant"
    R = run(cfg, "a", no_write=True)
    assert holds_file(cfg) in R["holds_warning"] and R["processed"] == 1
    assert open(holds_file(cfg)).read() == damage


def test_a_missing_memory_is_not_a_warning_on_a_look_only_run(cfg, kbfile, monkeypatch):
    Site(monkeypatch, cfg, kbfile)
    assert not run(cfg, "a", no_write=True).get("holds_warning")


def test_the_summary_and_the_flag_name_what_still_waits(cfg, kbfile, monkeypatch):
    web = Site(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    run(cfg, "a")
    web.bad = set()
    run(cfg, "b")
    iid = items(cfg, "a")[0]["id"]
    assert "run a item %s" % iid in flags(cfg, "b")
    with open(os.path.join(cfg["runs_dir"], "b", "RUN_SUMMARY.md")) as f:
        assert "1 earlier held value(s) still wait for your decision, in: a" in f.read()
