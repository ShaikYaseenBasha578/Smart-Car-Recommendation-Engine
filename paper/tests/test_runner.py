"""Runner tests. Offline only: the mock provider, plus the real Gemini/Groq request builders on a fake session.
Run as: pytest paper/tests/test_runner.py
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runner"))
import providers as pv  # noqa: E402
import run as rn  # noqa: E402

FAKE_GEMINI_KEY = "AIzaFAKE-gemini-key-must-not-leak-0001"
FAKE_GROQ_KEY = "gsk_FAKE-groq-key-must-not-leak-0002"


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def clock(self):
        return self.t

    def sleep(self, d):
        self.sleeps.append(d)
        self.t += d


def write_inputs(tmp_path, n=5):
    system = "SYSTEM PROMPT"
    systems = {"U": {"condition": "ungrounded", "body_type": None, "text": system,
                     "sha256": rn.sha256_text(system), "table_variant_ids": [], "table_rows": 0}}
    prompts = [{"prompt_id": f"Q{i:03d}-U-na", "query_id": f"Q{i:03d}", "type": "combination_infeasible",
                "condition": "ungrounded", "phrasing": "na", "system_id": "U", "system_sha256": systems["U"]["sha256"],
                "user": f"user message {i}", "messages_sha256": "x", "prompt_version": "v0",
                "catalogue_csv_sha256": "y", "kb_sha1": "8592508789594ab76cf98e463bbf77606a76a7e2"}
               for i in range(n)]
    (tmp_path / "systems.json").write_text(json.dumps(systems))
    (tmp_path / "prompts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in prompts))
    return prompts


def make_cfg(tmp_path, models=("m1", "m2"), max_calls=100, subset="", max_retries=3):
    return {
        "run_id": "t", "prompts_file": str(tmp_path / "prompts.jsonl"),
        "system_prompts_file": str(tmp_path / "systems.json"), "subset_file": subset, "max_calls": max_calls,
        "output_dir": str(tmp_path / "out"),
        "retry": {"max_retries": max_retries, "base_delay_s": 2, "max_delay_s": 60, "timeout_s": 5},
        "models": [{"name": m, "provider": "mock", "model_id": f"mock-{m}", "temperature": 0,
                    "max_output_tokens": 64, "rate_limit": {"requests_per_min": 0, "tokens_per_min": 0}}
                   for m in models],
    }


def mock_factory(script=None, made=None):
    def factory(m):
        p = pv.MockProvider(model_id=m["model_id"], script=script)
        if made is not None:
            made[m["name"]] = p
        return p
    return factory


def records(tmp_path):
    out, _ = rn.read_records(str(tmp_path / "out" / "t" / "responses.jsonl"))
    return out


def go(cfg, factory, fc=None, **kw):
    fc = fc or FakeClock()
    return rn.run(cfg, provider_factory=factory, clock=fc.clock, sleep=fc.sleep, echo=False, **kw)


def test_full_run_writes_one_ok_record_per_key_with_required_fields(tmp_path):
    write_inputs(tmp_path)
    s = go(make_cfg(tmp_path), mock_factory())
    recs = records(tmp_path)
    assert s["ok"] == 10 and s["status"] == "completed" and len(recs) == 10
    required = {"prompt_id", "query_id", "condition", "phrasing", "model_name", "model_id_configured",
                "model_id_returned", "system_prompt_hash", "user", "text", "raw_response", "finish_reason", "usage",
                "latency_s", "timestamp_utc", "temperature", "attempts", "kb_sha1", "git_commit"}
    for r in recs:
        assert required <= set(r) and r["status"] == "ok" and r["attempts"] == 1
    manifest = json.loads((tmp_path / "out" / "t" / "manifest.json").read_text())
    assert manifest["invocations"][-1]["counts"]["ok"] == 10
    assert set(manifest["inputs"]) == {"prompts_file", "system_prompts_file"}


def test_resume_after_crash_has_no_duplicates_and_no_gaps(tmp_path):
    prompts = write_inputs(tmp_path)

    class Crash(Exception):
        pass

    def crashing_factory(m):
        p = pv.MockProvider(model_id=m["model_id"])
        real = p.call
        state = {"n": 0}

        def call(system, user):
            state["n"] += 1
            if m["name"] == "m2" and state["n"] == 3:
                raise Crash("simulated crash")
            return real(system, user)
        p.call = call
        return p

    cfg = make_cfg(tmp_path)
    with pytest.raises(Crash):
        go(cfg, crashing_factory)
    first = records(tmp_path)
    assert 0 < len(first) < 10
    # simulate a torn line from a crash mid-write
    with open(tmp_path / "out" / "t" / "responses.jsonl", "a") as f:
        f.write('{"prompt_id": "Q00')
    made = {}
    go(cfg, mock_factory(made=made))
    recs = records(tmp_path)
    keys = [(r["prompt_id"], r["model_name"]) for r in recs if r["status"] == "ok"]
    assert len(keys) == len(set(keys)) == 10
    assert set(keys) == {(p["prompt_id"], m) for p in prompts for m in ("m1", "m2")}
    assert len(made["m1"].calls) + len(made["m2"].calls) == 10 - len(first)  # done keys were skipped
    manifest = json.loads((tmp_path / "out" / "t" / "manifest.json").read_text())
    assert [i["status"] for i in manifest["invocations"]] == ["crashed: Crash", "completed"]


def test_retry_then_success(tmp_path):
    write_inputs(tmp_path, n=1)
    fc = FakeClock()
    go(make_cfg(tmp_path, models=("m1",)), mock_factory(script={"*": ["429", "500", "timeout"]}), fc)
    (r,) = records(tmp_path)
    assert r["status"] == "ok" and r["attempts"] == 4
    assert fc.sleeps == [2, 4, 8]


def test_retry_exhaustion_writes_error_record_and_is_retried_next_run(tmp_path):
    write_inputs(tmp_path, n=1)
    cfg = make_cfg(tmp_path, models=("m1",), max_retries=2)
    s = go(cfg, mock_factory(script={"*": ["503"] * 10}))
    (r,) = records(tmp_path)
    assert s["ok"] == 0 and s["error"] == 1
    assert r["status"] == "error" and r["attempts"] == 3 and r["text"] is None and r["error"]["status_code"] == 503
    go(cfg, mock_factory())  # an error record never counts as a response
    recs = records(tmp_path)
    assert [x["status"] for x in recs] == ["error", "ok"]


def test_non_retryable_error_fails_fast(tmp_path):
    write_inputs(tmp_path, n=1)
    fc = FakeClock()
    go(make_cfg(tmp_path, models=("m1",)), mock_factory(script={"*": ["400"]}), fc)
    (r,) = records(tmp_path)
    assert r["status"] == "error" and r["attempts"] == 1 and fc.sleeps == []


def test_max_calls_cap_stops_cleanly_and_next_run_continues(tmp_path):
    write_inputs(tmp_path)
    cfg = make_cfg(tmp_path, max_calls=3)
    s = go(cfg, mock_factory())
    assert s["ok"] == 3 and s["status"] == "stopped_at_max_calls" and len(records(tmp_path)) == 3
    assert [(r["prompt_id"], r["model_name"]) for r in records(tmp_path)] == [
        ("Q000-U-na", "m1"), ("Q000-U-na", "m2"), ("Q001-U-na", "m1")]  # prompt-major: models stay balanced
    s2 = go(cfg, mock_factory())
    assert s2["ok"] == 3 and s2["skipped_done"] == 3 and len(records(tmp_path)) == 6


def test_subset_filtering(tmp_path):
    write_inputs(tmp_path)
    (tmp_path / "subset.txt").write_text("# pilot\nQ001-U-na\n\nQ003-U-na\n")
    made = {}
    go(make_cfg(tmp_path, subset=str(tmp_path / "subset.txt")), mock_factory(made=made))
    assert sorted({r["prompt_id"] for r in records(tmp_path)}) == ["Q001-U-na", "Q003-U-na"]
    assert len(made["m1"].calls) == 2
    manifest = json.loads((tmp_path / "out" / "t" / "manifest.json").read_text())
    assert "subset_file" in manifest["inputs"]
    (tmp_path / "bad.txt").write_text("NOPE-U-na\n")
    with pytest.raises(ValueError):
        go(make_cfg(tmp_path, subset=str(tmp_path / "bad.txt")), mock_factory())


def test_dry_run_makes_zero_calls_and_writes_nothing(tmp_path, capsys):
    write_inputs(tmp_path)

    def exploding_factory(m):
        raise AssertionError("dry-run must not build a provider")

    s = go(make_cfg(tmp_path, max_calls=4), exploding_factory, dry_run=True)
    assert s == {"dry_run": True, "planned": 10, "already_done": 0, "todo": 10, "would_call": 4}
    assert not (tmp_path / "out").exists()
    assert "No calls made" in capsys.readouterr().out


def test_placeholder_model_id_refuses_real_run(tmp_path):
    write_inputs(tmp_path, n=1)
    cfg = make_cfg(tmp_path, models=("m1",))
    cfg["models"][0]["model_id"] = "TODO_SET_ME"
    with pytest.raises(SystemExit):
        go(cfg, mock_factory())
    assert not (tmp_path / "out" / "t" / "responses.jsonl").exists()


def test_rate_limiter_paces_requests():
    fc = FakeClock()
    rl = rn.RateLimiter(requests_per_min=2, tokens_per_min=0, clock=fc.clock, sleep=fc.sleep)
    for _ in range(3):
        rl.acquire(10)
    assert fc.t >= 60
    fc2 = FakeClock()
    rl2 = rn.RateLimiter(requests_per_min=0, tokens_per_min=100, clock=fc2.clock, sleep=fc2.sleep)
    rl2.acquire(80)
    rl2.acquire(80)  # would exceed 100 tokens/min -> waits for the window
    assert fc2.t >= 60


def test_fake_keys_never_appear_in_outputs_or_logs(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_GEMINI_KEY)
    monkeypatch.setenv("GROQ_API_KEY", FAKE_GROQ_KEY)
    write_inputs(tmp_path, n=2)

    class LeakyMock(pv.MockProvider):
        """Worst case: a provider whose response text, raw JSON and error messages all echo the key."""
        def call(self, system, user):
            if user.endswith("1"):
                raise pv.ProviderError(f"bad key {FAKE_GEMINI_KEY}", retryable=False, status_code=401,
                                       raw={"echo": FAKE_GROQ_KEY})
            r = super().call(system, user)
            r.text += f" {FAKE_GEMINI_KEY}"
            r.raw = {"echo": FAKE_GROQ_KEY}
            return r

    go(make_cfg(tmp_path), lambda m: LeakyMock(model_id=m["model_id"]))
    go(make_cfg(tmp_path), lambda m: LeakyMock(model_id=m["model_id"]), dry_run=True)
    files = list((tmp_path / "out").rglob("*"))
    assert {f.name for f in files if f.is_file()} == {"responses.jsonl", "run.log", "manifest.json"}
    blob = "".join(f.read_text() for f in files if f.is_file()) + capsys.readouterr().out
    assert FAKE_GEMINI_KEY not in blob and FAKE_GROQ_KEY not in blob
    assert "[REDACTED]" in blob


def test_config_containing_a_key_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_GROQ_KEY)
    write_inputs(tmp_path, n=1)
    cfg = make_cfg(tmp_path)
    cfg["models"][0]["note"] = FAKE_GROQ_KEY
    with pytest.raises(ValueError):
        rn.validate_config(cfg)


class FakeResponse:
    def __init__(self, status, payload, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class FakeSession:
    """Stands in for requests.Session: records the request, returns canned responses. No network."""
    def __init__(self, responses):
        self.responses = list(responses)
        self.sent = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.sent.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return self.responses.pop(0)


def test_gemini_request_shape_key_in_header_only(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_GEMINI_KEY)
    payload = {"candidates": [{"content": {"parts": [{"text": "Hello"}]}, "finishReason": "STOP"}],
               "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1, "totalTokenCount": 6},
               "modelVersion": "gemini-x-001"}
    sess = FakeSession([FakeResponse(200, payload)])
    p = pv.GeminiProvider("gemini-x", 0, 128, session=sess)
    r = p.call("SYS", "USER")
    sent = sess.sent[0]
    assert FAKE_GEMINI_KEY not in sent["url"] and sent["headers"]["x-goog-api-key"] == FAKE_GEMINI_KEY
    assert sent["url"].endswith("/models/gemini-x:generateContent")
    assert sent["json"]["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert sent["json"]["contents"][0]["parts"][0]["text"] == "USER"
    assert sent["json"]["generationConfig"] == {"temperature": 0, "maxOutputTokens": 128}
    assert (r.text, r.model_id_returned, r.finish_reason, r.usage["total_tokens"]) == ("Hello", "gemini-x-001",
                                                                                       "STOP", 6)
    assert FAKE_GEMINI_KEY not in repr(r)


def test_groq_request_shape_and_error_classification(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_GROQ_KEY)
    ok = {"choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}],
          "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5}, "model": "open-x"}
    sess = FakeSession([FakeResponse(429, {"error": "slow down"}, {"Retry-After": "7"}),
                        FakeResponse(401, {"error": "bad key"}), FakeResponse(200, ok)])
    p = pv.GroqProvider("open-x", 0, 64, session=sess)
    with pytest.raises(pv.ProviderError) as e429:
        p.call("SYS", "USER")
    assert e429.value.retryable and e429.value.retry_after_s == 7
    with pytest.raises(pv.ProviderError) as e401:
        p.call("SYS", "USER")
    assert not e401.value.retryable and FAKE_GROQ_KEY not in str(e401.value)
    r = p.call("SYS", "USER")
    sent = sess.sent[-1]
    assert sent["headers"]["Authorization"] == f"Bearer {FAKE_GROQ_KEY}" and FAKE_GROQ_KEY not in sent["url"]
    assert sent["json"]["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    assert (r.text, r.model_id_returned, r.finish_reason) == ("Hi", "open-x", "stop")


def test_missing_key_is_reported_by_name_only(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(pv.MissingKeyError, match="GEMINI_API_KEY"):
        pv.GeminiProvider("gemini-x", 0, 64, session=FakeSession([]))


def test_pilot_config_loads_and_dry_runs(capsys):
    cfg = rn.load_config(os.path.join(rn.REPO_ROOT, "paper", "runner", "config_pilot.yaml"))
    s = rn.run(cfg, dry_run=True)
    assert s["planned"] == 426 * 2 and s["would_call"] == min(cfg["max_calls"], s["todo"])
    assert all(m["model_id"].startswith("TODO") for m in cfg["models"])
