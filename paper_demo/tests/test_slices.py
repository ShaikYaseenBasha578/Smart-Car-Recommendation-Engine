import json
from pathlib import Path

import slices
from _common import load_results, run_eval_module

FIX = Path(__file__).parent / "fixtures" / "mini_results.json"


def test_slices_counts_and_parse():
    res = slices.slices_for(load_results(FIX), run_eval_module())
    hing = res["categories"]["hinglish"]
    assert hing["n_queries"] == 3 and "hinglish" in res["highlight"]
    assert hing["parse"]["n_exact"] == 0 and hing["parse"]["micro_recall"] < 1   # h-030 and h-035 mis-parse; synthetic one too
    assert res["categories"]["plain_english"]["parse"]["exact_match_share"] == 1.0
    para = res["paraphrase_groups"]["para-g01"] if "para-g01" in res["paraphrase_groups"] else next(iter(res["paraphrase_groups"].values()))
    assert para["n"] == 3 and para["labels_identical"] is True
    over = res["categories"]["over_constrained"]
    assert over["n_relaxed"] == 2 and over["n_cars_non_relaxed"] >= 2
    assert over["n_verified"] == 1       # only the synthetic record with an emptied unverified list


def test_cli(tmp_path):
    out = tmp_path / "s.json"
    assert slices.main(["--results", str(FIX), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["files"][str(FIX)]["overall"]["n_queries"] == 12


def test_paraphrase_difference_detected():
    data = load_results(FIX)
    recs = [r for r in data["records"] if r["paraphrase_group"]]
    recs[2]["label"] = dict(recs[2]["label"], budget_max=1)
    g = slices.paraphrase_groups(recs, run_eval_module())
    assert next(iter(g.values()))["labels_identical"] is False
