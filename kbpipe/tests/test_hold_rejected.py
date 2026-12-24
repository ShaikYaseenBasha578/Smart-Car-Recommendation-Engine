"""PLAN_KBPIPE_HOLD_REJECTED_2026-12-24: code re-checks a rejection, a rejection that stands is held, an unchecked group is
held, a stopped audit resumes, audit rejections are listed. Mock verdicts only; real staging and writing on a scratch DB."""
import json
import os
import sqlite3

import pytest

from kbpipe import audit, kb, llm, pipeline, plan, review, update, update_stages, verify
from kbpipe.tests.conftest import good_changeset
from kbpipe.tests.test_checks_required import _cells, _run, _state_applied, _world
from kbpipe.tests.test_match_verify import F as Fetch, backend, cell
from kbpipe.tests.test_update import FETCHER, opts

with open(os.path.join(os.path.dirname(__file__), "fixtures", "checker_rejections.json"), encoding="utf-8") as _f:
    REAL = json.load(_f)


# ---------------------------------------------------------------- 1. re-check by code
def test_every_real_pre_save_rejection_agrees_and_no_audit_one_does():
    pre = [r for r in REAL if r["batch"].startswith("batch")]
    post = [r for r in REAL if r["batch"] == "audit"]
    assert (len(pre), len(post)) == (16, 45)
    assert [r for r in pre if verify.quote_agrees(r["field"], r["kb_value"], r["evidence"]) is not True] == []
    assert [r for r in post if r["source_class"] != "brochure"
            and verify.quote_agrees(r["field"], r["kb_value"], r["evidence"]) is True] == []


@pytest.mark.parametrize("field,value,quote,want", [
    ("rear_ac_vents", 1, "Rear AC Vents: Not Available", False),
    ("rear_ac_vents", 0, "Rear AC Vents: Not Available", True),
    ("android_auto", 1, "Android Auto: Not Available", False),
    ("android_auto", 1, "Android Auto: Wired", True),
    ("android_auto", 0, "Android Auto: Wired", False),
    ("android_auto", 1, "Android Auto: Wired to Wireless Adapter", None),
    ("sunroof", 1, "Sunroof: -", None),
    ("sunroof", 0, "Sunroof: Optional", None),
    ("sunroof", 1, "Sunroof: Single Pane", True),
    ("rear_parking_sensors", 1, "Parking Sensors: Front & Rear", True),
    ("rear_parking_sensors", 1, "Parking Sensors: Front", None),
    ("drivetrain", "FWD", "Drive Type: 2WD", None),
    ("drivetrain", "RWD", "Drive Type: 2WD", None),
    ("transmission", "AMT", "Transmission Type: Automatic", None),     # an AMT car's page may say this
    ("transmission", "AMT", "Transmission Type: Manual", None),
    ("claimed_ev_range_km", 331.0, "Range: 332 km", False),
    ("claimed_ev_range_km", 331.0, "Range: 331 km", True),
    ("mileage_arai_kmpl", 23.24, "Petrol Mileage ARAI: 23.23 kmpl", False),
    ("mileage_arai_kmpl", 33.61, "CNG Mileage ARAI: 33.61 km/kg", None),
    ("mileage_arai_kmpl", 21.26, "Mileage (ARAI): 21.26 km/kg", None),
    ("engine_cc", 998, "Displacement: 998", None),
    ("engine_cc", 998, "Displacement: 998.4 cc", False),
    ("power_bhp", 101.64, "Max Power: 101.64bhp@6000rpm", True),
    ("power_bhp", 87.0, "Max Engine Power: 87 bhp @ 6000 rpm", True),
    ("power_bhp", 87.0, "Max Power: 87 kW", None),
    ("torque_nm", 250.0, "Max Torque: 250Nm@1500-2750rpm", True),
    ("kerb_weight_kg", 1140, "Kerb Weight: 1140-1185 kg", None),
    ("boot_space_litres", 273, "Boot Space: 273 Litres", True),
    ("price_ex_showroom", 1077000, "priceRange: 10.77 Lakh", None),
    ("price_ex_showroom", 2615000, "averageExShowRoomPrice: 26,15,000", True),
    ("adas_available", 0, "Hill Hold Control: No", None),
    ("hill_assist", 1, "Hill start assist control (HAC) | - | - | AMT only | S | S", None),
    ("ventilated_front_seats", 0, "Ventilated Seats (Driver + Co-Driver) \t— \t9 \t9", None),
    ("wireless_charging", 0, "Wireless Charger", None),
    ("airbags", 6, "Airbags: 6", True),
    ("airbags", 6, "Airbags: 2 6", None),
    ("seating_capacity", 5, "Seating Capacity: 5 and 7 Person", None),
    ("airbags", 6, "", None),
    ("airbags", None, "Airbags: 6", None),
])
def test_quote_agrees_is_strict(field, value, quote, want):
    assert verify.quote_agrees(field, value, quote) is want


def test_check_cell_turns_an_agreeing_quote_into_a_match_and_keeps_the_answer(cfg):
    be, _ = backend({"verdict": "mismatch", "source_value": "5", "evidence": "Airbags: 6"})
    r = verify.check_cell(cell(), cfg, Fetch(), be)
    assert r["verdict"] == "match" and r["ai_verdict"] == "mismatch" and r["note"] and r["source_value"] == "5"
    r = verify.check_cell(dict(cell(), value=2), cfg, Fetch(), be)
    assert r["verdict"] == "mismatch" and "ai_verdict" not in r
    be, _ = backend({"verdict": "mismatch", "evidence": "Airbags: 2"})       # quote not on the page: as before
    assert verify.check_cell(dict(cell(), value=2), cfg, Fetch(), be)["verdict"] == "verifier_error"


def test_planted_wrong_values_are_still_detected(cfg, tmp_path):
    be, _ = backend({"verdict": "mismatch", "evidence": "Airbags: 6"})
    out = str(tmp_path / "v")
    os.makedirs(out)
    c = cell()
    ok = [{"variant_id": c["variant_id"], "field": c["field_name"], "verdict": "match"}]
    got = verify.planted([c], ok, 1, cfg, Fetch(), be, out, lambda *a: None)
    assert got == {"planted": 1, "judged": 1, "caught": 1, "missed": 0}


def test_a_cached_rejection_is_rechecked_and_the_file_is_not_rewritten(cfg, tmp_path, monkeypatch):
    c = cell()
    out = tmp_path / "v"
    out.mkdir()
    line = json.dumps({"variant_id": c["variant_id"], "field": "airbags", "group": "safety", "source_class": "aggregator",
                       "verdict": "mismatch", "kb_value": 6, "evidence": "Airbags: 6"}) + "\n"
    (out / "results.jsonl").write_text(line)
    monkeypatch.setattr(verify, "check_cell", lambda *a, **k: pytest.fail("asked again"))
    rows = verify.run([c], cfg, None, {}, str(out), lambda *a: None, with_cached=True)
    assert rows[0]["verdict"] == "match" and verify.load(str(out))[0]["ai_verdict"] == "mismatch"
    assert (out / "results.jsonl").read_text() == line


# ---------------------------------------------------------------- 2. rejections are held
def _reject(monkeypatch, cfg, db, bad=(), other=None, quota_after=None):
    """_world, with a mismatch for the fields in `bad`, `other[field]` as the verdict for those fields."""
    _world(monkeypatch, cfg, db, lambda i: "match")
    planned = plan.plan_model

    def plan_model(it, b, conn, cfg_, P):      # as the real planner: the ops carry the model being processed
        start = len(P["ops"])
        planned(it, b, conn, cfg_, P)
        for op in P["ops"][start:]:
            op["model"] = it["model"]
    monkeypatch.setattr(plan, "plan_model", plan_model)
    inner, n = verify.check_cell, []

    def check(c, *a, **k):
        n.append(1)
        if quota_after is not None and len(n) > quota_after:
            raise llm.QuotaExhausted("q")
        r = inner(c, *a, **k)
        if c["field_name"] in bad:
            r["verdict"], r["evidence"] = "mismatch", "Quoted: otherwise"
        elif other and c["field_name"] in other:
            r["verdict"] = other[c["field_name"]]
        return r
    monkeypatch.setattr(verify, "check_cell", check)


def _punch(db, col):
    c = sqlite3.connect(db)
    r = c.execute("select %s from variant v join powertrain p on p.id=v.powertrain_id where v.name='Pure Petrol Manual'" % col).fetchone()
    c.close()
    return r[0] if r else "no variant"


def _file(cfg, name, run="g1"):
    with open(os.path.join(cfg["runs_dir"], run, name), encoding="utf-8") as f:
        return f.read()


def _held(cfg):
    return [i for i in json.loads(_file(cfg, "pending.json"))["items"] if i["kind"] == "CHECK_DISAGREES"]


def _approve(cfg, item):
    md = os.path.join(cfg["runs_dir"], "g1", "REVIEW_g1.md")
    text = _file(cfg, "REVIEW_g1.md")
    assert "- [ ] approve %s " % item["id"] in text
    with open(md, "w") as f:
        f.write(text.replace("- [ ] approve %s " % item["id"], "- [x] approve %s " % item["id"]))
    res = review.apply(cfg, md, echo=lambda *_: None)
    assert res["stopped"] is None and res["write"], res
    return res


@pytest.mark.parametrize("field,col,value", [("airbags", "v.airbags", 6), ("price_ex_showroom", "v.price_ex_showroom", 664990),
                                             ("drivetrain", "v.drivetrain", "FWD")])
def test_a_rejected_value_is_held_and_approving_it_saves_it(cfg, kbfile, monkeypatch, field, col, value):
    _reject(monkeypatch, cfg, kbfile, bad={field})
    R = _run(cfg)
    assert R["write"] and _punch(kbfile, col) is None and _punch(kbfile, "v.sunroof") is not None
    items = _held(cfg)
    assert len(items) == 1 and R["review_items"] >= 1 and items[0]["default"] == "hold" and len(items[0]["ops"]) == 1
    assert str(value) in items[0]["why"] and "Quoted: otherwise" in items[0]["why"] and " u" in items[0]["why"]
    assert "checks_missing" not in R
    _approve(cfg, items[0])
    assert _punch(kbfile, col) == value
    c = sqlite3.connect(kbfile)
    assert c.execute("select count(*) from field_provenance where field_name=? and decision='accepted'", (field,)).fetchone()[0] == 1
    c.close()


@pytest.mark.parametrize("field", ["fuel_type", "transmission", "engine_cc", "power_bhp", "torque_nm"])   # the engine row
def test_a_rejected_fuel_or_gearbox_holds_the_whole_variant(cfg, kbfile, monkeypatch, field):
    _reject(monkeypatch, cfg, kbfile, bad={field, "airbags"})
    sha = kb.sha1(kbfile)
    R = _run(cfg)
    assert kb.sha1(kbfile) == sha and R["write"] is None and _punch(kbfile, "v.id") == "no variant"
    items = _held(cfg)
    assert len(items) == 1 and [o["op"] for o in items[0]["ops"]][:2] == ["add_model", "add_variant"]
    assert len(items[0]["ops"]) == 12 and "airbags" in items[0]["why"]
    _approve(cfg, items[0])
    assert _punch(kbfile, "v.airbags") == 6 and _punch(kbfile, "v.drivetrain") == "FWD" and _punch(kbfile, "p.power_bhp") == 87.0
    assert _punch(kbfile, "p.torque_nm") == 115.0


def test_a_rejection_in_a_stopped_group_still_gets_its_item(cfg, kbfile, monkeypatch):
    cfg["verify_stop_min_n"] = 1
    _reject(monkeypatch, cfg, kbfile, bad={"airbags"})
    R = _run(cfg)
    assert list(R["stopped_groups"]) == ["safety"] and [i["field"] for i in _held(cfg)] == ["airbags"]
    _approve(cfg, _held(cfg)[0])
    assert _punch(kbfile, "v.airbags") == 6


def test_an_engine_figure_of_an_existing_variant_is_held_alone(cfg):
    P = plan.new()
    op = {"op": "cell", "make": "Tata", "model": "Nexon", "variant": "S", "field": "power_bhp", "value": 118.0,
          "expect_old": None, "reason": "x", "evidence": []}
    other = dict(op, field="airbags", value=6)
    P["ops"] = [op, other]
    c = {"variant_id": "Tata|Nexon|S", "field_name": "power_bhp", "full_name": "Tata Nexon S", "value": 118.0, "source_url": "u"}
    pipeline._hold_rejected(P, [(c, {"evidence": "q"})], lambda *a: None)
    assert P["ops"] == [other] and P["review"][0]["ops"] == [op] and "new_variant" not in P["review"][0]


@pytest.mark.parametrize("how", ["look-only", "unchecked engine"])
def test_a_value_held_on_a_variant_that_was_not_created_has_nothing_to_tick(cfg, kbfile, monkeypatch, how):
    other = {f: "verifier_error" for f in ("engine_cc", "power_bhp", "torque_nm")} if how != "look-only" else None
    _reject(monkeypatch, cfg, kbfile, bad={"airbags"}, other=other)
    cfg["verify_min_completed"] = 0.5
    _run(cfg, no_write=how == "look-only")
    (item,) = _held(cfg)
    assert item["ops"] == [] and item["default"] == "next run" and "the next run that checks it asks again" in item["why"]
    md = _file(cfg, "REVIEW_g1.md")
    assert "approve %s " % item["id"] not in md and "asks again" in md


def test_a_rejection_before_the_quota_ran_out_is_held(cfg, kbfile, monkeypatch):
    _reject(monkeypatch, cfg, kbfile, bad={"seating_capacity"}, quota_after=9)      # seating is checked first
    R = _run(cfg)
    assert R["write"] and _punch(kbfile, "v.seating_capacity") is None and [i["field"] for i in _held(cfg)] == ["seating_capacity"]


def test_the_specs_stage_counts_held_values_for_the_panel(cfg, kbfile, monkeypatch):
    _reject(monkeypatch, cfg, kbfile, bad={"airbags", "sunroof"})
    ctx = update.Ctx(cfg, cfg["runs_dir"], opts(), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    r = update_stages.specs(ctx)
    assert r["status"] == update.DONE and r["data"]["review_items"] == 2


# ---------------------------------------------------------------- 3. unchecked groups are held
def _flags(cfg):
    return _file(cfg, "flags.tsv")


UNCHECKED = {"engine": ("engine_cc", "power_bhp", "torque_nm"), "drivetrain": ("transmission", "drivetrain")}


@pytest.mark.parametrize("group", ["engine", "drivetrain"])
def test_an_unchecked_engine_or_gearbox_group_creates_no_variant_until_a_run_checks_it(cfg, kbfile, monkeypatch, group):
    _reject(monkeypatch, cfg, kbfile, other={f: "verifier_error" for f in UNCHECKED[group]})
    cfg["verify_min_completed"] = 0.5
    sha = kb.sha1(kbfile)
    R = _run(cfg)
    assert kb.sha1(kbfile) == sha and R["write"] is None and _punch(kbfile, "v.id") == "no variant"
    assert [u["group"] for u in R["unchecked_groups"]] == [group] and "GROUP_NOT_CHECKED" in _flags(cfg)
    assert _state_applied(cfg) == [] and pipeline._state(cfg) and _held(cfg) == [] and R["stopped_groups"] == {}
    c = sqlite3.connect(kbfile)
    assert c.execute("select count(*) from model where name='M0'").fetchone()[0] == 0
    c.close()
    _reject(monkeypatch, cfg, kbfile)          # the next run, with working checks
    R = _run(cfg, label="g2")
    assert R["write"] and [_punch(kbfile, x) for x in ("p.engine_cc", "p.power_bhp", "p.torque_nm", "v.transmission")] == [
        1199, 87.0, 115.0, "Manual"]
    assert _state_applied(cfg) == ["Tata/m0"]


def test_another_unchecked_group_is_only_left_blank(cfg, kbfile, monkeypatch):
    _reject(monkeypatch, cfg, kbfile, other={"airbags": "verifier_error"})
    R = _run(cfg)
    assert R["write"] and _punch(kbfile, "v.airbags") is None and _punch(kbfile, "p.engine_cc") == 1199
    assert [(u["group"], u["worked"], u["picked"]) for u in R["unchecked_groups"]] == [("safety", 0, 1)]
    assert _state_applied(cfg) == [] and "GROUP_NOT_CHECKED" in _flags(cfg)


def test_an_unchecked_group_drops_gearbox_cells_of_an_existing_variant_too():
    P = plan.new()
    op = {"op": "cell", "make": "Tata", "model": "Nexon", "variant": "S", "field": "transmission", "value": "AMT",
          "expect_old": None, "reason": "x", "evidence": []}
    confirm = dict(op, field="drivetrain", value="FWD", reason="AGGREGATORS_CONFIRM")
    P["ops"] = [op, confirm]
    c = {"variant_id": "Tata|Nexon|S", "field_name": "transmission", "group": "drivetrain"}
    pipeline._hold_unchecked(P, [c], [(c, None)], 1, {"stopped_groups": {}}, lambda *a: None)
    assert P["ops"] == [confirm]


@pytest.mark.parametrize("verdict", ["match", "not_stated"])
def test_half_working_or_not_stated_is_saved(cfg, kbfile, monkeypatch, verdict):
    _reject(monkeypatch, cfg, kbfile, other={"engine_cc": "verifier_error", "power_bhp": "verifier_error"})
    if verdict == "not_stated":
        inner = verify.check_cell

        def check(c, *a, **k):
            r = inner(c, *a, **k)
            if c["field_name"] in ("airbags", "sunroof"):
                r.update(verdict="unreachable", answered=True)
            return r
        monkeypatch.setattr(verify, "check_cell", check)
    R = _run(cfg)
    assert R["write"] and not R.get("unchecked_groups") and _punch(kbfile, "p.engine_cc") == 1199
    assert _punch(kbfile, "v.airbags") == 6 and len(_state_applied(cfg)) == 1


def test_only_that_batch_loses_the_group(cfg, kbfile, monkeypatch):
    """Two models, one per batch: the first batch's price check fails, the second keeps its price."""
    _reject(monkeypatch, cfg, kbfile)
    from kbpipe import discover
    from kbpipe.tests.test_stop_between_models import _items
    monkeypatch.setattr(discover, "classify", lambda *a: _items(2))
    inner, seen = verify.check_cell, []

    def plan_model(it, b, conn, cfg_, P):
        cs = good_changeset()
        for op in cs["ops"]:
            op["model"] = it["model"]
        P["ops"] += cs["ops"]
        P["obs"].update(cs["observations"])

    def check(c, *a, **k):
        r = inner(c, *a, **k)
        if c["field_name"] == "price_ex_showroom":
            seen.append(1)
            if len(seen) == 1:
                r["verdict"] = "verifier_error"
        return r
    monkeypatch.setattr(plan, "plan_model", plan_model)
    monkeypatch.setattr(verify, "check_cell", check)
    cfg["verify_every_models"] = 1
    R = _run(cfg)
    c = sqlite3.connect(kbfile)
    got = dict(c.execute("select m.name, v.price_ex_showroom from variant v join model m on m.id=v.model_id "
                         "where v.name='Pure Petrol Manual'").fetchall())
    c.close()
    assert R["write"] and got == {"M0": None, "M1": 664990} and len(_state_applied(cfg)) == 1
    assert [u["batch"] for u in R["unchecked_groups"]] == [1]


def test_the_specs_stage_names_the_unchecked_groups(cfg, kbfile, monkeypatch):
    _reject(monkeypatch, cfg, kbfile, other={"airbags": "verifier_error"})
    ctx = update.Ctx(cfg, cfg["runs_dir"], opts(), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    r = update_stages.specs(ctx)
    assert r["status"] == update.DONE and any("safety" in w and "not saved" in w for w in r["warnings"])


# ---------------------------------------------------------------- 4 and 5. the audit, through the real runner
def _audit_world(cfg, kbfile, monkeypatch, check):
    cells = _cells(5)
    monkeypatch.setattr(verify, "population", lambda conn, only_run_methods=False: list(cells))
    monkeypatch.setattr(llm, "get", lambda cfg_, role, run_dir=None, **k: object())
    monkeypatch.setattr(audit, "changed_pids", lambda *d: {c["pid"] for c in cells})
    monkeypatch.setattr(audit, "own_pids", lambda dirs, db, logged: (logged, []))       # no real rows behind these cells
    monkeypatch.setattr(audit.fetch, "Fetcher", lambda *a, **k: FETCHER)
    asked = []

    def wrapped(c, *a, **k):
        asked.append(c["variant_id"])
        return check(c, len(asked))
    monkeypatch.setattr(verify, "check_cell", wrapped)
    cfg.update(audit_per_stratum=100, planted_errors=0, prod_db=kbfile)
    return asked


def _row(c, verdict, evidence=""):
    return {"variant_id": c["variant_id"], "field": c["field_name"], "group": "price", "source_class": "aggregator",
            "verdict": verdict, "kb_value": c["value"], "car": c["full_name"], "source_ref": c["source_url"], "evidence": evidence}


def _update(cfg, **kw):
    stages = [update.Stage("audit", 7, "Audit", update_stages.audit),
              update.Stage("summary", 13, "Final report", update_stages.summary, always=True)]
    return update.run(cfg, opts(label="u1", **kw), stages=stages, echo=lambda *_: None)


def _folders(cfg):
    return sorted(d for d in os.listdir(cfg["runs_dir"]) if d.startswith("u1_audit"))


@pytest.mark.parametrize("stop", [llm.QuotaExhausted("q"), KeyboardInterrupt(), RuntimeError("boom")])
def test_a_stopped_audit_resumes_in_the_same_folder(cfg, kbfile, monkeypatch, stop):
    stopped = []

    def check(c, n):
        if n == 3 and not stopped:
            stopped.append(1)
            raise stop
        return _row(c, "match")
    asked = _audit_world(cfg, kbfile, monkeypatch, check)
    if isinstance(stop, KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            _update(cfg)
        assert update.load_state(os.path.join(cfg["runs_dir"], "u1"))["stages"]["audit"]["status"] == "running"
    else:
        state, rc = _update(cfg)
        assert rc != 0
    first = list(asked[:2])
    del asked[:]
    state, rc = _update(cfg, resume=True)
    assert rc == 0 and state["stages"]["audit"]["status"] == update.DONE
    assert _folders(cfg) == ["u1_audit"] and len(asked) == 3 and not set(asked) & set(first)


def test_redo_of_a_done_audit_uses_a_new_folder(cfg, kbfile, monkeypatch):
    asked = _audit_world(cfg, kbfile, monkeypatch, lambda c, n: _row(c, "match"))
    _update(cfg)
    del asked[:]
    state, rc = _update(cfg, resume=True, redo=["audit"])
    assert rc == 0 and _folders(cfg) == ["u1_audit", "u1_audit_2"] and len(asked) == 5


def test_audit_rejections_are_listed(cfg, kbfile, monkeypatch):
    def check(c, n):
        return _row(c, "mismatch", "price: 2") if n <= 4 else _row(c, "match")
    _audit_world(cfg, kbfile, monkeypatch, check)
    cfg.update(verify_bar=0.0)
    state, rc = _update(cfg)
    e = state["stages"]["audit"]
    rj = e["data"]["rejections"]
    assert len(rj) == 4 and set(rj[0]) == {"car", "field", "value", "quote", "link"} and rj[0]["quote"] == "price: 2"
    path = e["data"]["rejections_file"]
    with open(path, encoding="utf-8") as f:
        assert len(f.read().splitlines()) == 5 and os.path.dirname(path) == e["run_dir"]
    w = [x for x in e["warnings"] if "rejected" in x]
    assert len(w) == 1 and "4 " in w[0] and w[0].count("price: 2") == 3 and path in w[0]
    with open(os.path.join(cfg["runs_dir"], "u1", "UPDATE_SUMMARY.md"), encoding="utf-8") as f:
        text = f.read()
    assert "Rejected by the audit" in text and all("| %s |" % r["car"] in text for r in rj)


def test_an_agreeing_audit_rejection_is_not_listed(cfg, kbfile, monkeypatch):
    _audit_world(cfg, kbfile, monkeypatch, lambda c, n: _row(c, "mismatch", "price: 1"))
    state, rc = _update(cfg)
    e = state["stages"]["audit"]
    assert rc == 0 and e["data"]["rejections"] == [] and not [x for x in e.get("warnings") or [] if "rejected" in x]
