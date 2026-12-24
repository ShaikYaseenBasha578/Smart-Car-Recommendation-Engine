"""Amendment 1 of PLAN_KBPIPE_HOLD_REJECTED_2026-12-24: held means held in every later run and stage; the quote settles only
what it alone can settle. Web pages and verdicts are mocked; staging and writing are real, on a scratch DB."""
import csv
import json
import os
import sqlite3

import pytest

from kbpipe import audit, brochure, discover, extract, kb, llm, pipeline, plan, report, review, update, update_stages, verify
from kbpipe.tests import test_hold_rejected as T
from kbpipe.tests.test_match_verify import backend, cell
from kbpipe.tests.test_update import opts

COMFORT = ("sunroof", "cruise_control", "paddle_shifters", "wireless_charging", "heads_up_display")
BASE = dict({"fuel_type": "Petrol", "transmission": "Manual", "drivetrain": "FWD", "engine_cc": 1199.0, "power_bhp": 87.0,
             "torque_nm": 115.0, "price_ex_showroom": 664990, "airbags": 6.0, "seating_capacity": 5.0}, **{f: 0 for f in COMFORT})
NAME = "Pure Petrol Manual"


def bundle(values):
    def o(site):
        return {"source": site, "raw_name": NAME, "url": "https://%s/p#vid=0" % site, "observed_at": "2026-12-24T00:00:00Z",
                "method": "kbpipe/1 %s_json" % site, "payload": {"k": NAME}}
    return {"problems": [], "changed": True, "fingerprint": json.dumps(values, sort_keys=True), "launched": None,
            "versions": [{"name": NAME, "cw_id": 0, "special": False, "fields_cw": dict(values), "fields_cd": dict(values),
                          "obs_cw": o("carwale"), "obs_cd": o("cardekho"), "link_reason": "x", "strong_hybrid_rule": False,
                          "price_disagrees": None, "cd_name": NAME}]}


class Web:
    """One model (Tata Punch) on the mocked sites. `bad`: fields the AI rejects, `broken`: fields whose check fails."""

    def __init__(self, mp, cfg, db):
        self.values, self.bad, self.broken, self.oem, self.asked = dict(BASE), set(), set(), {}, []
        cfg.update(prod_db=db, planted_errors=0, verify_min_completed=0.5)
        mp.setattr(discover, "listings", lambda *a: ({}, []))
        mp.setattr(discover, "classify", self.classify)
        mp.setattr(extract, "model_bundle", self.model_bundle)
        mp.setattr(brochure, "enrich", self.enrich)
        mp.setattr(brochure, "confirm_links", lambda *a, **k: None)
        mp.setattr(verify, "check_cell", self.check)

    def classify(self, cfg, conn, lst, failed):
        r = conn.execute("select id from model where name='Punch'").fetchone()
        return [{"kind": "EXISTING" if r else "NEW_MODEL", "make": "Tata", "model": "Punch", "key": "punch", "in_kb": bool(r),
                 "kb_model_id": r[0] if r else None, "body_type": "SUV", "reason": "x"}]

    def model_bundle(self, it, cfg, fetcher, log, state):
        b = bundle(self.values)
        b["changed"] = (state.get("Tata/punch") or {}).get("fingerprint") != b["fingerprint"]
        return b

    def enrich(self, it, b, conn, cfg, *a, **k):
        if cfg["brochure"].get("enabled"):
            obs = {"source": "oem", "raw_name": NAME, "url": "https://oem/p.pdf#page=1", "observed_at": "2026-12-24T00:00:00Z",
                   "method": "kbpipe/1 oem", "payload": {"page": 1}}
            b["versions"][0]["brochure"] = [{"field": f, "value": v, "obs": obs} for f, v in self.oem.items()]

    def check(self, c, *a, **k):
        self.asked.append(c["field_name"])
        v = "mismatch" if c["field_name"] in self.bad else "verifier_error" if c["field_name"] in self.broken else "match"
        return {"variant_id": c["variant_id"], "field": c["field_name"], "group": c["group"], "source_class": "aggregator",
                "kb_value": c["value"], "verdict": v, "note": "", "car": c["full_name"], "source_ref": "u", "source_value": "",
                "evidence": "Quoted: otherwise"}


def q(db, col):
    c = sqlite3.connect(db)
    r = c.execute("select %s from variant v join model m on m.id=v.model_id join powertrain p on p.id=v.powertrain_id "
                  "where m.name='Punch'" % col).fetchone()
    c.close()
    return r[0] if r else "no variant"


def run(cfg, label, **kw):
    kw.setdefault("full", True)
    return pipeline.run(cfg, audit="none", label=label, echo=lambda *_: None, **kw)


def items(cfg, label):
    with open(os.path.join(cfg["runs_dir"], label, "pending.json")) as f:
        return [i for i in json.load(f)["items"] if i["kind"] == "CHECK_DISAGREES"]


def flags(cfg, label):
    with open(os.path.join(cfg["runs_dir"], label, "flags.tsv")) as f:
        return f.read()


def decide(cfg, label, what):
    md = os.path.join(cfg["runs_dir"], label, "REVIEW_%s.md" % label)
    with open(md) as f:
        text = f.read()
    for i in items(cfg, label):
        text = text.replace("- [ ] %s %s" % (what, i["id"]), "- [x] %s %s" % (what, i["id"]))
    with open(md, "w") as f:
        f.write(text)
    res = review.apply(cfg, md, echo=lambda *_: None)
    assert res["stopped"] is None, res
    return res


def punch_applied(cfg):
    return pipeline._state(cfg)["Tata/punch"]["applied"]


def two_stages(cfg):
    stages = [update.Stage("specs", 2, "s", update_stages.specs), update.Stage("brochures", 3, "b", update_stages.brochures)]
    state, rc = update.run(cfg, opts(label="u1"), stages=stages, echo=lambda *_: None)
    assert rc == 0, state["halt"]
    return state


# ---------------------------------------------------------------- the brochures stage after the specs stage
def test_brochures_stage_keeps_a_single_held_value_out(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    two_stages(cfg)
    assert q(kbfile, "v.airbags") is None and q(kbfile, "v.price_ex_showroom") == 664990
    assert "HELD_FOR_REVIEW" in flags(cfg, "u1_brochures")


def test_brochures_stage_does_not_create_a_variant_held_whole(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad = {"fuel_type"}
    two_stages(cfg)
    assert q(kbfile, "v.id") == "no variant"
    c = sqlite3.connect(kbfile)
    assert c.execute("select count(*) from model where name='Punch'").fetchone()[0] == 0
    c.close()
    assert [i["field"] for i in items(cfg, "u1_specs")] == ["fuel_type"]
    decide(cfg, "u1_specs", "approve")          # the owner's item still applies
    assert q(kbfile, "v.airbags") == 6


@pytest.mark.parametrize("field,col", [("airbags", "v.airbags"), ("engine_cc", "p.engine_cc")])
def test_brochures_stage_keeps_an_unchecked_group_out_and_leaves_the_model_unapplied(cfg, kbfile, monkeypatch, field, col):
    web = Web(monkeypatch, cfg, kbfile)
    web.broken = {"engine_cc", "power_bhp", "torque_nm", "fuel_type"} if field == "engine_cc" else {field}
    two_stages(cfg)
    assert q(kbfile, col) == ("no variant" if field == "engine_cc" else None)
    assert punch_applied(cfg) is False and "GROUP_NOT_CHECKED" in flags(cfg, "u1_brochures")


@pytest.mark.parametrize("bad,broken", [({"airbags"}, set()), (set(), {"airbags"})])
def test_a_brochure_value_for_the_same_cell_is_still_saved(cfg, kbfile, monkeypatch, bad, broken):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad, web.broken, web.oem = bad, broken, {"airbags": 6}
    two_stages(cfg)
    assert q(kbfile, "v.airbags") == 6


# ---------------------------------------------------------------- a later full run
def held_airbags(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    assert run(cfg, "a")["write"] and q(kbfile, "v.airbags") is None
    web.bad = set()
    return web


def test_an_undecided_value_stays_out(cfg, kbfile, monkeypatch):
    held_airbags(cfg, kbfile, monkeypatch)
    run(cfg, "b")
    assert q(kbfile, "v.airbags") is None and "HELD_FOR_REVIEW" in flags(cfg, "b")


def test_an_approved_value_is_no_longer_held(cfg, kbfile, monkeypatch):
    held_airbags(cfg, kbfile, monkeypatch)
    decide(cfg, "a", "approve")
    assert q(kbfile, "v.airbags") == 6
    c = sqlite3.connect(kbfile)              # the cell goes blank again (a restored backup): the approval still counts
    c.execute("update variant set airbags=null where model_id=(select id from model where name='Punch')")
    c.commit()
    c.close()
    run(cfg, "b")
    assert q(kbfile, "v.airbags") == 6 and "HELD_FOR_REVIEW" not in flags(cfg, "b")


def test_a_rejected_value_stays_out_for_good(cfg, kbfile, monkeypatch):
    held_airbags(cfg, kbfile, monkeypatch)
    decide(cfg, "a", "reject")
    for label in ("b", "c"):
        run(cfg, label)
        assert q(kbfile, "v.airbags") is None and "OWNER_REJECTED" in flags(cfg, label)


def test_a_different_value_on_the_site_is_a_new_question(cfg, kbfile, monkeypatch):
    web = held_airbags(cfg, kbfile, monkeypatch)
    decide(cfg, "a", "reject")
    web.values["airbags"] = 2.0
    run(cfg, "b")
    assert q(kbfile, "v.airbags") == 2


def test_a_look_only_rejection_is_checked_in_the_next_saving_run(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad = set(COMFORT)                       # five cells, three picked by the floor: force them all
    cfg.update(verify_batch_min=100, verify_batch_fraction=1.0)
    run(cfg, "a", no_write=True)
    cfg.update(verify_batch_min=1, verify_batch_fraction=0.0)
    del web.asked[:]
    run(cfg, "b")
    assert set(COMFORT) <= set(web.asked) and [q(kbfile, "v." + f) for f in COMFORT] == [None] * 5


def test_a_run_without_a_checker_keeps_a_look_only_rejection_out(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad = {"airbags"}
    run(cfg, "a", no_write=True)
    web.bad = set()
    run(cfg, "b", no_verify=True)
    assert q(kbfile, "v.airbags") is None and punch_applied(cfg) is False
    run(cfg, "c", full=False)                      # a checking run settles it
    assert q(kbfile, "v.airbags") == 6 and punch_applied(cfg)


def test_a_rejected_before_value_whose_check_fails_is_not_saved(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.bad = {"cruise_control"}
    run(cfg, "a", no_write=True)
    web.bad, web.broken = set(), {"cruise_control"}
    cfg.update(verify_batch_min=100, verify_batch_fraction=1.0)
    run(cfg, "b")
    assert q(kbfile, "v.cruise_control") is None and q(kbfile, "v.sunroof") is not None and punch_applied(cfg) is False


def test_a_checking_run_clears_an_unchecked_group(cfg, kbfile, monkeypatch):
    web = Web(monkeypatch, cfg, kbfile)
    web.broken = {"airbags"}
    run(cfg, "a")
    web.broken = set()
    run(cfg, "b")
    run(cfg, "c", no_verify=True)
    assert q(kbfile, "v.airbags") == 6 and punch_applied(cfg)


# ---------------------------------------------------------------- the memory file
def holds_file(cfg):
    return os.path.join(cfg["cache_dir"], "holds.json")


def test_a_missing_memory_file_is_reported_once(cfg, kbfile, monkeypatch):
    Web(monkeypatch, cfg, kbfile)
    assert "holds.json" in run(cfg, "a")["holds_warning"] and os.path.exists(holds_file(cfg))
    assert not run(cfg, "b").get("holds_warning")


# ---------------------------------------------------------------- the quote
@pytest.mark.parametrize("field,value,quote", [
    ("transmission", "Automatic", "Transmission Type: Automatic"), ("transmission", "Manual", "Transmission Type: Manual"),
    ("fuel_type", "Petrol", "Fuel Type: Petrol"), ("rear_camera", 0, "Rear Camera: Not Available"),
    ("camera_360", 1, "Parking Assist: Yes"), ("rear_camera", 1, "Parking Assist: Yes"),
    ("automatic_climate_control", 1, "Air Conditioner Control: Yes"), ("wireless_charging", 0, "Wireless Charging: No"),
    ("power_bhp", 79, "Max Motor Power: 79 bhp @ 4000 rpm"), ("torque_nm", 141, "Max Motor Torque: 141 Nm"),
])
def test_a_line_that_cannot_settle_it_is_not_read(field, value, quote):
    assert verify.quote_agrees(field, value, quote) is None


class Page:
    stats = {}

    def __init__(self, items):
        self.page = "<script>window.__INITIAL_STATE__ = %s;</script>" % json.dumps({
            "selectedVariant": "X", "overView": {"name": "X"},
            "specsTechnicalJson": {"specification": [{"items": [{"text": k, "value": v} for k, v in items]}], "featured": []}})

    def get(self, url, max_age_days=None):
        return self.page, {}


PAGE = [("Transmission Type", "Automatic"), ("Android Auto", "Wired to Wireless Adapter"), ("Airbags", "10"),
        ("Length", "3990 mm"), ("Width", "1745 mm"), ("Height", "1500 mm")]


@pytest.mark.parametrize("field,value,quote", [("airbags", 1, "Airbags: 1"), ("android_auto", 1, "Android Auto: Wired")])
def test_part_of_a_line_does_not_become_a_match(cfg, field, value, quote):
    be, _ = backend({"verdict": "mismatch", "evidence": quote})
    r = verify.check_cell(dict(cell("https://cd/x"), field_name=field, value=value), cfg, Page(PAGE), be)
    assert r["verdict"] == "mismatch" and verify.recheck(r)["verdict"] == "mismatch"        # also when read back
    be, _ = backend({"verdict": "mismatch", "evidence": "airbags:   10"})
    assert verify.check_cell(dict(cell("https://cd/x"), value=10), cfg, Page(PAGE), be)["verdict"] == "match"


def test_a_planted_transmission_error_is_still_caught(cfg, tmp_path):
    be, _ = backend({"verdict": "mismatch", "source_value": "AMT", "evidence": "Transmission Type: Automatic"})
    c = dict(cell("https://cd/x"), field_name="transmission", group="drivetrain", value="AMT")
    os.makedirs(tmp_path / "v")
    got = verify.planted([c], [{"variant_id": 1, "field": "transmission", "verdict": "match"}], 1, cfg, Page(PAGE), be,
                         str(tmp_path / "v"), lambda *a: None)
    assert got["caught"] == 1 and got["missed"] == 0


def test_the_recheck_never_applies_to_a_planted_row(cfg):
    be, _ = backend({"verdict": "mismatch", "evidence": "Airbags: 10"})
    c = dict(cell("https://cd/x"), value=10, planted=True)
    assert verify.check_cell(c, cfg, Page(PAGE), be)["verdict"] == "mismatch"


# ---------------------------------------------------------------- audit resume, stale rows, the sheet
def test_resume_of_a_redone_audit_that_died_before_its_first_answer(cfg, kbfile, monkeypatch):
    asked = T._audit_world(cfg, kbfile, monkeypatch, lambda c, n: T._row(c, "match"))
    T._update(cfg)
    real = audit._db_for

    def die(*a):
        raise kb.Stop("KB is open")
    monkeypatch.setattr(audit, "_db_for", die)
    T._update(cfg, resume=True, redo=["audit"])
    monkeypatch.setattr(audit, "_db_for", real)
    del asked[:]
    state, rc = T._update(cfg, resume=True)
    assert rc == 0 and len(asked) == 5 and state["stages"]["audit"]["data"]["run_dir"].endswith("u1_audit_2")
    assert T._folders(cfg) == ["u1_audit", "u1_audit_2"]


def test_the_audit_counts_only_the_current_sample(cfg, kbfile, monkeypatch):
    stopped = []

    def check(c, n):
        if n == 3 and not stopped:
            stopped.append(1)
            raise llm.QuotaExhausted("q")
        return T._row(c, "mismatch", "price: 2") if n < 3 else T._row(c, "match")
    asked = T._audit_world(cfg, kbfile, monkeypatch, check)
    cfg["verify_bar"] = 0.0
    T._update(cfg)
    cells = T._cells(5)
    gone = [c for c in cells if c["variant_id"] in asked[:2]]
    now = [c for c in cells if c is not gone[0]]                       # one rejected cell left the sample
    now = [dict(c, value=2) if c["variant_id"] == gone[1]["variant_id"] else c for c in now]     # one changed value
    monkeypatch.setattr(verify, "population", lambda conn, only_run_methods=False: list(now))
    state, rc = T._update(cfg, resume=True)
    d = state["stages"]["audit"]["data"]
    assert d["cells"] == 4 and d["rejections"] == [] and d["overall"]["mismatch"] == 0 and d["overall"]["n"] == 4


def test_the_sheet_shows_the_ais_answer_and_the_summaries_count_the_overruled(cfg, tmp_path, kbfile, monkeypatch):
    r = verify.recheck({"variant_id": 1, "car": "c", "field": "airbags", "kb_value": 6, "verdict": "mismatch",
                        "evidence": "Airbags: 6", "source_ref": "u", "source_value": "5", "source_class": "aggregator"})
    with open(report.human_sheet(str(tmp_path), [r], cfg)) as f:
        row = list(csv.DictReader(f))[0]
    assert row["verifier_verdict"] == "match" and row["ai_verdict"] == "mismatch"
    web = Web(monkeypatch, cfg, kbfile)
    inner = web.check

    def check(c, *a, **k):
        r = inner(c, *a, **k)
        return dict(r, ai_verdict="mismatch") if c["field_name"] == "airbags" else r
    monkeypatch.setattr(verify, "check_cell", check)
    assert run(cfg, "a")["overruled"] == 1
    with open(os.path.join(cfg["runs_dir"], "a", "RUN_SUMMARY.md")) as f:
        assert "Code overruled 1 rejection" in f.read()


def test_the_audit_summary_counts_the_overruled(cfg, kbfile, monkeypatch):
    T._audit_world(cfg, kbfile, monkeypatch, lambda c, n: dict(T._row(c, "match"), ai_verdict="mismatch"))
    state, rc = T._update(cfg)
    assert state["stages"]["audit"]["data"]["overruled"] == 5
    with open(os.path.join(cfg["runs_dir"], "u1", "UPDATE_SUMMARY.md")) as f:
        assert "Code overruled 5 rejection" in f.read()


# ---------------------------------------------------------------- identity after a stopped group
def test_fuel_unchecked_after_its_group_was_stopped_is_still_held(cfg, kbfile):
    P = plan.new()
    plan.plan_model({"make": "Tata", "model": "Punch", "in_kb": False, "body_type": "SUV"}, bundle(BASE), kb.ro(kbfile), cfg, P)
    pipeline._drop_group(P, P["ops"], "engine", "earlier")
    cells = pipeline._planned_cells(P["ops"], P["obs"], 0)
    got = [(c, None) for c in cells if c["group"] == "engine"]
    assert [c["field_name"] for c, _ in got] == ["fuel_type"]
    pipeline._hold_unchecked(P, cells, got, 2, {"stopped_groups": {"engine": "batch 1"}}, lambda *a: None)
    assert P["ops"] == []
