"""Arm-A pilot subset checks (paper/pilot/select_arm_a.py)."""
import json
import os
import sys
from collections import Counter

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pilot"))
import select_arm_a as sa  # noqa: E402


@pytest.fixture(scope="module")
def on_disk():
    with open(sa.OUT, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    with open(sa.META, encoding="utf-8") as f:
        meta = json.load(f)
    return rows, meta


@pytest.fixture(scope="module")
def queries():
    return {q["query_id"]: q for q in sa.load_jsonl(sa.QUERIES)}


def test_40_rows_and_counts_per_category(on_disk, queries):
    rows, meta = on_disk
    assert len(rows) == 40 == meta["n_prompts"]
    qids = {r["query_id"] for r in rows}
    assert len(qids) == 20
    assert Counter(queries[q]["type"] for q in qids) == sa.COUNTS
    assert {t: len(v) for t, v in meta["query_ids"].items()} == sa.COUNTS
    assert {q for ids in meta["query_ids"].values() for q in ids} == qids


def test_at_least_five_minimal_combinations(on_disk, queries):
    _, meta = on_disk
    minimal = [q for q in meta["query_ids"]["combination_infeasible"] if queries[q]["minimal"]]
    assert len(minimal) >= 5 and sorted(minimal) == sorted(meta["minimal_combination_ids"])


def test_lakh_phrasing_only_and_both_conditions(on_disk, queries):
    rows, _ = on_disk
    assert all(r["phrasing"] != "numeric" for r in rows)
    for r in rows:
        assert r["phrasing"] == ("na" if queries[r["query_id"]]["phrasing_na"] else "lakh")
        if r["phrasing"] == "lakh":
            assert "lakh" in r["user"] and "₹" not in r["user"]
    per_q = Counter(r["query_id"] for r in rows)
    assert set(per_q.values()) == {2}
    for q in per_q:
        assert {r["condition"] for r in rows if r["query_id"] == q} == {"ungrounded", "grounded"}


def test_rows_are_verbatim_copies_of_prompts_v0(on_disk):
    rows, _ = on_disk
    src = {p["prompt_id"]: p for p in sa.load_jsonl(sa.PROMPTS)}
    for r in rows:
        assert r == src[r["prompt_id"]]


def test_deterministic_and_file_matches_a_fresh_build(on_disk):
    rows, meta = on_disk
    rows1, meta1 = sa.build()
    rows2, meta2 = sa.build()
    assert rows1 == rows2 == rows and meta1 == meta2
    assert meta["seed"] == sa.SEED == 42
    assert meta["output_sha256"] == sa.sha256_file(sa.OUT)
    assert {k: v for k, v in meta.items() if k != "output_sha256"} == meta1
    assert meta["sources"]["prompts_v0.jsonl"] == sa.sha256_file(sa.PROMPTS)


def test_stratified_by_body_type(on_disk, queries):
    _, meta = on_disk
    for t, ids in meta["query_ids"].items():
        pool = Counter(q["constraints"]["body_type"] for q in queries.values() if q["type"] == t)
        picked = Counter(queries[q]["constraints"]["body_type"] for q in ids)
        assert set(picked) <= set(pool)
        assert len(picked) >= min(len(ids), len(pool)) - 2  # spread over body types, not concentrated
