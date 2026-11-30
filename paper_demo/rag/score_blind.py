"""Score the blind reader's judgements against the checker's verdicts.

    .venv/bin/python paper_demo/rag/score_blind.py --key K.csv --judgements J.csv --out X.json

J.csv columns: id, judgement (supported|unsupported|contradicted), reason. Ids must match the key's exactly.
Failure reasons are the checker's reason names (text before ":"), taken per car; every sentence of a failed car carries them.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

JUDGEMENTS = ("supported", "unsupported", "contradicted")


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 4), round((c + h) / d, 4)]


def _read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _shares(js):
    n = len(js)
    c = Counter(js)
    out = {"n": n}
    for j in JUDGEMENTS:
        out[j] = c.get(j, 0)
        out[f"share_{j}"] = round(c.get(j, 0) / n, 4) if n else None
    return out


def score(key, judgements):
    kid = [r["id"] for r in key]
    jid = [r["id"] for r in judgements]
    if len(set(jid)) != len(jid):
        raise ValueError("duplicate ids in judgements")
    missing, extra = sorted(set(kid) - set(jid)), sorted(set(jid) - set(kid))
    if missing or extra:
        raise ValueError(f"id mismatch: missing from judgements {missing[:10]}, not in key {extra[:10]}")
    bad = sorted({r["judgement"] for r in judgements} - set(JUDGEMENTS))
    if bad:
        raise ValueError(f"invalid judgement values: {bad}")
    jmap = {r["id"]: r["judgement"] for r in judgements}
    passed = [jmap[r["id"]] for r in key if r["checker_passed"].strip().lower() == "true"]
    failed_rows = [r for r in key if r["checker_passed"].strip().lower() != "true"]
    failed = [jmap[r["id"]] for r in failed_rows]
    p = _shares(passed)
    p["wilson95_share_supported"] = wilson(p["supported"], p["n"])
    f = _shares(failed)
    f["over_blocking_share_supported"] = f["share_supported"]
    by_reason = defaultdict(Counter)
    for r in failed_rows:
        for why in sorted({w.split(":")[0].strip() for w in r["reasons"].split(";") if w.strip()}) or ["(none recorded)"]:
            by_reason[why][jmap[r["id"]]] += 1
    f["by_reason"] = {k: {"n": sum(c.values()), **{j: c.get(j, 0) for j in JUDGEMENTS}} for k, c in sorted(by_reason.items())}
    gate = bool(p["n"]) and p["supported"] / p["n"] >= 0.95 and p["contradicted"] == 0
    return {"checker_passed": p, "checker_failed": f, "gate_precision_ok": gate}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", required=True)
    ap.add_argument("--judgements", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = score(_read(a.key), _read(a.judgements))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    main()
