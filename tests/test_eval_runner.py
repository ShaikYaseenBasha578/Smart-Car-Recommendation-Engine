import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
E = importlib.util.module_from_spec(spec)
sys.modules["run_eval"] = E
spec.loader.exec_module(E)


def test_rbo_bounds_and_order_sensitivity():
    assert E.rbo(list("abcdefgh"), list("abcdefgh")) == pytest.approx(1.0)
    assert E.rbo(list("abcdefgh"), list("ijklmnop")) == 0.0
    top_swap = E.rbo(list("abcdefgh"), list("bacdefgh"))
    tail_swap = E.rbo(list("abcdefgh"), list("abcdefhg"))
    assert tail_swap > top_swap > 0.8


def test_label_truthfulness_flags_missing_and_extra():
    cat = E.get_catalogue()
    row = cat[(cat["body_type"] == "suv") & cat["price_ex_showroom"].notna()].iloc[0]
    car = {"variant_id": int(row["variant_id"]), "Model": row["model"], "Variant": row["variant"]}
    expect = {"body_include": ["hatchback"], "budget_max": 1}          # this car breaks body and budget
    honest = dict(car, violations=[{"constraint": "body_type"}, {"constraint": "budget"}])
    assert E.label_truthfulness([honest], expect)["truthful"]
    silent = dict(car, violations=[{"constraint": "budget"}])
    bad = E.label_truthfulness([silent], expect)
    assert not bad["truthful"] and bad["cars"][0]["missing"] == ["body"]
    over = dict(car, violations=[{"constraint": "body_type"}, {"constraint": "budget"}, {"constraint": "fuel"}])
    assert E.label_truthfulness([over], expect)["cars"][0]["extra"] == ["fuel"]


def test_is_relaxed_response():
    assert E.is_relaxed_response({"relaxation": {"keys": ["budget"]}, "recommendations": [{"violations": []}]})
    assert not E.is_relaxed_response({"recommendations": [{"violations": []}]})
    assert not E.is_relaxed_response({"relaxation": {"keys": []}, "recommendations": [{"Model": "x"}]})


def test_shortlist_agreement(tmp_path):
    sheet = tmp_path / "s.csv"
    sheet.write_text("id,query,car_1,car_2,car_3,car_4,car_5,notes\nq1,x,,,,,,\nq2,y,Tata Nexon,kia seltos,,,,\n")
    recs = [{"id": "q1", "top_cars": []}, {"id": "q2", "top_cars": ["Hyundai Creta", "Tata  Nexon", "Kia Seltos"]}]
    out = E.shortlist_agreement(recs, sheet)
    assert out["filled"] == 1 and out["recall_at_8"] == 1.0 and out["mrr"] == pytest.approx(0.5)
    sheet.write_text("id,query,car_1,car_2,car_3,car_4,car_5,notes\nq1,x,,,,,,\n")
    assert E.shortlist_agreement(recs, sheet) == {"filled": 0, "note": "no shortlists filled in yet"}


@pytest.mark.parametrize("engine", ["current", "v3"])
def test_engine_seam_accepts_a_modified_catalogue(engine):
    """The unknown probe's seam: the same blanking works on both engines (a blanked sunroof is no longer 'present')."""
    cat = E.get_catalogue()
    q = "SUV with sunroof under 20 lakh"
    before = E.make_engine(engine)(q)["recommendations"]
    top = before[0]
    frame = cat.copy()
    frame.loc[(frame["make"] == top["Make"]) & (frame["model"] == top["Model"]), "sunroof"] = None
    after = E.make_engine(engine, frame)(q)["recommendations"]
    assert after  # still answers on the modified frame
    if engine == "v3":
        hit = [c for c in after if c["Model"] == top["Model"]]
        assert not hit or any("sunroof" in u.lower() for u in hit[0]["unverified"] + [x if isinstance(x, str) else str(x) for x in hit[0]["unknowns"]])
    from services.catalogue import get_catalogue
    assert get_catalogue()["sunroof"].notna().sum() == cat["sunroof"].notna().sum()  # the real catalogue untouched


def test_label_truthfulness_body_derived_from_reference_model():
    cat = E.get_catalogue()
    ref = cat[cat["body_type"] == "suv"].iloc[0]["model"]
    mpv = cat[(cat["body_type"] == "mpv") & cat["price_ex_showroom"].notna()].iloc[0]
    car = {"variant_id": int(mpv["variant_id"]), "Model": mpv["model"], "Variant": mpv["variant"],
           "violations": [{"constraint": "body_type"}]}
    expect = {"reference_models": [ref]}   # the user stated no body type
    assert E.label_truthfulness([car], expect)["truthful"]            # naming it is true: an MPV is not the SUV's body
    same = cat[(cat["body_type"] == "suv") & cat["price_ex_showroom"].notna()].iloc[1]
    liar = {"variant_id": int(same["variant_id"]), "Model": same["model"], "Variant": same["variant"],
            "violations": [{"constraint": "body_type"}]}
    assert not E.label_truthfulness([liar], expect)["truthful"]       # naming it for a same-body car is still wrong


def test_unverified_requirements_counts_blanks_not_known_values():
    cat = E.get_catalogue()
    blank = cat[cat["sunroof"].isna()].iloc[0]
    yes = cat[(cat["sunroof"] == True) & ~cat["unverified_fields"].map(lambda s: "sunroof" in s)].iloc[0]  # noqa: E712
    no = cat[(cat["sunroof"] == False) & ~cat["unverified_fields"].map(lambda s: "sunroof" in s)].iloc[0]  # noqa: E712
    expect = {"required_features": ["sunroof"]}
    assert E.violations(blank, expect) == []                      # the old figure lets a blank pass
    assert E.unverified_requirements(blank, expect) == ["required_feature sunroof"]
    assert E.unverified_requirements(yes, expect) == []
    assert E.unverified_requirements(no, expect) == []            # a known absence is a violation, not an unknown
    assert E.violations(no, expect)
    assert E.unverified_requirements(blank, {"excluded_features": ["sunroof"]}) == ["excluded_feature sunroof"]
    blank_boot = cat[cat["boot_space_litres"].isna()].iloc[0]
    assert E.unverified_requirements(blank_boot, {"numeric_min": {"boot_space_litres": 300}}) == [
        "numeric_min boot_space_litres"]


# --- over-constrained outcomes and label check (synthetic, no engine) -------------------------------------------------

DISCLOSED_MSG = "These cars are listed because the data is blank, not because they were found to qualify."


def _empty_rec(message, violations=(), unverified=("A / a", "B / b"), n=2):
    return {"n_returned": n, "relaxed_response": False, "all_marked_relaxed": False, "label_check": None,
            "message": message, "violations": list(violations),
            "unverified": [{"car": c, "constraint": "seats"} for c in unverified]}


def test_disclosed_blank_data_cars_get_new_outcome():
    assert E.empty_outcome(_empty_rec(DISCLOSED_MSG)) == "cars_shown_unverified_disclosed"


def test_no_disclosure_phrase_stays_unmarked():
    assert E.empty_outcome(_empty_rec("Here are some cars.")) == "cars_returned_unmarked"
    assert E.empty_outcome(_empty_rec(None)) == "cars_returned_unmarked"


def test_known_violation_stays_unmarked():
    rec = _empty_rec(DISCLOSED_MSG, violations=[{"car": "A / a", "constraint": "body_include"}])
    assert E.empty_outcome(rec) == "cars_returned_unmarked"


def test_car_without_unverified_requirement_stays_unmarked():
    assert E.empty_outcome(_empty_rec(DISCLOSED_MSG, unverified=("A / a",))) == "cars_returned_unmarked"


def test_empty_and_relaxed_paths_unchanged():
    assert E.empty_outcome(_empty_rec(DISCLOSED_MSG, n=0)) == "empty"


def test_check_labels_note_vs_problem(monkeypatch, capsys):
    import pandas as pd
    q = [{"id": "e1", "query": "qq", "expect": {"expect_empty": True}}]
    monkeypatch.setattr(E, "get_catalogue", lambda: pd.DataFrame({"a": [1, 2, 3]}))
    monkeypatch.setattr(E, "violations", lambda row, e: [])
    monkeypatch.setattr(E, "unverified_requirements", lambda row, e: ["seats"])     # every match rests on blank data
    assert E.check_labels(q) == 0
    assert "NOTE e1" in capsys.readouterr().out
    monkeypatch.setattr(E, "unverified_requirements", lambda row, e: [])            # verifiably satisfied
    assert E.check_labels(q) == 1
    assert "LABEL PROBLEM e1" in capsys.readouterr().out
