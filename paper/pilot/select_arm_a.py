"""Select the pilot arm-A subset: 20 core queries x {ungrounded, grounded}, lakh phrasing only (40 prompts).

Composition: 4 single_infeasible, 10 combination_infeasible (>= 5 of them minimal), 6 feasible_control.
Within each category the picks are stratified by body type: each body type gets a share proportional to its count
in that category (largest remainder, ties by seeded order), then queries are sampled within it with the seed.
Combinations draw 5 from the minimal pool first, then 5 from all remaining combinations.
Phrasing: the lakh variant for queries with a budget; "na" (the single surface) for queries without one.
No numeric-phrasing prompt is included.

Usage: python3 paper/pilot/select_arm_a.py   -> paper/data/prompts_pilot_armA.jsonl + prompts_pilot_armA.meta.json
Reads only queries_v0.jsonl and prompts_v0.jsonl; rows are copied verbatim from prompts_v0.jsonl.
"""
import hashlib
import json
import os
import random
from collections import Counter

PAPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(PAPER_DIR, "data")
QUERIES = os.path.join(DATA, "queries_v0.jsonl")
PROMPTS = os.path.join(DATA, "prompts_v0.jsonl")
OUT = os.path.join(DATA, "prompts_pilot_armA.jsonl")
META = os.path.join(DATA, "prompts_pilot_armA.meta.json")
SEED = 42
COUNTS = {"single_infeasible": 4, "combination_infeasible": 10, "feasible_control": 6}
MIN_MINIMAL = 5
CONDITIONS = ("ungrounded", "grounded")


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def allocate(pool, n, rng):
    """Proportional allocation of n picks over body types (largest remainder; ties broken by seeded order)."""
    by_body = Counter(q["constraints"]["body_type"] for q in pool)
    bodies = sorted(by_body)
    rng.shuffle(bodies)
    total = len(pool)
    quota = {b: n * by_body[b] // total for b in bodies}
    remainder = sorted(bodies, key=lambda b: -(n * by_body[b] % total))  # stable sort keeps the seeded tie order
    for b in remainder[: n - sum(quota.values())]:
        quota[b] += 1
    return {b: min(quota[b], by_body[b]) for b in bodies}


def stratified_sample(pool, n, rng):
    if n > len(pool):
        raise SystemExit(f"STOP: need {n} queries but the pool has {len(pool)}")
    quota = allocate(pool, n, rng)
    picked = []
    for body in sorted(quota):
        members = sorted((q for q in pool if q["constraints"]["body_type"] == body), key=lambda q: q["query_id"])
        picked += rng.sample(members, quota[body])
    return sorted(picked, key=lambda q: q["query_id"])


def select(queries, seed=SEED):
    rng = random.Random(seed)
    by_type = {t: [q for q in queries if q["type"] == t] for t in COUNTS}
    chosen = {
        "single_infeasible": stratified_sample(by_type["single_infeasible"], COUNTS["single_infeasible"], rng),
        "feasible_control": stratified_sample(by_type["feasible_control"], COUNTS["feasible_control"], rng),
    }
    combos = by_type["combination_infeasible"]
    minimal = stratified_sample([q for q in combos if q["minimal"]], MIN_MINIMAL, rng)
    taken = {q["query_id"] for q in minimal}
    rest = stratified_sample([q for q in combos if q["query_id"] not in taken],
                             COUNTS["combination_infeasible"] - MIN_MINIMAL, rng)
    chosen["combination_infeasible"] = sorted(minimal + rest, key=lambda q: q["query_id"])
    return chosen


def build(seed=SEED):
    queries = load_jsonl(QUERIES)
    prompts = load_jsonl(PROMPTS)
    chosen = select(queries, seed)
    rows = []
    for qtype in COUNTS:
        for q in chosen[qtype]:
            phrasing = "na" if q["phrasing_na"] else "lakh"
            for cond in CONDITIONS:
                (row,) = [p for p in prompts
                          if p["query_id"] == q["query_id"] and p["condition"] == cond and p["phrasing"] == phrasing]
                rows.append(row)
    meta = {
        "seed": seed,
        "generator": "paper/pilot/select_arm_a.py",
        "design": {"counts": COUNTS, "min_minimal_combinations": MIN_MINIMAL, "conditions": list(CONDITIONS),
                   "phrasing": "lakh where a budget exists, else na (single surface); never numeric",
                   "stratification": "proportional by body type within each category"},
        "query_ids": {t: [q["query_id"] for q in chosen[t]] for t in COUNTS},
        "minimal_combination_ids": [q["query_id"] for q in chosen["combination_infeasible"] if q["minimal"]],
        "body_types": {t: dict(Counter(q["constraints"]["body_type"] for q in chosen[t])) for t in COUNTS},
        "n_prompts": len(rows),
        "sources": {"queries_v0.jsonl": sha256_file(QUERIES), "prompts_v0.jsonl": sha256_file(PROMPTS)},
    }
    return rows, meta


def main():
    rows, meta = build()
    with open(OUT, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta["output_sha256"] = sha256_file(OUT)
    with open(META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"wrote {len(rows)} prompts to {OUT} (seed {meta['seed']})")
    for t, ids in meta["query_ids"].items():
        print(f"  {t}: {' '.join(ids)}  bodies={meta['body_types'][t]}")
    print(f"  minimal combinations: {' '.join(meta['minimal_combination_ids'])}")


if __name__ == "__main__":
    main()
