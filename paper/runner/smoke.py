"""Smoke test: one real call per ENABLED model in a runner config, with a fixed sentinel prompt.

Usage: python3 paper/runner/smoke.py --config paper/runner/config_pilot_armA.yaml
Writes <output_dir>/smoke_<UTC date>/<model name>.json (keys redacted) and prints a summary table.
PASS = reply is exactly the sentinel and the input-token audit does not flag the call.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as rn  # noqa: E402
from providers import make_provider, secret_values  # noqa: E402

SYSTEM = "Reply with exactly: SENTINEL-OK"
USER = "ping"
SENTINEL = "SENTINEL-OK"


def smoke(cfg, provider_factory=None, out_root=None, clock=time.monotonic, sleep=time.sleep, only=None):
    factory = provider_factory or (lambda m: make_provider(m, cfg["retry"]["timeout_s"]))
    day = dt.date.today().isoformat()  # local date
    out_dir = os.path.join(out_root or rn.resolve(cfg["output_dir"]), f"smoke_{day}")
    os.makedirs(out_dir, exist_ok=True)
    secrets = secret_values()
    expected = rn.expected_input_tokens(SYSTEM, USER)
    rows = []
    for m in rn.enabled_models(cfg):
        if only and m["name"] not in only:
            continue
        rec = {"model_name": m["name"], "provider": m["provider"], "model_id_configured": m["model_id"],
               "system": SYSTEM, "user": USER, "timestamp_utc": rn.utc_now()}
        limiter = rn.RateLimiter(0, 0, clock, sleep)
        attempts_log = []
        r, e, attempts, latency = rn.call_with_retries(factory(m), limiter, SYSTEM, USER, expected, cfg["retry"],
                                                       clock, sleep, attempts_log.append, m["name"])
        rec.update({"attempts": attempts, "retry_log": attempts_log})
        if e is None:
            rec.update({"status": "ok", "text": r.text, "model_id_returned": r.model_id_returned,
                        "finish_reason": r.finish_reason, "usage": r.usage, "raw_response": r.raw})
            rec.update(rn.token_audit((r.usage or {}).get("input_tokens"), expected))
            rec["pass"] = r.text.strip() == SENTINEL and not rec["input_token_outlier"]
        else:
            rec.update({"status": "error", "error": {"message": e.message, "status_code": e.status_code},
                        "raw_response": e.raw, "pass": False})
        rec["latency_s"] = round(latency, 3)  # last attempt only
        with open(os.path.join(out_dir, f"{m['name']}.json"), "w", encoding="utf-8") as f:
            json.dump(rn.redact(rec, secrets), f, ensure_ascii=False, indent=1)
        rows.append(rec)
    return out_dir, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--only", nargs="*", help="model names to smoke-test (default: all enabled)")
    args = ap.parse_args()
    cfg = rn.load_config(os.path.abspath(args.config))
    out_dir, rows = smoke(cfg, only=args.only)
    print(f"saved to {out_dir}")
    for r in rows:
        usage = r.get("usage") or {}
        print(f"{r['model_name']}: pass={r['pass']} reply={r.get('text')!r} returned={r.get('model_id_returned')!r} "
              f"in_tok={usage.get('input_tokens')} (expected~{r.get('expected_input_tokens')}) "
              f"out_tok={usage.get('output_tokens')} latency={r['latency_s']}s status={r['status']}"
              + f" attempts={r['attempts']}" + (f" error={r['error']}" if r["status"] == "error" else ""))


if __name__ == "__main__":
    main()
