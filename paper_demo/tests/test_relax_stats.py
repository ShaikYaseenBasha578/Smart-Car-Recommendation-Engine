import json

import relax_stats
from _common import load_results, run_eval_module, ROOT


def test_strip_intent_and_hard_count():
    intent = {"budget": {"min": None, "max": 800000}, "body_types": ["sedan"], "fuel_types": ["electric"],
              "seats_min": 7, "min_airbags": 6, "transmission": {"family": "automatic", "include_types": [], "exclude_types": []},
              "required_features": ["sunroof"], "assumed": {}}
    kept = relax_stats.strip_intent(intent, True)
    assert kept["budget"]["max"] == 800000 and kept["body_types"] == [] and kept["seats_min"] is None
    assert kept["min_airbags"] is None and kept["transmission"]["family"] is None and kept["required_features"] == []
    assert relax_stats.strip_intent(intent, False)["budget"] == {"min": None, "max": None}
    assert intent["body_types"] == ["sedan"]           # input untouched
    label = run_eval_module().intent_to_label(intent)
    assert relax_stats.n_hard_constraints(label) == 7   # budget, body, fuel, seats, transmission family, feature, min airbags


def test_end_to_end_relaxed_query(tmp_path):
    data = load_results(ROOT / "eval/results/audit_fix_v3_main.json")
    rec = next(r for r in data["records"] if r["id"] == "empty-01")      # "electric sedan under 8 lakh", relaxed
    assert rec["relaxed_response"]
    src = tmp_path / "r.json"
    src.write_text(json.dumps({"engine": "v3", "records": [rec]}))
    out = tmp_path / "o.json"
    assert relax_stats.main(["--results", str(src), "--out", str(out)]) == 0
    item = json.loads(out.read_text())["files"][str(src)]["records"][0]
    assert item["relaxed_in_rerun"] and item["top_models_match_record"]
    assert [m["key"] for m in item["moves"]] == ["body_type"] and item["total_cost"] == 4.0
    assert item["n_constraints_relaxed"] == 1 and item["n_hard_constraints_stated"] == 3
    assert item["far"] is False and item["cumulative"] is False and item["cumulative_keys_match"] is True
    assert item["budget_step_only"] is False and item["models_returned"] == 1
    assert item["carrec"]["label_truthful_rerun"] is True
    b, d = item["baseline_budget_only"], item["baseline_drop_all"]
    assert d["distinct_models"] >= b["distinct_models"] > item["models_returned"]
    assert b["models_where_every_variant_breaks"] == b["distinct_models"]   # expect_empty: no variant can satisfy it
