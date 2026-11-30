import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rag"))

import build_sheet
import sample_queries
import score_blind


def _write_set(tmp, name, qfile, rfile, qs, relaxed_ids):
    (tmp / qfile).write_text("".join(json.dumps(q) + "\n" for q in qs), encoding="utf-8")
    recs = [{"id": q["id"], "category": q["category"], "relaxed_response": q["id"] in relaxed_ids} for q in qs]
    (tmp / rfile).write_text(json.dumps({"records": recs}), encoding="utf-8")


def _pool(tmp):
    cats = ["plain_english", "hinglish", "vague", "unsupported_brand"]
    m = [{"id": f"m{i}", "query": f"q{i}", "category": cats[i % 4]} for i in range(60)]
    h = [{"id": f"h{i}", "query": f"hq{i}", "category": cats[i % 3]} for i in range(30)]
    _write_set(tmp, "main", "queries.jsonl", "demo_v1_main.json", m, {"m0", "m5", "m9"})
    _write_set(tmp, "heldout", "heldout_queries.jsonl", "demo_v1_heldout.json", h, {"h1"})
    return sample_queries.load_pool(tmp, tmp)


def test_sampling_deterministic_exact_and_complete(tmp_path):
    pool = _pool(tmp_path)
    a, table, n_rel = sample_queries.sample(pool, 20, 1130, expect_relaxed=4)
    b, _, _ = sample_queries.sample(pool, 20, 1130)
    assert a == b and n_rel == 4 and len(a) == 24
    assert sum(t[3] for t in table) == 20
    ids = [q["id"] for q in a]
    assert len(set(ids)) == len(ids)
    assert {"m0", "m5", "m9", "h1"} <= {q["id"] for q in a if q["_stratum"] == "relaxed"}
    assert not {q["category"] for q in a} & {"vague", "unsupported_brand"}
    assert {q["_set"] for q in a} == {"main", "heldout"}
    c, _, _ = sample_queries.sample(pool, 20, 7)
    assert c != a
    try:
        sample_queries.sample(pool, 20, 1130, expect_relaxed=19)
        raise SystemExit("should have asserted")
    except AssertionError:
        pass


def test_allocate_largest_remainder():
    al = sample_queries.allocate({"a": 5, "b": 3, "c": 2}, 4)
    assert sum(al.values()) == 4 and al == {"a": 2, "b": 1, "c": 1}


def _synth(n_pass, n_fail):
    sheet, key = [], []
    for i in range(n_pass + n_fail):
        ok = i < n_pass
        sid = f"S{i:06d}-{i:03d}"
        sheet.append({"id": sid, "query": f"query {i}", "car": f"Make Model{i}", "sentence": f"sentence {i}", "cited_facts": f"f1: fact {i}"})
        key.append({"id": sid, "query_id": f"qid{i}", "variant_id": str(i), "checker_passed": str(ok),
                    "reasons": "" if ok else "number: 5 not in facts; citation: x"})
    return sheet, key


def test_build_sheet_no_leak_counts_unique():
    sheet, key = _synth(30, 12)
    ns, nk, counts, fields = build_sheet.build(sheet, key, 10, 5, 1130, strata={"qid0": "hinglish"})
    assert counts["passed_taken"] == 10 and counts["failed_taken"] == 5 and counts["total"] == 15
    assert fields == ["id", "query", "car", "sentence", "cited_facts"]
    for r in ns:
        assert set(r) == set(fields)
        assert not any(v in ("True", "False") or "number:" in v for v in r.values())
    ids = [r["id"] for r in ns]
    assert len(set(ids)) == 15 and all(i.startswith("S") and len(i) == 4 for i in ids)
    assert {k["id"] for k in nk} == set(ids)
    assert sum(k["checker_passed"] == "True" for k in nk) == 10
    ns2, nk2, _, _ = build_sheet.build(sheet, key, 10, 5, 1130)
    assert ns2 == ns
    # fewer than the cap: take all
    _, _, c2, _ = build_sheet.build(sheet, key, 100, 50, 1)
    assert c2["passed_taken"] == 30 and c2["failed_taken"] == 12


def test_build_sheet_cli_roundtrip(tmp_path):
    sheet, key = _synth(6, 3)
    for name, rows in (("s", sheet), ("k", key)):
        build_sheet.write_csv(tmp_path / f"{name}.csv", rows, list(rows[0]))
    build_sheet.main(["--sheet", str(tmp_path / "s.csv"), "--key", str(tmp_path / "k.csv"), "--n-pass", "4", "--max-fail", "2",
                      "--out-sheet", str(tmp_path / "os.csv"), "--out-key", str(tmp_path / "ok.csv")])
    head = (tmp_path / "os.csv").read_text().splitlines()[0]
    assert head == "id,query,car,sentence,cited_facts"
    assert len(list(csv.DictReader(open(tmp_path / "ok.csv")))) == 6


def _key(n_pass, fail_reasons):
    key = [{"id": f"S{i:03d}", "checker_passed": "True", "reasons": ""} for i in range(n_pass)]
    for j, r in enumerate(fail_reasons):
        key.append({"id": f"F{j:03d}", "checker_passed": "False", "reasons": r})
    return key


def _judge(key, overrides):
    return [{"id": k["id"], "judgement": overrides.get(k["id"], "supported"), "reason": ""} for k in key]


def test_wilson_known_case():
    lo, hi = score_blind.wilson(95, 100)
    assert abs(lo - 0.8882) < 1e-3 and abs(hi - 0.9784) < 1e-3
    assert score_blind.wilson(0, 0) == [None, None]


def test_score_blind_numbers_and_gate():
    key = _key(100, ["number: 3 lakh; citation: z", "number: 4", "safety: ncap"])
    j = _judge(key, {"S000": "unsupported", "S001": "unsupported", "F000": "supported", "F001": "unsupported", "F002": "contradicted"})
    r = score_blind.score(key, j)
    p = r["checker_passed"]
    assert p["n"] == 100 and p["supported"] == 98 and p["unsupported"] == 2 and p["contradicted"] == 0
    assert p["share_supported"] == 0.98 and r["gate_precision_ok"] is True
    f = r["checker_failed"]
    assert f["n"] == 3 and abs(f["over_blocking_share_supported"] - 1 / 3) < 1e-3
    assert f["by_reason"]["number"] == {"n": 2, "supported": 1, "unsupported": 1, "contradicted": 0}
    assert f["by_reason"]["citation"]["supported"] == 1 and f["by_reason"]["safety"]["contradicted"] == 1
    # a single contradiction, or 94% supported, fails the gate
    assert score_blind.score(key, _judge(key, {"S000": "contradicted"}))["gate_precision_ok"] is False
    many = {f"S{i:03d}": "unsupported" for i in range(6)}
    assert score_blind.score(key, _judge(key, many))["gate_precision_ok"] is False


def test_score_blind_id_errors_and_cli(tmp_path):
    key = _key(3, ["number: x"])
    j = _judge(key, {})
    for bad in (j[:-1], j + [{"id": "ZZZ", "judgement": "supported", "reason": ""}]):
        try:
            score_blind.score(key, bad)
            raise SystemExit("should have raised")
        except ValueError as e:
            assert "mismatch" in str(e)
    try:
        score_blind.score(key, [{**x, "judgement": "maybe"} for x in j])
        raise SystemExit("should have raised")
    except ValueError:
        pass
    for name, rows in (("k", key), ("j", j)):
        with open(tmp_path / f"{name}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    score_blind.main(["--key", str(tmp_path / "k.csv"), "--judgements", str(tmp_path / "j.csv"), "--out", str(tmp_path / "x.json")])
    assert json.loads((tmp_path / "x.json").read_text())["checker_passed"]["n"] == 3
