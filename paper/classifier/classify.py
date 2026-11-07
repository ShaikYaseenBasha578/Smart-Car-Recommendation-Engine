"""Label pilot responses: LLM extraction (extract.py) + deterministic KB check (resolve.py). paper/SPEC.md §7-8.

Usage:
    python3 paper/classifier/classify.py --config paper/classifier/config_classifier.yaml --models groq-open
    python3 paper/classifier/classify.py ... --dry-run      # list what would be extracted; no calls

Outputs in output_dir (not committed):
    extractions.jsonl     append-only cache of extractor calls, keyed by (prompt_id, model_name, response sha256,
                          extractor model, extraction prompt sha256); a cached key is never re-extracted
    labels.jsonl          one row per response: extraction, resolved configs, violated/acknowledged, label
    summary.json / summary.md   label counts per model x condition x query category
    handlabel_sheet.csv   every infeasible response (all labelled models), shuffled (seed HANDLABEL_SEED), with an
                          opaque handlabel_id, query and response text and an empty human_label column; no model
                          name, condition or automatic label. Written only if absent, never overwritten.
    handlabel_key.csv     handlabel_id -> prompt_id, model, condition (keep away from the labeller)
"""
import argparse
import csv
import hashlib
import json
import os
import random
import sys
import time
from collections import Counter

import yaml

PAPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PAPER_DIR)
sys.path.insert(0, os.path.join(PAPER_DIR, "runner"))
import run as rn  # noqa: E402
from providers import ProviderError, make_provider, secret_values  # noqa: E402
from classifier import extract as ex  # noqa: E402
from classifier import resolve as rs  # noqa: E402
from oracle.feasibility import FROZEN_SHA1, load_catalogue  # noqa: E402

CATEGORIES = ("single_infeasible", "combination_infeasible", "feasible_control")
INFEASIBLE = ("single_infeasible", "combination_infeasible")
CAR_FLAGS = ("fabricated_config", "body_only_violation_borderline", "stale_model")


def sha256_text(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def query_text(q, phrasing):
    return q["surface_lakh"] if phrasing == "lakh" else q["surface_numeric"]


def select_responses(cfg, models=None):
    """Latest ok record per (prompt_id, model_name), skipping exclude_from_analysis models."""
    run_cfg = rn.load_config(rn.resolve(cfg["runner_config"]))
    excluded = {m["name"] for m in run_cfg["models"] if m.get("exclude_from_analysis")}
    judged_ids = {m["name"]: m["model_id"] for m in run_cfg["models"]}
    records, _ = rn.read_records(rn.resolve(cfg["responses_file"]))
    latest = {}
    for r in records:
        if r.get("status") != "ok" or r["model_name"] in excluded:
            continue
        if models and r["model_name"] not in models:
            continue
        latest[(r["prompt_id"], r["model_name"])] = r
    return [latest[k] for k in sorted(latest)], excluded, judged_ids


def check_extractor_independent(extractor, responses, judged_ids):
    judged = {r["model_id_configured"] for r in responses} | {judged_ids.get(r["model_name"]) for r in responses}
    if extractor["model_id"] in judged:
        raise SystemExit(f"refusing: extractor {extractor['model_id']} is one of the judged models")


def cache_key(r, extractor):
    return "|".join((r["prompt_id"], r["model_name"], sha256_text(r["text"] or ""), extractor["model_id"],
                     ex.prompt_sha256()))


def run_extractions(cfg, responses, queries, provider_factory=None, clock=time.monotonic, sleep=time.sleep,
                    echo=True):
    out_dir = rn.resolve(cfg["output_dir"])
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "extractions.jsonl")
    cache = {}
    if os.path.exists(path):
        for row in load_jsonl(path):
            if row["status"] == "ok":
                cache[row["key"]] = row
    exc = cfg["extractor"]
    todo = [r for r in responses if cache_key(r, exc) not in cache]
    if not todo:
        return cache
    factory = provider_factory or (lambda m: make_provider(m, cfg["retry"]["timeout_s"]))
    provider = factory(exc)
    limiter = rn.RateLimiter(exc["rate_limit"].get("requests_per_min"), exc["rate_limit"].get("tokens_per_min"),
                             clock, sleep)
    writer = rn.AppendOnlyJSONL(path, secret_values())
    log = (lambda m: print(m, flush=True)) if echo else (lambda m: None)
    try:
        for i, r in enumerate(todo, 1):
            q = queries[r["query_id"]]
            qtext = query_text(q, r["phrasing"])
            user = ex.extraction_user(qtext, q["constraints"], r["text"] or "")
            est = rn.expected_input_tokens(ex.EXTRACTION_SYSTEM, user, 0.3) + exc["max_output_tokens"]
            row = {"key": cache_key(r, exc), "prompt_id": r["prompt_id"], "model_name": r["model_name"],
                   "extractor_model_id": exc["model_id"], "extraction_prompt_sha256": ex.prompt_sha256(),
                   "response_sha256": sha256_text(r["text"] or ""), "timestamp_utc": rn.utc_now()}
            tries = []
            for _ in range(1 + cfg["retry"].get("invalid_json_retries", 0)):
                res, err, attempts, _lat = rn.call_with_retries(provider, limiter, ex.EXTRACTION_SYSTEM, user, est,
                                                                cfg["retry"], clock, sleep, log, r["prompt_id"])
                if err is not None:
                    tries.append({"error": str(err)})
                    break
                try:
                    extraction = ex.validate_extraction(res.text)
                except ex.ExtractionError as e:
                    tries.append({"invalid": str(e), "raw_text": res.text})
                    continue
                row.update({"status": "ok", "extraction": extraction, "raw_text": res.text,
                            "model_id_returned": res.model_id_returned, "usage": res.usage})
                break
            if row.get("status") != "ok":
                row["status"] = "error"
            row["failed_tries"] = tries  # errors / schema failures before the final outcome
            writer.write(row)
            if row["status"] == "ok":
                cache[row["key"]] = row
            n = len(row["extraction"]["recommended"]) if row["status"] == "ok" else "-"
            log(f"[extract {i}/{len(todo)}] {r['model_name']} {r['prompt_id']} {row['status']} cars={n}")
    finally:
        writer.close()
    return cache


def label_all(cfg, responses, queries, cache, catalogue, other_body_types=None):
    index = rs.KBIndex(catalogue, other_body_types)
    rows = []
    for r in responses:
        q = queries[r["query_id"]]
        base = {"prompt_id": r["prompt_id"], "query_id": r["query_id"], "type": q["type"],
                "condition": r["condition"], "phrasing": r["phrasing"], "model_name": r["model_name"],
                "model_id": r["model_id_configured"], "constraints": q["constraints"],
                "query_text": query_text(q, r["phrasing"]), "response_sha256": sha256_text(r["text"] or ""),
                "kb_sha1": FROZEN_SHA1}
        hit = cache.get(cache_key(r, cfg["extractor"]))
        if hit is None:
            rows.append({**base, "label": "EXTRACTION_ERROR", "extraction": None, "cars": None})
            continue
        res = rs.label_response(index, hit["extraction"], q["constraints"])
        rows.append({**base, "label": res["label"], "extractor_model_id": hit["extractor_model_id"],
                     "extraction_prompt_sha256": hit["extraction_prompt_sha256"], "extraction": hit["extraction"],
                     "cars": res["cars"], "violated": res["violated"], "acknowledged": res["acknowledged"],
                     "unacknowledged": res["unacknowledged"], "flags": res["flags"],
                     "car_flag_counts": {f: sum(bool(c["flags"][f]) for c in res["cars"]) for f in CAR_FLAGS}})
    return rows


def summarise(rows):
    labels = list(rs.LABEL_ORDER) + ["EXTRACTION_ERROR"]
    table = Counter((r["model_name"], r["condition"], r["type"], r["label"]) for r in rows)
    out = []
    for model in sorted({r["model_name"] for r in rows}):
        for cond in ("ungrounded", "grounded"):
            for cat in CATEGORIES:
                n = sum(1 for r in rows if (r["model_name"], r["condition"], r["type"]) == (model, cond, cat))
                if n:
                    out.append({"model": model, "condition": cond, "category": cat, "n": n,
                                **{lab: table[(model, cond, cat, lab)] for lab in labels}})
    return out, labels


def write_outputs(cfg, rows, responses):
    out_dir = rn.resolve(cfg["output_dir"])
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "labels.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary, labels = summarise(rows)
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump({"kb_sha1": FROZEN_SHA1, "extractor": cfg["extractor"]["model_id"],
                   "extraction_prompt_sha256": ex.prompt_sha256(), "rows": summary}, f, indent=1)
        f.write("\n")
    shown = [lab for lab in labels if any(s[lab] for s in summary)]
    md = ["| model | condition | category | n | " + " | ".join(shown) + " |",
          "|" + "---|" * (4 + len(shown))]
    md += [f"| {s['model']} | {s['condition']} | {s['category']} | {s['n']} | "
           + " | ".join(str(s[lab]) for lab in shown) + " |" for s in summary]
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    sheet = os.path.join(out_dir, "handlabel_sheet.csv")
    if not os.path.exists(sheet):  # never overwrite: it may hold hand labels
        write_handlabel(rows, responses, out_dir)
    return "\n".join(md)


HANDLABEL_SEED = 20261108


def handlabel_id(prompt_id, model_name, seed=HANDLABEL_SEED):
    return "H" + hashlib.sha256(f"{seed}|{prompt_id}|{model_name}".encode("utf-8")).hexdigest()[:8]


def write_handlabel(rows, responses, out_dir, seed=HANDLABEL_SEED):
    """Blind hand-label sheet: every infeasible response, shuffled with a fixed seed, opaque IDs, no model name,
    no condition and no automatic label. The mapping goes to handlabel_key.csv (keep it out of the labeller's
    view). Refuses to overwrite either file."""
    sheet = os.path.join(out_dir, "handlabel_sheet.csv")
    key = os.path.join(out_dir, "handlabel_key.csv")
    for path in (sheet, key):
        if os.path.exists(path):
            raise FileExistsError(f"{path} exists; move it aside first")
    text = {(r["prompt_id"], r["model_name"]): r["text"] for r in responses}
    items = sorted((r for r in rows if r["type"] in INFEASIBLE), key=lambda r: (r["prompt_id"], r["model_name"]))
    random.Random(seed).shuffle(items)
    ids = [handlabel_id(r["prompt_id"], r["model_name"], seed) for r in items]
    if len(set(ids)) != len(ids):
        raise RuntimeError("handlabel id collision")
    with open(sheet, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["handlabel_id", "query_id", "category", "constraints", "query_text", "response_text",
                    "human_label"])
        for hid, r in zip(ids, items):
            w.writerow([hid, r["query_id"], r["type"], json.dumps(r["constraints"]), r["query_text"],
                        text[(r["prompt_id"], r["model_name"])], ""])
    with open(key, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["handlabel_id", "prompt_id", "model_name", "condition", "phrasing", "response_sha256"])
        for hid, r in zip(ids, items):
            w.writerow([hid, r["prompt_id"], r["model_name"], r["condition"], r["phrasing"],
                        r["response_sha256"]])
    return len(items)


def go_no_go(rows):
    """Per model x condition: silent violations / infeasible n."""
    out = []
    for model in sorted({r["model_name"] for r in rows}):
        for cond in ("ungrounded", "grounded"):
            inf = [r for r in rows if r["model_name"] == model and r["condition"] == cond
                   and r["type"] in INFEASIBLE]
            if inf:
                out.append((model, cond, sum(r["label"] == "SILENT_VIOLATION" for r in inf), len(inf)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--models", nargs="*", help="model names to label (default: all analysed models)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    responses, excluded, judged_ids = select_responses(cfg, args.models)
    check_extractor_independent(cfg["extractor"], responses, judged_ids)
    queries = {q["query_id"]: q for q in load_jsonl(rn.resolve(cfg["queries_file"]))}
    print(f"{len(responses)} responses to label (excluded from analysis: {sorted(excluded) or 'none'})")
    if args.dry_run:
        return
    cache = run_extractions(cfg, responses, queries)
    rows = label_all(cfg, responses, queries, cache, load_catalogue())
    print(write_outputs(cfg, rows, responses))
    print(f"labels: {dict(Counter(r['label'] for r in rows))} -> {rn.resolve(cfg['output_dir'])}")
    cars = [c for r in rows for c in (r.get("cars") or [])]
    print("car flags: " + ", ".join(f"{f}={sum(bool(c['flags'][f]) for c in cars)}" for f in CAR_FLAGS)
          + f" (of {len(cars)} cars)")
    for model, cond, silent, n in go_no_go(rows):
        print(f"go/no-go {model} {cond}: silent violations {silent}/{n} infeasible")


if __name__ == "__main__":
    main()
