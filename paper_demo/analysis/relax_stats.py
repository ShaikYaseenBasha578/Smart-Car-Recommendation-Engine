#!/usr/bin/env python3
"""Statistics and counterfactual baselines for relaxed responses.

    .venv/bin/python paper_demo/analysis/relax_stats.py --results A.json [B.json ...] --out X.json

For every record with relaxed_response true the query is re-run offline exactly as eval/run_eval.py does it
(`make_engine("v3")` -> services.recsys.api.recommend(query, catalogue=None), rules only) and the top-level
`relaxation` of the response is read: `moves` (key, label, cost, ...), `keys`, `far`, `seats_relaxed`, `message`,
`alternatives`. api.recommend does NOT expose `cumulative` or `n_constraints`; n_constraints = len(keys), and
`cumulative` is read by calling services.recsys.relax.find_relaxation(response["intent"], catalogue) once more (the
same call api.recommend makes; its keys are asserted equal to the response's).

Baselines run services.filter_v2.filter_candidates on the same parsed intent and catalogue:
  (a) budget_only: every non-budget hard constraint removed; (b) drop_all: budget removed too.
"Breaks a stated requirement" = run_eval.violations(row, expect) is non-empty (known violations only; unknowns never count).
"""

from __future__ import annotations

import argparse
import copy
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_results, run_eval_module, write_json  # noqa: E402

LIST_KEYS = ["body_types", "exclude_body_types", "fuel_types", "exclude_fuel_types", "makes", "models",
             "reference_models", "required_features", "exclude_features", "exclude_makes"]


def strip_intent(intent: dict, keep_budget: bool) -> dict:
    """The parsed intent with every hard constraint removed (budget kept when keep_budget)."""
    new = copy.deepcopy(intent)
    for k in LIST_KEYS:
        if k in new:
            new[k] = []
    new["seats_min"] = None
    new["transmission"] = {"family": None, "include_types": [], "exclude_types": []}
    for k in list(new):
        if (k.startswith("min_") or k.startswith("max_")) and new[k] is not None:
            new[k] = None
    if not keep_budget:
        new["budget"] = {"min": None, "max": None}
    return new


def n_hard_constraints(label: dict) -> int:
    """Non-empty hard fields of the parsed label; budget_min and budget_max count as one 'budget'."""
    n = 0
    for f, v in (label or {}).items():
        if f in ("unsupported_brand", "budget_min", "budget_max"):
            continue
        if v not in (None, [], {}):
            n += 1
    if (label or {}).get("budget_min") is not None or (label or {}).get("budget_max") is not None:
        n += 1
    return n


def _models(df_or_rows) -> set:
    return set(map(tuple, df_or_rows[["make", "model"]].drop_duplicates().to_numpy().tolist())) if len(df_or_rows) else set()


def baseline(intent: dict, expect: dict, cat, keep_budget: bool, re_mod, filter_candidates) -> dict:
    cands = filter_candidates(strip_intent(intent, keep_budget), cat)
    all_break = 0
    models = _models(cands)
    breaking_rows = {i: bool(re_mod.violations(row, expect)) for i, row in cands.iterrows()}
    for make, model in models:
        idx = cands.index[(cands["make"] == make) & (cands["model"] == model)]
        if all(breaking_rows[i] for i in idx):
            all_break += 1
    return {"passing_rows": int(len(cands)), "distinct_models": len(models),
            "models_where_every_variant_breaks": all_break,
            "share_models_all_break": (all_break / len(models)) if models else None}


def analyse_record(rec: dict, run, cat, re_mod, filter_candidates, find_relaxation) -> dict:
    resp = run(rec["query"])
    cars = resp.get("recommendations") or []
    rel = resp.get("relaxation") or {}
    intent = resp.get("intent") or {}
    moves = [{"key": m["key"], "label": m["label"], "cost": m["cost"]} for m in rel.get("moves") or []]
    fr = find_relaxation(intent, cat)
    top_models = [c.get("Model") for c in cars[:8]]
    shown = {(c.get("Make"), c.get("Model")) for c in cars}
    expect = rec["expect"]
    breaking_cars, breaking_models = 0, set()
    for c in cars:
        row = re_mod.catalogue_row(c)
        if row is not None and re_mod.violations(row, expect):
            breaking_cars += 1
            breaking_models.add((c.get("Make"), c.get("Model")))
    check = re_mod.label_truthfulness(cars, expect)
    label = re_mod.intent_to_label(intent)
    out = {
        "id": rec["id"], "query": rec["query"], "category": rec["category"],
        "relaxed_in_rerun": bool(rel), "moves": moves, "n_constraints_relaxed": len(rel.get("keys") or []),
        "n_hard_constraints_stated": n_hard_constraints(label),
        "total_cost": round(sum(m["cost"] for m in moves), 6),
        "far": bool(rel.get("far")), "seats_relaxed": bool(rel.get("seats_relaxed")),
        "cumulative": bool(fr and fr["cumulative"]),
        "cumulative_keys_match": bool(fr and fr["keys"] == rel.get("keys")),
        "models_returned": len(shown), "n_cars": len(cars),
        "budget_step_only": bool(moves) and all(m["key"] == "budget" for m in moves),
        "top_models_match_record": top_models == rec["top_models"],
        "top_models_rerun": top_models, "top_models_record": rec["top_models"],
        "carrec": {"models_shown": len(shown), "cars_breaking_requirement": breaking_cars,
                   "models_breaking_requirement": len(breaking_models),
                   "label_truthful_rerun": check["truthful"],
                   "label_truthful_record": (rec.get("label_check") or {}).get("truthful")},
        "baseline_budget_only": baseline(intent, expect, cat, True, re_mod, filter_candidates),
        "baseline_drop_all": baseline(intent, expect, cat, False, re_mod, filter_candidates),
    }
    return out


def _med(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def aggregate(items: list[dict]) -> dict:
    n = len(items)
    key_counts = Counter(m["key"] for it in items for m in it["moves"])
    hist = Counter(it["n_constraints_relaxed"] for it in items)
    return {
        "n_relaxed": n,
        "move_key_distribution": dict(sorted(key_counts.items())),
        "n_constraints_relaxed_histogram": {str(k): v for k, v in sorted(hist.items())},
        "budget_step_only": sum(it["budget_step_only"] for it in items),
        "share_budget_step_only": (sum(it["budget_step_only"] for it in items) / n) if n else None,
        "far": sum(it["far"] for it in items), "cumulative": sum(it["cumulative"] for it in items),
        "seats_relaxed": sum(it["seats_relaxed"] for it in items),
        "not_relaxed_in_rerun": [it["id"] for it in items if not it["relaxed_in_rerun"]],
        "top_models_mismatches": [it["id"] for it in items if not it["top_models_match_record"]],
        "median_models_returned": _med([it["models_returned"] for it in items]),
        "median_total_cost": _med([it["total_cost"] for it in items]),
        "median_baseline_budget_only_models": _med([it["baseline_budget_only"]["distinct_models"] for it in items]),
        "median_baseline_drop_all_models": _med([it["baseline_drop_all"]["distinct_models"] for it in items]),
        "median_baseline_budget_only_share_models_all_break": _med(
            [it["baseline_budget_only"]["share_models_all_break"] for it in items]),
        "median_baseline_drop_all_share_models_all_break": _med(
            [it["baseline_drop_all"]["share_models_all_break"] for it in items]),
        "carrec_median_models_breaking_requirement": _med([it["carrec"]["models_breaking_requirement"] for it in items]),
        "carrec_label_truthful": sum(1 for it in items if it["carrec"]["label_truthful_rerun"]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    re_mod = run_eval_module()
    from services.catalogue import get_catalogue
    from services.filter_v2 import filter_candidates
    from services.recsys.relax import find_relaxation
    run, cat = re_mod.make_engine("v3"), get_catalogue()
    out = {"files": {}}
    for path in args.results:
        data = load_results(path)
        items = [analyse_record(r, run, cat, re_mod, filter_candidates, find_relaxation)
                 for r in data["records"] if r.get("relaxed_response")]
        agg = aggregate(items)
        out["files"][path] = {"engine": data.get("engine"), "aggregate": agg, "records": items}
        print(f"== {path}: {agg['n_relaxed']} relaxed responses")
        for it in items:
            mv = ", ".join(f"{m['key']}({m['cost']})" for m in it["moves"])
            b, d = it["baseline_budget_only"], it["baseline_drop_all"]
            print(f"  {it['id']}: {it['n_constraints_relaxed']} of {it['n_hard_constraints_stated']} relaxed [{mv}] "
                  f"cost {it['total_cost']} far={it['far']} cum={it['cumulative']} models={it['models_returned']} "
                  f"| budget-only: {b['distinct_models']} models, {b['models_where_every_variant_breaks']} all-break "
                  f"| drop-all: {d['distinct_models']} models, {d['models_where_every_variant_breaks']} all-break "
                  f"| carrec breaking models {it['carrec']['models_breaking_requirement']}"
                  f"{'' if it['top_models_match_record'] else '  TOP_MODELS_MISMATCH'}")
        print(f"  move keys: {agg['move_key_distribution']}")
        print(f"  n_constraints_relaxed histogram: {agg['n_constraints_relaxed_histogram']}")
        print(f"  budget-step-only {agg['budget_step_only']}/{agg['n_relaxed']}, far {agg['far']}, cumulative "
              f"{agg['cumulative']}, seats {agg['seats_relaxed']}")
        print(f"  median models returned {agg['median_models_returned']}; baseline budget-only median models "
              f"{agg['median_baseline_budget_only_models']}, drop-all {agg['median_baseline_drop_all_models']}")
        print(f"  label truthful (re-run) {agg['carrec_label_truthful']}/{agg['n_relaxed']}")
        if agg["not_relaxed_in_rerun"]:
            print(f"  !! no relaxation in the re-run for: {agg['not_relaxed_in_rerun']}")
        if agg["top_models_mismatches"]:
            print(f"  !! top_models differ from the record for: {agg['top_models_mismatches']}")
    write_json(args.out, out)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
