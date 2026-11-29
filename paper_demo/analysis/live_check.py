#!/usr/bin/env python3
"""Compare the deployed site with the offline engine on a fixed random sample of the eval queries.

    .venv/bin/python paper_demo/analysis/live_check.py --base-url https://carrec.onrender.com --n 50 --compare 20 \\
        --seed 1130 --pace 3 --out X.json [--dry-run]

1. draws n queries with random.Random(seed).sample from eval/queries.jsonl (all categories, file order);
2. cold-start probe: GET / every 5 s (up to 180 s) until HTTP 200, recording every status (a 503 is Render's wake page);
3. POST {base}/predict {"query": q} sequentially, `pace` seconds apart, 60 s timeout, wall-clock round trip per request;
4. for the first `compare` queries, runs the same query offline the way app.py's /predict route does
   (services.new_car_service.get_new_car_recommendations; df and categorical_mappings are unused on the default
   DATA_SOURCE=kb path and passed as None, make_json_safe as identity; DIFFERENCE: Flask's jsonify is not applied, so
   the offline side keeps whatever python types recommend() returns, which are already JSON-safe) and compares the top
   8 (Make, Model) in order, the top-level relaxation message (or null) and `ignored_terms`.
--dry-run skips all network and only builds the query list and the offline side. Standard library only for the network
part (urllib, User-Agent "carrec-demo-paper-check"). The JSON contains a start timestamp (UTC), the only non-deterministic field
besides the timings.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import io
import json
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, write_json  # noqa: E402

USER_AGENT = "carrec-demo-paper-check"
PROBE_INTERVAL_S, PROBE_MAX_S = 5, 180
REQUEST_TIMEOUT_S = 60
TOP_N = 8


def percentile(values, q: float):
    """Linear-interpolation percentile (q in 0..100) of a list of numbers; None for an empty list."""
    v = sorted(values)
    if not v:
        return None
    if len(v) == 1:
        return float(v[0])
    pos = (len(v) - 1) * q / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return float(v[lo] + (v[hi] - v[lo]) * (pos - lo))


def draw_queries(n: int, seed: int, path=None) -> list[dict]:
    path = Path(path) if path else ROOT / "eval" / "queries.jsonl"
    with path.open(encoding="utf-8") as fh:
        qs = [json.loads(line) for line in fh if line.strip()]
    return random.Random(seed).sample(qs, min(n, len(qs)))


def _request(url: str, data: bytes | None = None, timeout: float = REQUEST_TIMEOUT_S):
    """(status, body_bytes, elapsed_ms, error). status 0 = no HTTP response (timeout, DNS, refused)."""
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, body, (time.perf_counter() - t0) * 1000, None
    except urllib.error.HTTPError as exc:
        body = exc.read() if hasattr(exc, "read") else b""
        return exc.code, body, (time.perf_counter() - t0) * 1000, f"HTTP {exc.code}"
    except Exception as exc:  # timeouts, DNS, refused
        return 0, b"", (time.perf_counter() - t0) * 1000, f"{type(exc).__name__}: {exc}"


def cold_start_probe(base: str, interval=PROBE_INTERVAL_S, max_s=PROBE_MAX_S) -> dict:
    attempts, t0 = [], time.perf_counter()
    while True:
        status, _, ms, err = _request(base.rstrip("/") + "/", timeout=30)
        attempts.append({"status": status, "ms": round(ms, 1), "error": err,
                         "t_s": round(time.perf_counter() - t0, 1)})
        if status == 200:
            return {"ready": True, "seconds_to_200": round(time.perf_counter() - t0, 1), "attempts": attempts}
        if time.perf_counter() - t0 + interval > max_s:
            return {"ready": False, "seconds_to_200": None, "attempts": attempts}
        time.sleep(interval)


def summarise_response(resp: dict | None) -> dict | None:
    if not isinstance(resp, dict):
        return None
    recs = resp.get("recommendations") or []
    rel = resp.get("relaxation")
    return {"top8": [[c.get("Make"), c.get("Model")] for c in recs[:TOP_N]],
            "relaxation_message": rel.get("message") if isinstance(rel, dict) else None,
            "ignored_terms": list(resp.get("ignored_terms") or []),
            "data_as_of": resp.get("data_as_of")}


def offline_response(query: str) -> dict:
    """The /predict route's own call, offline (see the module docstring for the one difference)."""
    from services.new_car_service import get_new_car_recommendations
    with contextlib.redirect_stdout(io.StringIO()):
        return get_new_car_recommendations(user_query=query, df=None, categorical_mappings=None,
                                           app_root_path=str(ROOT), make_json_safe=lambda x: x, drop=None)


def compare_sides(live: dict | None, offline: dict) -> list[dict]:
    """Mismatches between the two summaries, each with both sides."""
    if live is None:
        return [{"field": "live_response", "live": None, "offline": offline["top8"]}]
    out = []
    for f in ("top8", "relaxation_message", "ignored_terms"):
        if live[f] != offline[f]:
            out.append({"field": f, "live": live[f], "offline": offline[f]})
    return out


def run(args) -> dict:
    base = args.base_url.rstrip("/")
    queries = draw_queries(args.n, args.seed)
    result = {"base_url": base, "n": len(queries), "compare": min(args.compare, len(queries)), "seed": args.seed,
              "pace_s": args.pace, "dry_run": bool(args.dry_run),
              "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
              "queries": [{"id": q["id"], "query": q["query"], "category": q["category"]} for q in queries]}
    live_summaries: dict[str, dict | None] = {}
    if args.dry_run:
        result["cold_start"] = None
        result["requests"] = []
        result["latency"] = None
        result["data_as_of_live"] = None
    else:
        result["cold_start"] = cold_start_probe(base)
        reqs = []
        for i, q in enumerate(queries):
            if i:
                time.sleep(args.pace)
            status, body, ms, err = _request(base + "/predict", json.dumps({"query": q["query"]}).encode("utf-8"))
            ok = status == 200
            parsed = None
            if ok:
                try:
                    parsed = json.loads(body.decode("utf-8"))
                except ValueError:
                    ok, err = False, "invalid JSON"
            reqs.append({"id": q["id"], "status": status, "ms": round(ms, 1), "ok": ok, "error": err})
            live_summaries[q["id"]] = summarise_response(parsed) if ok else None
            if i == 0 and ok:
                result["data_as_of_live"] = (parsed or {}).get("data_as_of")
        result["requests"] = reqs
        ok_ms = [r["ms"] for r in reqs if r["ok"]]
        result["latency"] = {"n_ok": len(ok_ms), "n_errors": len(reqs) - len(ok_ms),
                             "p50_ms": percentile(ok_ms, 50), "p95_ms": percentile(ok_ms, 95),
                             "max_ms": max(ok_ms) if ok_ms else None}
        result.setdefault("data_as_of_live", None)
    comparisons = []
    for q in queries[:result["compare"]]:
        off = summarise_response(offline_response(q["query"]))
        entry = {"id": q["id"], "query": q["query"], "offline": off}
        if not args.dry_run:
            live = live_summaries.get(q["id"])
            entry["live"] = live
            entry["mismatches"] = compare_sides(live, off)
        comparisons.append(entry)
    result["comparisons"] = comparisons
    result["data_as_of_offline"] = comparisons[0]["offline"]["data_as_of"] if comparisons else None
    if not args.dry_run:
        result["n_compared_with_mismatch"] = sum(1 for c in comparisons if c["mismatches"])
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", default="https://carrec.onrender.com")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--compare", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1130)
    ap.add_argument("--pace", type=float, default=3.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dry-run", action="store_true", help="no network: build the query list and the offline side only")
    args = ap.parse_args(argv)
    # offline side must be rules-only
    import os
    for var in ("LLM_PARSER", "RAG_EXPLAIN"):
        os.environ.pop(var, None)
    res = run(args)
    write_json(args.out, res)
    print(f"{res['n']} queries drawn (seed {res['seed']}), {res['compare']} compared offline")
    if args.dry_run:
        print("dry run: no network used")
        print(f"offline data_as_of: {res['data_as_of_offline']}")
    else:
        cs = res["cold_start"]
        print(f"cold start: ready={cs['ready']} after {cs['seconds_to_200']} s; statuses "
              f"{[a['status'] for a in cs['attempts']]}")
        lat = res["latency"]
        print(f"latency ms: p50 {lat['p50_ms']} p95 {lat['p95_ms']} max {lat['max_ms']}; ok {lat['n_ok']}, errors {lat['n_errors']}")
        print(f"data_as_of live {res['data_as_of_live']} offline {res['data_as_of_offline']}")
        print(f"compared {res['compare']}: {res['n_compared_with_mismatch']} with a mismatch")
        for c in res["comparisons"]:
            for m in c["mismatches"]:
                print(f"  MISMATCH {c['id']} {m['field']}: live {m['live']} | offline {m['offline']}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
