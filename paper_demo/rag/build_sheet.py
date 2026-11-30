"""Build the blind reading sheet for the explanation check from a full sheet + key made by eval/rag_eval.py.

    .venv/bin/python paper_demo/rag/build_sheet.py --sheet FULL_SHEET.csv --key FULL_KEY.csv --n-pass 100 --max-fail 50 \
        --seed 1130 --out-sheet S.csv --out-key K.csv [--queries queries_step3.jsonl]

To get every sentence into the full sheet, pass a --sheet-size at least as large as the number of sentences to
rag_eval.py (it simply does cands[:size], so a big number such as 1000000 means "all").
The new sheet keeps only rag_eval's content columns under new opaque ids (S001...); verdict, reasons, query id and
variant id live only in the key. --queries (optional) adds each query's _stratum to the key.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

KEY_FIELDS = ["id", "orig_id", "query_id", "variant_id", "checker_passed", "reasons", "stratum"]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(path, rows, fields):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def is_true(v):
    return str(v).strip().lower() in ("true", "1", "yes")


def build(sheet, key, n_pass, max_fail, seed, strata=None):
    """(new sheet rows, new key rows, counts). sheet/key are lists of dicts from rag_eval's CSVs."""
    ksheet = {r["id"]: r for r in sheet}
    kkey = {r["id"]: r for r in key}
    if set(ksheet) != set(kkey):
        raise ValueError("sheet and key ids differ")
    content_cols = [c for c in (sheet[0].keys() if sheet else []) if c != "id"]
    passed = sorted(i for i in kkey if is_true(kkey[i]["checker_passed"]))
    failed = sorted(i for i in kkey if not is_true(kkey[i]["checker_passed"]))
    rng = random.Random(seed)
    take_p = rng.sample(passed, n_pass) if len(passed) > n_pass else list(passed)
    take_f = rng.sample(failed, max_fail) if len(failed) > max_fail else list(failed)
    chosen = take_p + take_f
    rng.shuffle(chosen)
    new_sheet, new_key = [], []
    for i, oid in enumerate(chosen, 1):
        nid = f"S{i:03d}"
        new_sheet.append({"id": nid, **{c: ksheet[oid][c] for c in content_cols}})
        k = kkey[oid]
        new_key.append({"id": nid, "orig_id": oid, "query_id": k.get("query_id", ""), "variant_id": k.get("variant_id", ""),
                        "checker_passed": "True" if is_true(k["checker_passed"]) else "False",
                        "reasons": k.get("reasons", ""), "stratum": (strata or {}).get(k.get("query_id"), "")})
    counts = {"sentences_in": len(sheet), "passed_available": len(passed), "failed_available": len(failed),
              "passed_taken": len(take_p), "failed_taken": len(take_f), "total": len(chosen)}
    return new_sheet, new_key, counts, ["id"] + content_cols


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sheet", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--n-pass", type=int, default=100)
    ap.add_argument("--max-fail", type=int, default=50)
    ap.add_argument("--seed", type=int, default=1130)
    ap.add_argument("--out-sheet", required=True)
    ap.add_argument("--out-key", required=True)
    ap.add_argument("--queries", help="queries_step3.jsonl, to put each query's _stratum in the key")
    a = ap.parse_args(argv)
    strata = None
    if a.queries:
        strata = {}
        for line in Path(a.queries).read_text(encoding="utf-8").splitlines():
            if line.strip():
                q = json.loads(line)
                strata[q["id"]] = q.get("_stratum", "")
    sheet, key, counts, fields = build(read_csv(a.sheet), read_csv(a.key), a.n_pass, a.max_fail, a.seed, strata)
    write_csv(a.out_sheet, sheet, fields)
    write_csv(a.out_key, key, KEY_FIELDS)
    print(json.dumps(counts, indent=1))
    print(f"wrote {a.out_sheet} and {a.out_key}")
    return counts


if __name__ == "__main__":
    main()
