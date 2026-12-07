"""Tests for paper_demo/compare: hand-built toy catalogues with hand-written expected metrics, the adapter round-trip
over all gold queries, and the CarRec design checks. Run: .venv/bin/python -m pytest paper_demo/compare -q"""

import math

import pandas as pd
import pytest

from paper_demo.compare import run_compare as rc

RE = rc.RE
NAN = float("nan")


def make_catalogue(rows: list[dict]) -> pd.DataFrame:
    """Rows built on the real CSV's column list; `variant_id` becomes the index (as services.catalogue does)."""
    real = rc.catalogue_mod.get_catalogue()
    base = {c: None for c in real.columns}
    base.update({c: NAN for c in rc.catalogue_mod.NUMERIC_COLUMNS})
    base.update({"variant_id": 0, "make": "Toy", "model": "M", "variant": "v", "full_name": "Toy M v",
                 "body_type": "hatchback", "fuel_raw": "petrol", "fuel_type": "petrol", "transmission_raw": "manual",
                 "transmission_type": "manual", "transmission_family": "manual", "price_ex_showroom": 800000.0,
                 "seats": 5.0, "airbags": 6.0, "safety_stars_adult": 4.0, "unverified_fields": frozenset()})
    data = []
    for r in rows:
        d = dict(base)
        d.update(r)
        data.append(d)
    df = pd.DataFrame(data, columns=real.columns)
    for c in rc.catalogue_mod.NUMERIC_COLUMNS:
        df[c] = df[c].astype("float64")
    for c in rc.catalogue_mod.BOOL_COLUMNS:
        df[c] = df[c].astype(object)
    return df.set_index("variant_id", drop=False)


def run(df, expect):
    return rc.run_query(expect, rc.Ctx(df))


# variant 1 sunroof True, 2 False, 3 blank, 4 True but over budget; every row its own model
SUNROOF = [
    {"variant_id": 1, "model": "M1", "sunroof": True},
    {"variant_id": 2, "model": "M2", "sunroof": False},
    {"variant_id": 3, "model": "M3", "sunroof": None},
    {"variant_id": 4, "model": "M4", "sunroof": True, "price_ex_showroom": 1200000.0},
]


def test_sunroof_strict_path_all_systems():
    out = run(make_catalogue(SUNROOF), {"budget_max": 1000000, "required_features": ["sunroof"]})
    p1, p2, p3, a1, a2, c = (out[s] for s in ("P1", "P2", "P3", "A1", "A2", "C"))
    # P1: sunroof dropped -> variants 1, 2, 3 shown; 2 (False sunroof) is a silent violation, 3 unknown-as-met
    assert (p1["n_rows"], p1["silent_violation_rows"], p1["unknown_as_met_rows"]) == (3, 1, 1)
    assert p1["dropped_keys"] == ["required_features"]
    # P2: the blank-sunroof car is hidden
    assert (p2["n_rows"], p2["silent_violation_rows"], p2["unknown_as_met_rows"]) == (1, 0, 0)
    assert p2["models_hidden_for_blanks"] is True
    # P3: shown unmarked
    assert (p3["n_rows"], p3["silent_violation_rows"], p3["unknown_as_met_rows"]) == (2, 0, 1)
    # C: shown and marked
    assert (c["n_rows"], c["silent_violation_rows"], c["unknown_as_met_rows"], c["relaxed"]) == (2, 0, 0, False)
    # A2: strict path has no violations to label, so identical to C
    assert (a2["n_rows"], a2["silent_violation_rows"], a2["unknown_as_met_rows"]) == (2, 0, 0)
    # A1: the blank car is dropped, but a car remains so no relaxation
    assert (a1["n_rows"], a1["relaxed"], a1["unneeded_relaxation"], a1["models_hidden_for_blanks"]) == (1, False, False, True)


def test_relaxed_rows_labelled_in_c_silent_in_a2():
    out = run(make_catalogue(SUNROOF), {"budget_max": 700000, "required_features": ["sunroof"]})
    c, a2, a1 = out["C"], out["A2"], out["A1"]
    # nothing is under 7 lakh; the +20% budget move (to 8.4 lakh) gives variants 1 and 3, both 8 lakh = over budget
    assert (c["n_rows"], c["relaxed"], c["silent_violation_rows"], c["unknown_as_met_rows"]) == (2, True, 0, 0)
    assert (a2["n_rows"], a2["silent_violation_rows"]) == (2, 2)
    # A1 relaxes too (as C does), on the one unflagged car, so the relaxation is not unneeded
    assert (a1["relaxed"], a1["n_rows"], a1["unneeded_relaxation"]) == (True, 1, False)


def test_a1_relaxes_when_only_blank_cars_fit():
    out = run(make_catalogue(SUNROOF[1:3]), {"budget_max": 1000000, "required_features": ["sunroof"]})
    c, a1 = out["C"], out["A1"]
    # C: strict set = the blank car (marked). A1 drops it, finds nothing, relaxes (drops sunroof): 2 and 3 shown.
    assert (c["n_rows"], c["relaxed"], c["silent_violation_rows"], c["unknown_as_met_rows"]) == (1, False, 0, 0)
    assert (a1["relaxed"], a1["unneeded_relaxation"], a1["n_rows"]) == (True, True, 2)
    # variant 2 (False sunroof) is labelled "no sunroof" by violations_for, so A1 has no silent violation
    assert a1["silent_violation_rows"] == 0


NUMERIC = [
    {"variant_id": 1, "model": "N1", "airbags": NAN},                                        # blank, not flagged
    {"variant_id": 2, "model": "N2", "airbags": NAN, "unverified_fields": frozenset({"airbags"})},  # blank, flagged
    {"variant_id": 3, "model": "N3", "airbags": 6.0},
    {"variant_id": 4, "model": "N4", "airbags": 2.0},
]


def test_nan_airbags():
    out = run(make_catalogue(NUMERIC), {"numeric_min": {"airbags": 6}})
    p1, p2, p3, a1, c = (out[s] for s in ("P1", "P2", "P3", "A1", "C"))
    # variant 1 = not-applicable blank (a violation), 4 = 2 airbags (violation), 2 = flagged blank (unknown)
    assert (p1["n_rows"], p1["silent_violation_rows"], p1["unknown_as_met_rows"], p1["not_applicable_rows"]) == (4, 2, 1, 1)
    assert p1["dropped_keys"] == ["numeric_min"]
    assert (p2["n_rows"], p2["unknown_as_met_rows"]) == (1, 0)
    assert (p3["n_rows"], p3["silent_violation_rows"], p3["unknown_as_met_rows"]) == (2, 0, 1)
    # CarRec: the unflagged NaN is "not applicable" and excluded; the flagged NaN is kept and marked
    assert (c["n_rows"], c["silent_violation_rows"], c["unknown_as_met_rows"]) == (2, 0, 0)
    assert (a1["n_rows"], a1["relaxed"]) == (1, False)


def test_petrol_car_blank_ev_range_is_not_applicable():
    rows = [{"variant_id": 1, "model": "E1", "fuel_type": "ev", "ev_range_km": 400.0},
            {"variant_id": 2, "model": "E2", "fuel_type": "ev", "ev_range_km": 200.0},
            {"variant_id": 3, "model": "E3"},                                                   # petrol, blank ev_range
            {"variant_id": 4, "model": "E4", "fuel_type": "ev", "unverified_fields": frozenset({"ev_range_km"})}]
    out = run(make_catalogue(rows), {"numeric_min": {"ev_range_km": 300}})
    p1, p2, p3, c = out["P1"], out["P2"], out["P3"], out["C"]
    assert (p1["n_rows"], p1["silent_violation_rows"], p1["unknown_as_met_rows"], p1["not_applicable_rows"]) == (4, 2, 1, 1)
    assert (p2["n_rows"], p3["n_rows"], p3["unknown_as_met_rows"], p3["silent_violation_rows"]) == (1, 2, 1, 0)
    assert (c["n_rows"], c["silent_violation_rows"], c["unknown_as_met_rows"]) == (2, 0, 0)


def test_cng_kmpl_is_unknown_not_applicable_blank_is_violation():
    rows = [{"variant_id": 1, "model": "K1", "fuel_type": "cng"},                               # CNG kmpl cell untrusted
            {"variant_id": 2, "model": "K2", "mileage_kmpl": 20.0},
            {"variant_id": 3, "model": "K3"}]                                                   # petrol, blank kmpl
    out = run(make_catalogue(rows), {"numeric_min": {"mileage_kmpl": 15}})
    p1, p2, p3, c = out["P1"], out["P2"], out["P3"], out["C"]
    assert (p1["n_rows"], p1["silent_violation_rows"], p1["unknown_as_met_rows"]) == (3, 1, 1)
    assert (p2["n_rows"], p3["n_rows"], p3["unknown_as_met_rows"]) == (1, 2, 1)
    assert (c["n_rows"], c["silent_violation_rows"], c["unknown_as_met_rows"]) == (2, 0, 0)


def test_nothing_fits_empty_pages_and_relaxation():
    out = run(make_catalogue(SUNROOF), {"budget_max": 500000, "body_include": ["suv"]})
    assert out["P1"]["n_rows"] == 0 and out["P2"]["n_rows"] == 0 and out["P3"]["n_rows"] == 0
    assert out["C"]["relaxed"] and out["C"]["n_rows"] > 0 and out["C"]["silent_violation_rows"] == 0
    assert out["A2"]["silent_violation_rows"] == out["A2"]["n_rows"]


def test_aggregate_counts_and_medians():
    df = make_catalogue(SUNROOF)
    recs = [{"id": "q1", "set": "main", "nothing_fits": False,
             "systems": run(df, {"budget_max": 1000000, "required_features": ["sunroof"]})},
            {"id": "q2", "set": "main", "nothing_fits": True,
             "systems": run(df, {"budget_max": 700000, "required_features": ["sunroof"]})}]
    t = rc.totals(recs)
    assert t["P1"]["main"]["all"]["queries_silent_violation"] == 1  # q2 shows nothing under 7 lakh
    assert t["P2"]["main"]["all"]["queries_models_hidden_for_blanks"] == 1  # q2: P3 is empty too
    assert t["C"]["main"]["nothing_fits"]["queries_relaxed"] == 1
    assert t["A2"]["main"]["all"]["queries_silent_violation"] == 1
    assert t["C"]["main"]["all"]["median_models"] == 2
    assert t["C"]["heldout"]["all"]["n_queries"] == 0


# ---------------------------------------------------------------------------------------- adapter round trip

CONSTRAINT = rc.CONSTRAINT_KEYS


def _normalise_expect(e: dict) -> dict:
    """The gold expect restricted to constraint keys, with budget_around spelled as the band it is checked as
    (the neutral label has no 'around': intent_to_label can only return budget_min/budget_max)."""
    out = {k: e[k] for k in CONSTRAINT if rc._has(e.get(k))}
    if "budget_around" in out:
        v = out.pop("budget_around")
        out["budget_min"], out["budget_max"] = v * (1 - RE.AROUND_TOLERANCE), v * (1 + RE.AROUND_TOLERANCE)
    return out


def _got_label(intent: dict) -> dict:
    label = RE.intent_to_label(intent)
    return {k: label[k] for k in CONSTRAINT if k in label and rc._has(label[k])}


def test_adapter_round_trip_all_queries():
    queries = rc.load_queries()
    assert len(queries) == 329
    for q in queries:
        want, got = _normalise_expect(q["expect"]), _got_label(rc.expect_to_intent(q["expect"]))
        # budget_around maps to a min/max band; compare those numbers approximately, the rest exactly
        for k in ("budget_min", "budget_max"):
            if k in want:
                assert math.isclose(got.pop(k), want.pop(k)), q["id"]
        assert got == want, q["id"]


# ---------------------------------------------------------------------------------------- design checks

def test_c_has_no_empty_page_on_satisfiable_and_no_silent_violation():
    """The design claim. If this fails, the ids are in the message: do not hide it, report them."""
    payload_checks = rc.build()["consistency_checks"]
    assert payload_checks["C_empty_pages_on_satisfiable"] == []
    assert payload_checks["C_silent_violation_queries"] == []
