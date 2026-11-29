import json
from pathlib import Path

import recheck
from _common import run_eval_module

FIX = Path(__file__).parent / "fixtures" / "mini_results.json"


def test_recheck_classification_and_disclosure(tmp_path):
    out = tmp_path / "o.json"
    assert recheck.main(["--results", str(FIX), "--out", str(out)]) == 0
    res = json.loads(out.read_text())["files"][str(FIX)]
    viol = {v["id"]: v for v in res["violations"]}
    assert viol["h-030"]["classification"] == "parse_error"      # "aaspaas" parsed as a plain max
    assert viol["h-035"]["classification"] == "parse_error"      # hybrid + petrol
    assert viol["syn-filter-error"]["classification"] == "filter_error"
    assert res["counts"]["filter_error"] == 1 and res["counts"]["parse_error"] == 2
    disc = {d["id"]: d for d in res["disclosure_checks"]}
    assert disc["empty-04"]["pass"] is True
    assert disc["syn-disclosure-fail"]["pass"] is False
    assert "h-093" not in disc          # a relaxed response is not part of check (a)


def test_violation_fields():
    assert recheck.violation_fields("required_feature sunroof (known absent)") == ["required_features"]
    assert recheck.violation_fields("numeric_min airbags 6 (has 2)") == ["numeric_min"]
    assert recheck.violation_fields("not in catalogue") == []


def test_field_equality_uses_run_eval():
    re_mod = run_eval_module()
    rec = {"id": "x", "query": "q", "category": "c", "expect": {"fuel_include": ["petrol"]},
           "label": {"fuel_include": ["petrol"]}, "violations": [{"car": "a", "constraint": "fuel_include ['petrol']"}]}
    assert recheck.classify_violation_record(rec, re_mod)["classification"] == "filter_error"
