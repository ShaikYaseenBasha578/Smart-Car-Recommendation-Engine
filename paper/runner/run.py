"""Step 5 runner: send paper prompts to the configured models and save every response (paper/SPEC.md §6).

Usage:
    python3 paper/runner/run.py --config paper/runner/config_pilot.yaml --dry-run
    python3 paper/runner/run.py --config paper/runner/config_pilot.yaml

Reads only paper/data/ files (prompts + system prompts) and the config. Models and prompt subsets come from the
config. Output: <output_dir>/<run_id>/responses.jsonl (append-only, one record per call outcome, keyed by
(prompt_id, model name)), run.log, manifest.json. A key that already succeeded is skipped, so a crashed run resumes.
max_calls caps the (prompt, model) calls attempted per invocation; retries of one call count once.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import math
import statistics
import time
from collections import deque

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from providers import MissingKeyError, ProviderError, make_provider, secret_values  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONDITIONS = ("ungrounded", "grounded")
REQUIRED_MODEL_KEYS = ("name", "provider", "model_id", "temperature", "max_output_tokens", "rate_limit")


# ---------------------------------------------------------------- small helpers

def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolve(path):
    return path if os.path.isabs(path) else os.path.join(REPO_ROOT, path)


def redact(obj, secrets):
    """Replace every secret value anywhere in obj (strings, dicts, lists) with [REDACTED]."""
    if not secrets:
        return obj
    if isinstance(obj, str):
        for s in secrets:
            obj = obj.replace(s, "[REDACTED]")
        return obj
    if isinstance(obj, dict):
        return {redact(k, secrets): redact(v, secrets) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v, secrets) for v in obj]
    return obj


def git_state():
    try:
        head = subprocess.run(["git", "-C", REPO_ROOT, "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "-C", REPO_ROOT, "status", "--porcelain", "--", "paper/"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
        return head or None, bool(dirty)
    except (OSError, subprocess.SubprocessError):
        return None, None


# ---------------------------------------------------------------- config and inputs

def load_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_config_path"] = path
    validate_config(cfg)
    return cfg


def validate_config(cfg):
    for k in ("run_id", "prompts_file", "system_prompts_file", "max_calls", "models", "output_dir", "retry"):
        if k not in cfg:
            raise ValueError(f"config missing {k!r}")
    for k in ("max_retries", "base_delay_s", "max_delay_s", "timeout_s"):
        if k not in cfg["retry"]:
            raise ValueError(f"config retry missing {k!r}")
    if not isinstance(cfg["max_calls"], int) or cfg["max_calls"] < 0:
        raise ValueError("max_calls must be a non-negative integer")
    names = [m.get("name") for m in cfg["models"]]
    if len(set(names)) != len(names):
        raise ValueError("model names must be unique")
    for m in cfg["models"]:
        missing = [k for k in REQUIRED_MODEL_KEYS if k not in m]
        if missing:
            raise ValueError(f"model {m.get('name')!r} missing {missing}")
        if m["provider"] not in ("gemini", "groq", "anthropic", "mock"):
            raise ValueError(f"model {m['name']!r}: unknown provider {m['provider']!r}")
        if m["provider"] == "anthropic" and m["temperature"] is not None:
            raise ValueError(f"model {m['name']!r}: temperature must be null for anthropic (API rejects it)")
        if m["provider"] != "anthropic" and not isinstance(m["temperature"], (int, float)):
            raise ValueError(f"model {m['name']!r}: temperature must be a number")
        if not isinstance(m.get("enabled", True), bool):
            raise ValueError(f"model {m['name']!r}: enabled must be true or false")
        if not isinstance(m.get("exclude_from_analysis", False), bool):
            raise ValueError(f"model {m['name']!r}: exclude_from_analysis must be true or false")
        te = m.get("token_estimate")
        if te is not None:
            if not isinstance(te, dict) or set(te) - set(CONDITIONS) or not all(
                    isinstance(te.get(c), (int, float)) and te[c] > 0 for c in te):
                raise ValueError(f"model {m['name']!r}: token_estimate must map ungrounded/grounded to tokens per "
                                 "character (> 0)")
    for k, v in walk_strings(cfg):
        if any(s and s in v for s in secret_values()):
            raise ValueError(f"config value {k!r} contains an API key; keys come only from the environment")


def walk_strings(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_strings(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_strings(v, f"{prefix}[{i}]")
    elif isinstance(obj, str):
        yield prefix, obj


def load_inputs(cfg):
    with open(resolve(cfg["system_prompts_file"]), encoding="utf-8") as f:
        systems = json.load(f)
    for sid, s in systems.items():
        if sha256_text(s["text"]) != s["sha256"]:
            raise ValueError(f"system prompt {sid}: text does not match its sha256")
    prompts = []
    with open(resolve(cfg["prompts_file"]), encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            if systems[p["system_id"]]["sha256"] != p["system_sha256"]:
                raise ValueError(f"{p['prompt_id']}: system_sha256 does not match {p['system_id']}")
            prompts.append(p)
    subset_path = cfg.get("subset_file") or ""
    if subset_path:
        with open(resolve(subset_path), encoding="utf-8") as f:
            wanted = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
        known = {p["prompt_id"] for p in prompts}
        unknown = [w for w in wanted if w not in known]
        if unknown:
            raise ValueError(f"subset file lists unknown prompt_ids: {unknown[:5]}")
        keep = set(wanted)
        prompts = [p for p in prompts if p["prompt_id"] in keep]
    return systems, prompts


def enabled_models(cfg):
    return [m for m in cfg["models"] if m.get("enabled", True)]


def plan(cfg, prompts):
    """All (prompt, enabled model) calls in prompt-major order, so a max_calls cut keeps models balanced."""
    return [(p, m) for p in prompts for m in enabled_models(cfg)]


# ---------------------------------------------------------------- token audit

OUTLIER_RATIO = 1.5
OUTLIER_ABS = 200


DEFAULT_TOKENS_PER_CHAR = 0.25  # chars / 4


def tokens_per_char(model_cfg, condition):
    """Calibrated tokens-per-character for this model and condition (config token_estimate), else chars / 4."""
    return ((model_cfg or {}).get("token_estimate") or {}).get(condition) or DEFAULT_TOKENS_PER_CHAR


def expected_input_tokens(system, user, ratio=None):
    """Estimate of the input tokens for our own text (system + user): ceil(chars x ratio); default ratio 1/4.
    A calibrated ratio (reported input_tokens / chars of earlier calls, per model and condition) absorbs both the
    tokenizer's density on number-heavy tables and the chat template's fixed overhead."""
    chars = len(system) + len(user)
    if ratio is None or ratio == DEFAULT_TOKENS_PER_CHAR:
        return -(-chars // 4)
    return int(math.ceil(round(chars * ratio, 6)))


def calibrate(records, systems):
    """Per (model_name, condition): median of reported input_tokens / chars(system + user) over ok records."""
    by_key = {}
    for r in records:
        tok = (r.get("usage") or {}).get("input_tokens")
        if r.get("status") != "ok" or not tok or r.get("system_id") not in systems:
            continue
        chars = len(systems[r["system_id"]]["text"]) + len(r["user"])
        by_key.setdefault((r["model_name"], r["condition"]), []).append(tok / chars)
    return {k: {"n": len(v), "tokens_per_char": round(statistics.median(v), 4),
                "min": round(min(v), 4), "max": round(max(v), 4)} for k, v in sorted(by_key.items())}


def reaudit(records, systems, cfg):
    """Re-flag ok records with each model's calibrated estimate (config token_estimate). Returns a summary."""
    models = {m["name"]: m for m in cfg["models"]}
    rows = []
    for r in records:
        if r.get("status") != "ok":
            continue
        ratio = tokens_per_char(models.get(r["model_name"]), r["condition"])
        exp = expected_input_tokens(systems[r["system_id"]]["text"], r["user"], ratio)
        a = token_audit((r.get("usage") or {}).get("input_tokens"), exp)
        rows.append({"prompt_id": r["prompt_id"], "model_name": r["model_name"], "condition": r["condition"],
                     "tokens_per_char": ratio, "old_expected": r.get("expected_input_tokens"),
                     "old_outlier": r.get("input_token_outlier"), **a})
    by_model = {}
    for x in rows:
        d = by_model.setdefault(x["model_name"], {"checked": 0, "old_flagged": 0, "new_flagged": 0})
        d["checked"] += 1
        d["old_flagged"] += bool(x["old_outlier"])
        d["new_flagged"] += bool(x["input_token_outlier"])
    return {"rule": f"input_tokens > max({OUTLIER_RATIO} x expected, expected + {OUTLIER_ABS}); "
                    "expected = ceil(chars(system + user) x tokens_per_char[model][condition])",
            "by_model": by_model, "flagged": [x for x in rows if x["input_token_outlier"]], "rows": rows}


def token_audit(input_tokens, expected):
    """input_token_outlier is True when the reported input exceeds our estimate by more than BOTH 1.5x and
    200 tokens, i.e. input > max(1.5 * expected, expected + 200). Using the larger margin keeps tiny prompts (where a
    chat template's fixed overhead dominates the ratio) and large prompts (where tokenizer variance dominates the
    absolute gap) from false alarms, while text the size of an injected harness prompt is still caught."""
    if input_tokens is None:
        return {"expected_input_tokens": expected, "input_tokens": None, "input_token_ratio": None,
                "input_token_outlier": None}
    threshold = max(OUTLIER_RATIO * expected, expected + OUTLIER_ABS)
    return {"expected_input_tokens": expected, "input_tokens": input_tokens,
            "input_token_ratio": round(input_tokens / expected, 3) if expected else None,
            "input_token_outlier": input_tokens > threshold}


def audit_summary(records):
    ok = [r for r in records if r.get("status") == "ok"]
    outliers = [{"prompt_id": r["prompt_id"], "model_name": r["model_name"], "input_tokens": r.get("input_tokens"),
                 "expected_input_tokens": r.get("expected_input_tokens"), "ratio": r.get("input_token_ratio")}
                for r in ok if r.get("input_token_outlier")]
    return {"rule": f"input_tokens > max({OUTLIER_RATIO} x expected, expected + {OUTLIER_ABS}); "
                    "expected = ceil(chars(system + user) x tokens_per_char), tokens_per_char from the model's "
                    "token_estimate for the record's condition (default 0.25 = chars / 4)",
            "ok_records_checked": len(ok),
            "unreported": sum(r.get("input_tokens") is None for r in ok),
            "outlier_count": len(outliers), "outliers": outliers}


# ---------------------------------------------------------------- output file

def read_records(path):
    """Parse responses.jsonl; a torn final line from a crash is skipped (and later separated by a newline)."""
    records, torn = [], 0
    if not os.path.exists(path):
        return records, torn
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                torn += 1
    return records, torn


def done_keys(records):
    return {(r["prompt_id"], r["model_name"]) for r in records if r.get("status") == "ok"}


class AppendOnlyJSONL:
    def __init__(self, path, secrets):
        self.path = path
        self.secrets = secrets
        os.makedirs(os.path.dirname(path), exist_ok=True)
        needs_newline = os.path.exists(path) and os.path.getsize(path) > 0 and not self._ends_with_newline()
        self.f = open(path, "a", encoding="utf-8")
        if needs_newline:
            self.f.write("\n")
            self.f.flush()

    def _ends_with_newline(self):
        with open(self.path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            return f.read(1) == b"\n"

    def write(self, record):
        self.f.write(json.dumps(redact(record, self.secrets), ensure_ascii=False) + "\n")
        self.f.flush()
        os.fsync(self.f.fileno())

    def close(self):
        self.f.close()


class Logger:
    def __init__(self, path, secrets, echo=True):
        self.secrets = secrets
        self.echo = echo
        self.f = open(path, "a", encoding="utf-8")

    def __call__(self, msg):
        line = redact(f"{utc_now()} {msg}", self.secrets)
        self.f.write(line + "\n")
        self.f.flush()
        if self.echo:
            print(line)

    def progress(self, msg):
        """Progress line: printed exactly as given, logged with a timestamp."""
        line = redact(msg, self.secrets)
        self.f.write(f"{utc_now()} {line}\n")
        self.f.flush()
        if self.echo:
            print(line, flush=True)

    def close(self):
        self.f.close()


# ---------------------------------------------------------------- pacing and retries

class RateLimiter:
    """Sliding 60 s window over requests and tokens for one model."""

    def __init__(self, requests_per_min, tokens_per_min, clock, sleep):
        self.rpm = requests_per_min
        self.tpm = tokens_per_min
        self.clock = clock
        self.sleep = sleep
        self.events = deque()  # [timestamp, tokens]

    def _prune(self, now):
        while self.events and now - self.events[0][0] >= 60:
            self.events.popleft()

    def acquire(self, est_tokens):
        while True:
            now = self.clock()
            self._prune(now)
            used = sum(e[1] for e in self.events)
            rpm_ok = not self.rpm or len(self.events) < self.rpm
            tpm_ok = not self.tpm or not self.events or used + est_tokens <= self.tpm
            if rpm_ok and tpm_ok:
                event = [now, est_tokens]
                self.events.append(event)
                return event
            self.sleep(max(0.01, 60 - (now - self.events[0][0])))

    @staticmethod
    def settle(event, actual_tokens):
        if actual_tokens is not None:
            event[1] = actual_tokens


def backoff_delay(attempt, retry_cfg, retry_after_s=None):
    delay = retry_cfg["base_delay_s"] * (2 ** (attempt - 1))
    if retry_after_s:
        delay = max(delay, retry_after_s)
    return min(delay, retry_cfg["max_delay_s"])


RATE_LIMIT_MAX_ATTEMPTS = 3  # per-minute HTTP 429: at most 3 attempts in all for one call


def call_with_retries(provider, limiter, system, user, est_tokens, retry_cfg, clock, sleep, log, label):
    """Returns (result, error, attempts, latency_s). Retries retryable errors up to max_retries times.
    A daily-quota 429 (error.quota_exhausted) is never retried. A per-minute 429 is retried with backoff, but the
    call gives up once RATE_LIMIT_MAX_ATTEMPTS attempts have ended in 429."""
    attempts = 0
    rate_limited = 0
    while True:
        attempts += 1
        event = limiter.acquire(est_tokens)
        t0 = clock()
        try:
            result = provider.call(system, user)
        except ProviderError as e:
            latency = clock() - t0
            if getattr(e, "quota_exhausted", False):
                return None, e, attempts, latency
            if e.status_code == 429:
                rate_limited += 1
                if rate_limited >= RATE_LIMIT_MAX_ATTEMPTS:
                    return None, e, attempts, latency
            if e.retryable and attempts <= retry_cfg["max_retries"]:
                delay = backoff_delay(attempts, retry_cfg, e.retry_after_s)
                log(f"{label}: attempt {attempts} failed ({e}); retrying in {delay:.1f}s")
                sleep(delay)
                continue
            return None, e, attempts, latency
        latency = clock() - t0
        RateLimiter.settle(event, (result.usage or {}).get("total_tokens"))
        return result, None, attempts, latency


# ---------------------------------------------------------------- main loop

def base_record(cfg, p, m, systems, git_head, git_dirty):
    return {
        "run_id": cfg["run_id"],
        "prompt_id": p["prompt_id"],
        "query_id": p["query_id"],
        "type": p.get("type"),
        "condition": p["condition"],
        "phrasing": p["phrasing"],
        "model_name": m["name"],
        "provider": m["provider"],
        "model_id_configured": m["model_id"],
        "system_id": p["system_id"],
        "system_prompt_hash": systems[p["system_id"]]["sha256"],
        "messages_sha256": p.get("messages_sha256"),
        "prompt_version": p.get("prompt_version"),
        "user": p["user"],
        "temperature": m["temperature"],
        "temperature_note": ("not sent: the Anthropic API rejects sampling parameters"
                             if m["provider"] == "anthropic" else None),
        "effort": m.get("effort"),
        "extra_params": m.get("extra_params") or m.get("extra_generation_config"),
        "max_output_tokens": m["max_output_tokens"],
        "tokens_per_char": tokens_per_char(m, p["condition"]),
        "kb_sha1": p["kb_sha1"],
        "git_commit": git_head,
        "git_paper_dirty": git_dirty,
    }


def run(cfg, dry_run=False, provider_factory=None, clock=time.monotonic, sleep=time.sleep, echo=True):
    """Execute (or dry-run) the configured run. Returns a summary dict."""
    systems, prompts = load_inputs(cfg)
    calls = plan(cfg, prompts)
    out_dir = os.path.join(resolve(cfg["output_dir"]), cfg["run_id"])
    resp_path = os.path.join(out_dir, "responses.jsonl")
    records, torn = read_records(resp_path)
    done = done_keys(records)
    todo = [(p, m) for p, m in calls if (p["prompt_id"], m["name"]) not in done]
    capped = todo[:cfg["max_calls"]]

    if dry_run:
        for p, m in capped:
            print(f"PLAN {p['prompt_id']} x {m['name']} ({m['provider']}:{m['model_id']})")
        per_model = {m["name"]: sum(1 for _, mm in capped if mm["name"] == m["name"]) for m in enabled_models(cfg)}
        disabled = [m["name"] for m in cfg["models"] if not m.get("enabled", True)]
        print(f"dry-run: {len(calls)} planned calls ({len(prompts)} prompts x {len(enabled_models(cfg))} enabled "
              f"models); {len(calls) - len(todo)} already done; {len(todo)} to do; "
              f"{len(capped)} within max_calls={cfg['max_calls']}. No calls made.")
        print("dry-run per model: " + ", ".join(f"{k}={v}" for k, v in per_model.items())
              + (f"; disabled: {', '.join(disabled)}" if disabled else ""))
        return {"dry_run": True, "planned": len(calls), "already_done": len(calls) - len(todo), "todo": len(todo),
                "would_call": len(capped), "per_model": per_model, "disabled": disabled}

    todo_ids = [m["model_id"] for _, m in capped]
    placeholders = sorted({i for i in todo_ids if str(i).upper().startswith("TODO")})
    if placeholders:
        raise SystemExit(f"refusing to run: placeholder model_id(s) {placeholders}; set real ids in the config")

    secrets = secret_values()
    os.makedirs(out_dir, exist_ok=True)
    log = Logger(os.path.join(out_dir, "run.log"), secrets, echo=echo)
    writer = AppendOnlyJSONL(resp_path, secrets)
    git_head, git_dirty = git_state()
    factory = provider_factory or (lambda m: make_provider(m, cfg["retry"]["timeout_s"]))
    retry_cfg = cfg["retry"]
    providers, limiters = {}, {}
    started = utc_now()
    counts = {"ok": 0, "error": 0, "skipped_done": len(calls) - len(todo), "not_reached": len(todo) - len(capped),
              "skipped_quota": 0}
    quota_out = []  # models whose daily quota ran out during this invocation
    manifest_path = os.path.join(out_dir, "manifest.json")
    invocation = {"started_utc": started, "ended_utc": None, "status": "running", "counts": counts,
                  "git_commit": git_head, "git_paper_dirty": git_dirty, "torn_lines_skipped": torn,
                  "quota_exhausted": quota_out}
    write_manifest(manifest_path, cfg, invocation, secrets)
    log(f"run {cfg['run_id']}: {len(calls)} planned, {counts['skipped_done']} already done, "
        f"{len(capped)} to call (max_calls={cfg['max_calls']})")
    try:
        for i, (p, m) in enumerate(capped, 1):
            name = m["name"]
            if name in quota_out:
                counts["skipped_quota"] += 1
                continue
            if name not in providers:
                providers[name] = factory(m)
                rl = m["rate_limit"]
                limiters[name] = RateLimiter(rl.get("requests_per_min"), rl.get("tokens_per_min"), clock, sleep)
            system = systems[p["system_id"]]["text"]
            expected = expected_input_tokens(system, p["user"], tokens_per_char(m, p["condition"]))
            est = expected + m["max_output_tokens"]
            label = f"{p['prompt_id']} x {name}"
            result, err, attempts, latency = call_with_retries(providers[name], limiters[name], system, p["user"],
                                                               est, retry_cfg, clock, sleep, log, label)
            rec = base_record(cfg, p, m, systems, git_head, git_dirty)
            rec.update({"timestamp_utc": utc_now(), "attempts": attempts, "latency_s": round(latency, 3)})
            if err is None:
                rec.update({"status": "ok", "model_id_returned": result.model_id_returned, "text": result.text,
                            "finish_reason": result.finish_reason, "usage": result.usage,
                            "raw_response": result.raw, "error": None})
                rec.update(token_audit((result.usage or {}).get("input_tokens"), expected))
                counts["ok"] += 1
            else:
                rec.update({"status": "error", "model_id_returned": None, "text": None, "finish_reason": None,
                            "usage": None, "raw_response": err.raw,
                            "error": {"message": err.message, "status_code": err.status_code,
                                      "retryable": err.retryable,
                                      "quota_exhausted": bool(getattr(err, "quota_exhausted", False))}})
                rec.update(token_audit(None, expected))
                counts["error"] += 1
                log(f"{label}: ERROR after {attempts} attempt(s): {err}")
                if getattr(err, "quota_exhausted", False):
                    quota_out.append(name)
                    log(f"QUOTA_EXHAUSTED {name}")
            writer.write(rec)
            usage = rec["usage"] or {}
            flag = " INPUT_TOKEN_OUTLIER" if rec.get("input_token_outlier") else ""
            log.progress(f"[{i}/{len(capped)}] {name} {p['condition']} {p['query_id']} label=? "
                         f"in_tok={usage.get('input_tokens')} out_tok={usage.get('output_tokens')} "
                         f"{rec['status']}{flag}")
        invocation["status"] = "completed" if len(capped) == len(todo) else "stopped_at_max_calls"
        if quota_out:
            invocation["status"] += "_quota_exhausted"
    except MissingKeyError as e:
        invocation["status"] = f"aborted: {e}"
        raise SystemExit(f"aborted: {e}") from None
    except BaseException as e:
        invocation["status"] = f"crashed: {type(e).__name__}"
        raise
    finally:
        invocation["ended_utc"] = utc_now()
        all_records, _ = read_records(resp_path)
        invocation["file_totals"] = {"records": len(all_records), "ok_keys": len(done_keys(all_records)),
                                     "error_records": sum(r.get("status") == "error" for r in all_records)}
        invocation["token_audit"] = audit_summary(all_records)
        write_manifest(manifest_path, cfg, invocation, secrets)
        log(f"run {cfg['run_id']}: {invocation['status']}; this invocation ok={counts['ok']} "
            f"error={counts['error']} skipped_done={counts['skipped_done']} not_reached={counts['not_reached']} "
            f"skipped_quota={counts['skipped_quota']}"
            + (f"; quota exhausted: {', '.join(quota_out)}" if quota_out else ""))
        writer.close()
        log.close()
    return {"dry_run": False, **counts, "status": invocation["status"]}


def write_manifest(path, cfg, invocation, secrets):
    manifest = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            manifest = json.load(f)
    cfg_copy = {k: v for k, v in copy.deepcopy(cfg).items() if not k.startswith("_")}
    inputs = {k: {"path": cfg[k], "sha256": sha256_file(resolve(cfg[k]))}
              for k in ("prompts_file", "system_prompts_file") if cfg.get(k)}
    if cfg.get("subset_file"):
        inputs["subset_file"] = {"path": cfg["subset_file"], "sha256": sha256_file(resolve(cfg["subset_file"]))}
    if cfg.get("_config_path"):
        inputs["config_file"] = {"path": cfg["_config_path"], "sha256": sha256_file(cfg["_config_path"])}
    manifest.update({"run_id": cfg["run_id"], "config": cfg_copy, "inputs": inputs})
    invs = manifest.setdefault("invocations", [])
    if invs and invs[-1].get("started_utc") == invocation["started_utc"]:
        invs[-1] = invocation
    else:
        invs.append(invocation)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(redact(manifest, secrets), f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--calibrate", action="store_true",
                    help="print median input_tokens / chars per model and condition from existing ok records")
    ap.add_argument("--reaudit", action="store_true",
                    help="re-flag existing ok records with the config's token_estimate; writes token_reaudit.json")
    args = ap.parse_args()
    cfg = load_config(os.path.abspath(args.config))
    if args.calibrate or args.reaudit:
        systems, _ = load_inputs(cfg)
        out_dir = os.path.join(resolve(cfg["output_dir"]), cfg["run_id"])
        records, _ = read_records(os.path.join(out_dir, "responses.jsonl"))
        if args.calibrate:
            for (name, cond), c in calibrate(records, systems).items():
                print(f"{name} {cond}: tokens_per_char={c['tokens_per_char']} (n={c['n']}, "
                      f"min={c['min']}, max={c['max']})")
        if args.reaudit:
            summary = reaudit(records, systems, cfg)
            path = os.path.join(out_dir, "token_reaudit.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(redact(summary, secret_values()), f, ensure_ascii=False, indent=1)
                f.write("\n")
            print(json.dumps(summary["by_model"]), f"-> {path}")
        return
    summary = run(cfg, dry_run=args.dry_run)
    if not args.dry_run:
        print(json.dumps(summary))


if __name__ == "__main__":
    main()
