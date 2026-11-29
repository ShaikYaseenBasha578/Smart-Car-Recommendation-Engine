#!/usr/bin/env python3
"""Re-check the constraint-satisfaction results of one or more run_eval.py result files.

    .venv/bin/python paper_demo/analysis/recheck.py --results A.json [B.json ...] --out X.json

(a) over-constrained queries (expect.expect_empty) that returned cars without being a relaxed response must carry the
    disclosure sentence ("listed because the data is blank") and a non-empty `unverified` list;
(b) every non-relaxed record with violations is classified as parse_error (the parser's label differs from the expected
    label on a violated field) or filter_error (the label equals the expectation yet a returned car breaks it);
(c) counts.

The label comparison reuses eval/run_eval.py's own `_expected_for` / `_as_set` (the same comparison as its parse-accuracy
section). The violation strings come from the record (run_eval.violations output); nothing is re-checked against the catalogue.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_results, run_eval_module, write_json  # noqa: E402

DISCLOSURE = "listed because the data is blank"

# violation kind (first word of a run_eval.violations string) -> label field(s) it depends on
_KIND_FIELDS = {
    "budget_min": ["budget_min"], "budget_max": ["budget_max"], "budget_around": ["budget_min", "budget_max"],
    "fuel_include": ["fuel_include"], "fuel_exclude": ["fuel_exclude"],
    "body_include": ["body_include"], "body_exclude": ["body_exclude"],
    "transmission_family": ["transmission_family"], "transmission_include": ["transmission_include"],
    "transmission_exclude": ["transmission_exclude"], "seats_min": ["seats_min"],
    "required_feature": ["required_features"], "excluded_feature": ["excluded_features"],
    "make/model": ["makes_include", "models_include"], "makes_exclude": ["makes_exclude"],
    "reference": ["reference_models"], "numeric_min": ["numeric_min"], "numeric_max": ["numeric_max"],
}


def violation_fields(constraint: str) -> list[str]:
    """Label field(s) a run_eval violation string depends on ([] if unknown, e.g. 'not in catalogue')."""
    return _KIND_FIELDS.get(constraint.split(" ")[0], [])


def check_disclosure(rec: dict) -> dict:
    msg = rec.get("message") or ""
    has_phrase = DISCLOSURE in msg
    has_unv = bool(rec.get("unverified"))
    return {"id": rec["id"], "query": rec["query"], "n_returned": rec["n_returned"],
            "has_disclosure_phrase": has_phrase, "has_unverified_list": has_unv,
            "n_unverified": len(rec.get("unverified") or []), "pass": has_phrase and has_unv}


def classify_violation_record(rec: dict, re_mod) -> dict:
    expect, got = rec["expect"], rec.get("label") or {}
    fields: dict[str, dict] = {}
    unmapped = []
    for v in rec["violations"]:
        flds = violation_fields(v["constraint"])
        if not flds:
            unmapped.append(v["constraint"])
        for f in flds:
            entry = fields.setdefault(f, {"violations": [], "expected": None, "parsed": None, "parser_equals_expect": None})
            if v["constraint"] not in entry["violations"]:
                entry["violations"].append(v["constraint"])
    for f, entry in fields.items():
        exp_set = re_mod._expected_for(f, expect, got)
        got_set = re_mod._as_set(f, got.get(f))
        entry["expected"] = expect.get(f)
        entry["parsed"] = got.get(f)
        entry["parser_equals_expect"] = exp_set == got_set
    if rec.get("label") is None:
        klass = "unclassified"
    elif any(not e["parser_equals_expect"] for e in fields.values()):
        klass = "parse_error"
    elif fields:
        klass = "filter_error"
    else:
        klass = "unclassified"   # only violations with no label field (e.g. "not in catalogue")
    return {"id": rec["id"], "query": rec["query"], "category": rec["category"], "expect": expect,
            "label": rec.get("label"), "classification": klass, "fields": fields, "unmapped_violations": unmapped,
            "n_violations": len(rec["violations"]), "violations": rec["violations"]}


def recheck_file(path: str, re_mod) -> dict:
    data = load_results(path)
    records = data["records"]
    over = [r for r in records if r["expect"].get("expect_empty") and r["n_returned"] and not r["relaxed_response"]]
    disclosure = [check_disclosure(r) for r in over]
    viol = [classify_violation_record(r, re_mod) for r in records if not r["relaxed_response"] and r["violations"]]
    counts = {
        "n_records": len(records),
        "over_constrained_total": sum(1 for r in records if r["expect"].get("expect_empty")),
        "over_constrained_returned_cars_non_relaxed": len(over),
        "disclosure_pass": sum(d["pass"] for d in disclosure),
        "disclosure_fail": sum(not d["pass"] for d in disclosure),
        "violating_queries": len(viol),
        "parse_error": sum(v["classification"] == "parse_error" for v in viol),
        "filter_error": sum(v["classification"] == "filter_error" for v in viol),
        "unclassified": sum(v["classification"] == "unclassified" for v in viol),
    }
    return {"engine": data.get("engine"), "counts": counts, "disclosure_checks": disclosure, "violations": viol}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    re_mod = run_eval_module()
    out = {"files": {}}
    for path in args.results:
        res = recheck_file(path, re_mod)
        out["files"][path] = res
        c = res["counts"]
        print(f"== {path} (engine {res['engine']}, {c['n_records']} records)")
        print(f"  (a) over-constrained, cars returned and not relaxed: {c['over_constrained_returned_cars_non_relaxed']} "
              f"of {c['over_constrained_total']}; disclosure+unverified pass {c['disclosure_pass']}, fail {c['disclosure_fail']}")
        for d in res["disclosure_checks"]:
            print(f"      {d['id']}: {'PASS' if d['pass'] else 'FAIL'} (phrase {d['has_disclosure_phrase']}, "
                  f"unverified {d['n_unverified']})  {d['query']}")
        print(f"  (b) non-relaxed queries with violations: {c['violating_queries']} "
              f"(parse_error {c['parse_error']}, filter_error {c['filter_error']}, unclassified {c['unclassified']})")
        for v in res["violations"]:
            bad = [f for f, e in v["fields"].items() if not e["parser_equals_expect"]]
            print(f"      {v['id']}: {v['classification']}  fields {sorted(v['fields'])} parser differs on {bad}  {v['query']}")
        if c["filter_error"]:
            print("  !!!!!!!! FILTER_ERROR !!!!!!!!  parser label equals the expectation, yet a returned car breaks it:")
            for v in res["violations"]:
                if v["classification"] == "filter_error":
                    print(f"  !!! FILTER_ERROR {v['id']}: {v['query']}  -> {v['violations'][:3]}")
    write_json(args.out, out)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
