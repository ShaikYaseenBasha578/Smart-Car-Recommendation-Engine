#!/usr/bin/env python3
"""Per-category slices and paraphrase-group parse consistency for run_eval.py result files.

    .venv/bin/python paper_demo/analysis/slices.py --results A.json [B.json ...] --out X.json

Parse correctness reuses eval/run_eval.py: `parse_accuracy()` (micro tp/fp/fn exactly as eval/README.md "b. Parse
accuracy" defines, run on the records of one category) and its `_expected_for` / `_as_set` for the per-query exact match
(a query is an exact parse when expected and parsed sets agree on every field in PARSE_FIELDS). Micro precision =
sum tp / sum (tp + fp) over all fields; micro recall = sum tp / sum (tp + fn).
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_results, run_eval_module, write_json  # noqa: E402

HIGHLIGHT = ("hinglish", "plain_english")


def _norm_label(label: dict | None, re_mod) -> dict | None:
    """Label as comparable sets over the parse fields (None when the record has no label)."""
    if label is None:
        return None
    return {f: sorted(map(str, re_mod._as_set(f, label.get(f)))) for f in re_mod.PARSE_FIELDS}


def query_exact(rec: dict, re_mod) -> bool | None:
    if rec.get("label") is None:
        return None
    got, expect = rec["label"], rec["expect"]
    return all(re_mod._expected_for(f, expect, got) == re_mod._as_set(f, got.get(f)) for f in re_mod.PARSE_FIELDS)


def slice_stats(records: list[dict], re_mod) -> dict:
    cars_nr = [r for r in records if r["n_returned"] and not r["relaxed_response"]]
    labelled = [r for r in records if r.get("label") is not None]
    pa = re_mod.parse_accuracy(records)
    tp = sum(s["tp"] for s in pa.values())
    fp = sum(s["fp"] for s in pa.values())
    fn = sum(s["fn"] for s in pa.values())
    exact = [query_exact(r, re_mod) for r in labelled]
    return {
        "n_queries": len(records),
        "n_cars_non_relaxed": len(cars_nr),
        "n_relaxed": sum(1 for r in records if r["relaxed_response"]),
        "n_zero_violations": sum(1 for r in cars_nr if not r["violations"]),
        "n_verified": sum(1 for r in cars_nr if not r["violations"] and not r["unverified"]),
        "n_verified_ignoring_violations": sum(1 for r in cars_nr if not r["unverified"]),
        "parse": {"n_labelled": len(labelled), "tp": tp, "fp": fp, "fn": fn,
                  "micro_precision": tp / (tp + fp) if tp + fp else None,
                  "micro_recall": tp / (tp + fn) if tp + fn else None,
                  "n_exact": sum(1 for e in exact if e), "exact_match_share": (sum(1 for e in exact if e) / len(exact)) if exact else None},
    }


def paraphrase_groups(records: list[dict], re_mod) -> dict:
    groups = defaultdict(list)
    for r in records:
        if r.get("paraphrase_group"):
            groups[r["paraphrase_group"]].append(r)
    out = {}
    for gid, rs in sorted(groups.items()):
        norms = [_norm_label(r.get("label"), re_mod) for r in rs]
        exacts = [query_exact(r, re_mod) for r in rs]
        out[gid] = {
            "queries": [{"id": r["id"], "query": r["query"], "parse_exact": e} for r, e in zip(rs, exacts)],
            "n": len(rs),
            "labels_identical": all(n is not None for n in norms) and all(n == norms[0] for n in norms),
            "intent_fp_identical": len({r["intent_fp"] for r in rs}) == 1,
            "all_parse_exact": all(e is True for e in exacts),
        }
    return out


def slices_for(data: dict, re_mod) -> dict:
    records = data["records"]
    by_cat = defaultdict(list)
    for r in records:
        by_cat[r["category"]].append(r)
    cats = {c: slice_stats(rs, re_mod) for c, rs in sorted(by_cat.items())}
    groups = paraphrase_groups(records, re_mod)
    return {"engine": data.get("engine"), "overall": slice_stats(records, re_mod), "categories": cats,
            "highlight": {c: cats[c] for c in HIGHLIGHT if c in cats},
            "paraphrase_groups": groups,
            "paraphrase_summary": {"groups": len(groups),
                                   "labels_identical": sum(g["labels_identical"] for g in groups.values())}}


def _fmt(x):
    return "  n/a" if x is None else f"{x:.3f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    re_mod = run_eval_module()
    out = {"files": {}}
    for path in args.results:
        res = slices_for(load_results(path), re_mod)
        out["files"][path] = res
        print(f"== {path} (engine {res['engine']})")
        print(f"  {'category':<18}{'n':>4}{'cars':>6}{'relax':>6}{'0viol':>6}{'verif':>6}{'P':>8}{'R':>8}{'exact':>8}")
        rows = list(res["categories"].items()) + [("ALL", res["overall"])]
        for c, s in rows:
            mark = "*" if c in HIGHLIGHT else " "
            p = s["parse"]
            print(f" {mark}{c:<18}{s['n_queries']:>4}{s['n_cars_non_relaxed']:>6}{s['n_relaxed']:>6}"
                  f"{s['n_zero_violations']:>6}{s['n_verified']:>6}{_fmt(p['micro_precision']):>8}"
                  f"{_fmt(p['micro_recall']):>8}{_fmt(p['exact_match_share']):>8}")
        g = res["paraphrase_summary"]
        print(f"  paraphrase groups: {g['groups']}, three wordings parsed to identical labels in {g['labels_identical']}")
        for gid, gr in res["paraphrase_groups"].items():
            if not gr["labels_identical"]:
                print(f"    {gid}: labels differ  " + " | ".join(q["query"] for q in gr["queries"]))
    write_json(args.out, out)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
