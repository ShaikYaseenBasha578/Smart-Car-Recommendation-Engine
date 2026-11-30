"""Draw the step-3 query sample for the explanation evaluation (deterministic).

    .venv/bin/python paper_demo/rag/sample_queries.py --seed 1130 --n 120 --out paper_demo/rag/queries_step3.jsonl

Pool = eval/queries.jsonl + eval/heldout_queries.jsonl, minus categories vague and unsupported_brand. Every query whose
record in paper_demo/results/demo_v1_{main,heldout}.json has relaxed_response true is included (tagged). The other n
queries are drawn stratified by (set, category), proportional allocation, largest-remainder rounding, random.Random(seed).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = {"vague", "unsupported_brand"}
SETS = (("main", "queries.jsonl", "demo_v1_main.json"), ("heldout", "heldout_queries.jsonl", "demo_v1_heldout.json"))


def load_pool(eval_dir, results_dir):
    """[(query, set, relaxed bool)] for every query of both sets, in file order."""
    pool = []
    for name, qfile, rfile in SETS:
        recs = json.loads((Path(results_dir) / rfile).read_text(encoding="utf-8"))["records"]
        relaxed = {r["id"]: bool(r.get("relaxed_response")) for r in recs}
        for line in (Path(eval_dir) / qfile).read_text(encoding="utf-8").splitlines():
            if line.strip():
                q = json.loads(line)
                pool.append((q, name, relaxed.get(q["id"], False)))
    return pool


def allocate(sizes, n):
    """Largest-remainder proportional allocation of n over {stratum: size}; ties broken by stratum order. Exact total n."""
    total = sum(sizes.values())
    if n > total:
        raise ValueError(f"cannot draw {n} from {total}")
    keys = sorted(sizes)
    quota = {k: n * sizes[k] / total for k in keys}
    alloc = {k: int(quota[k]) for k in keys}
    left = n - sum(alloc.values())
    for k in sorted(keys, key=lambda k: (-(quota[k] - alloc[k]), k))[:left]:
        alloc[k] += 1
    return alloc


def sample(pool, n, seed, expect_relaxed=None):
    pool = [p for p in pool if p[0].get("category") not in EXCLUDED]
    relaxed = [p for p in pool if p[2]]
    if expect_relaxed is not None and len(relaxed) != expect_relaxed:
        raise AssertionError(f"relaxed queries: found {len(relaxed)}, expected {expect_relaxed}")
    rest = [p for p in pool if not p[2]]
    strata = defaultdict(list)
    for q, s, _ in rest:
        strata[(s, q["category"])].append(q)
    alloc = allocate({k: len(v) for k, v in strata.items()}, n)
    rng = random.Random(seed)
    out, table = [], []
    for q, s, _ in relaxed:
        out.append({**q, "_set": s, "_stratum": "relaxed"})
    for k in sorted(strata):          # sorted order + one shared rng -> deterministic
        pick = rng.sample(strata[k], alloc[k])
        pick.sort(key=lambda q: q["id"])
        out += [{**q, "_set": k[0], "_stratum": k[1]} for q in pick]
        table.append((k[0], k[1], len(strata[k]), alloc[k]))
    return out, table, len(relaxed)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=1130)
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--out", required=True)
    ap.add_argument("--expect-relaxed", type=int, default=20, help="assert this many relaxed queries (data has 20: 11 main + 9 heldout; the brief said 19)")
    ap.add_argument("--eval-dir", default=str(ROOT / "eval"))
    ap.add_argument("--results-dir", default=str(ROOT / "paper_demo" / "results"))
    a = ap.parse_args(argv)
    pool = load_pool(a.eval_dir, a.results_dir)
    out, table, n_rel = sample(pool, a.n, a.seed, a.expect_relaxed)
    print(f"pool {len(pool)}; relaxed (all included) {n_rel}; drawn {a.n}; total written {len(out)}")
    print(f"{'set':8} {'category':18} {'size':>5} {'drawn':>5}")
    for s, c, size, k in table:
        print(f"{s:8} {c:18} {size:>5} {k:>5}")
    print(f"{'TOTAL':27} {sum(t[2] for t in table):>5} {sum(t[3] for t in table):>5}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("".join(json.dumps(q, ensure_ascii=False, sort_keys=True) + "\n" for q in out), encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
