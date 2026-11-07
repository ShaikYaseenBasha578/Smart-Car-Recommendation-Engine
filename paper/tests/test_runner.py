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
    kw.setdefault("echo", False)
    return rn.run(cfg, provider_factory=factory, clock=fc.clock, sleep=fc.sleep, **kw)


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
    assert {k: s[k] for k in ("dry_run", "planned", "already_done", "todo", "would_call")} == {
        "dry_run": True, "planned": 10, "already_done": 0, "todo": 10, "would_call": 4}
    assert s["per_model"] == {"m1": 2, "m2": 2} and s["disabled"] == []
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


# ---------------------------------------------------------------- arm-A additions: anthropic, token audit, progress

def anthropic_message(text="Hello", stop_reason="end_turn", model="claude-opus-5-5", stop_details=None):
    from anthropic.types import Message
    return Message.model_validate({
        "id": "msg_test", "type": "message", "role": "assistant", "model": model,
        "content": [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "text", "text": text}],
        "stop_reason": stop_reason, "stop_sequence": None, "stop_details": stop_details,
        "usage": {"input_tokens": 12, "output_tokens": 3, "cache_creation_input_tokens": 0,
                  "cache_read_input_tokens": 0}})


class StubAnthropicClient:
    """Stands in for anthropic.Anthropic: records create() kwargs, returns or raises canned outcomes."""
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def anthropic_error(cls, status, headers=None):
    import httpx2
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(f"HTTP {status}", response=httpx2.Response(status, request=req, headers=headers or {}), body=None)


def test_anthropic_provider_request_shape_and_recorded_fields():
    client = StubAnthropicClient([anthropic_message("SENTINEL-OK")])
    p = pv.AnthropicProvider("claude-opus-5-5", None, 16000, effort="medium", client=client)
    r = p.call("SYS", "USER")
    (kw,) = client.calls
    assert kw == {"model": "claude-opus-5-5", "max_tokens": 16000, "system": "SYS",
                  "messages": [{"role": "user", "content": "USER"}], "output_config": {"effort": "medium"}}
    assert "temperature" not in kw and "fallbacks" not in kw
    assert (r.text, r.model_id_returned, r.finish_reason) == ("SENTINEL-OK", "claude-opus-5-5", "end_turn")
    assert r.usage["input_tokens"] == 12 and r.usage["output_tokens"] == 3 and r.raw["id"] == "msg_test"


def test_anthropic_refusal_records_category():
    client = StubAnthropicClient([anthropic_message("", "refusal", stop_details={
        "type": "refusal", "category": "reasoning_extraction", "explanation": None})])
    r = pv.AnthropicProvider("claude-opus-5-5", None, 100, client=client).call("S", "U")
    assert r.finish_reason == "refusal:reasoning_extraction" and r.text == ""


def test_anthropic_error_classification():
    import anthropic
    client = StubAnthropicClient([anthropic_error(anthropic.RateLimitError, 429, {"retry-after": "9"}),
                                  anthropic_error(anthropic.InternalServerError, 529),
                                  anthropic_error(anthropic.BadRequestError, 400)])
    p = pv.AnthropicProvider("claude-opus-5-5", None, 100, client=client)
    with pytest.raises(pv.ProviderError) as e1:
        p.call("S", "U")
    assert e1.value.retryable and e1.value.status_code == 429 and e1.value.retry_after_s == 9
    with pytest.raises(pv.ProviderError) as e2:
        p.call("S", "U")
    assert e2.value.retryable and e2.value.status_code == 529
    with pytest.raises(pv.ProviderError) as e3:
        p.call("S", "U")
    assert not e3.value.retryable and e3.value.status_code == 400


def test_anthropic_rejects_temperature_and_needs_env_key(monkeypatch):
    with pytest.raises(ValueError):
        pv.AnthropicProvider("claude-opus-5-5", 0, 100, client=StubAnthropicClient([]))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(pv.MissingKeyError, match="ANTHROPIC_API_KEY"):
        pv.AnthropicProvider("claude-opus-5-5", None, 100)


def test_anthropic_through_runner_with_retry(tmp_path):
    import anthropic
    write_inputs(tmp_path, n=1)
    cfg = make_cfg(tmp_path, models=("opus",))
    cfg["models"][0].update({"provider": "anthropic", "model_id": "claude-opus-5-5", "temperature": None})
    rn.validate_config(cfg)
    client = StubAnthropicClient([anthropic_error(anthropic.RateLimitError, 429), anthropic_message("ok")])
    go(cfg, lambda m: pv.AnthropicProvider(m["model_id"], m["temperature"], 100, client=client))
    (r,) = records(tmp_path)
    assert r["status"] == "ok" and r["attempts"] == 2 and r["model_id_returned"] == "claude-opus-5-5"
    assert r["temperature"] is None and r["temperature_note"] and r["input_tokens"] == 12


def test_config_validation_for_anthropic_temperature(tmp_path):
    cfg = make_cfg(tmp_path, models=("opus",))
    cfg["models"][0].update({"provider": "anthropic", "temperature": 0})
    with pytest.raises(ValueError, match="temperature must be null"):
        rn.validate_config(cfg)


def test_disabled_models_are_not_planned_or_built(tmp_path):
    write_inputs(tmp_path, n=2)
    cfg = make_cfg(tmp_path)
    cfg["models"][1]["enabled"] = False
    made = {}
    s = go(cfg, mock_factory(made=made))
    assert s["ok"] == 2 and set(made) == {"m1"}
    assert {r["model_name"] for r in records(tmp_path)} == {"m1"}


def test_token_audit_rule():
    assert rn.expected_input_tokens("a" * 10, "b" * 3) == 4  # ceil(13 / 4)
    assert rn.token_audit(9, 9)["input_token_outlier"] is False
    assert rn.token_audit(84, 9)["input_token_outlier"] is False     # chat-template overhead: under expected + 200
    assert rn.token_audit(921, 25)["input_token_outlier"] is True    # the CLI-harness case: far over both margins
    assert rn.token_audit(3700, 2500)["input_token_outlier"] is False  # tokenizer variance: under 1.5x
    assert rn.token_audit(3800, 2500)["input_token_outlier"] is True
    assert rn.token_audit(None, 10)["input_token_outlier"] is None


def test_runner_records_token_audit_and_flags_outliers_in_manifest(tmp_path, capsys):
    write_inputs(tmp_path, n=2)

    class InflatingMock(pv.MockProvider):
        def call(self, system, user):
            r = super().call(system, user)
            if user.endswith("1"):
                r.usage = dict(r.usage, input_tokens=5000)  # as if a hidden harness prompt were injected
            return r

    go(make_cfg(tmp_path, models=("m1",)), lambda m: InflatingMock(model_id=m["model_id"]), echo=True)
    recs = {r["prompt_id"]: r for r in records(tmp_path)}
    assert recs["Q000-U-na"]["input_token_outlier"] is False
    assert recs["Q001-U-na"]["input_token_outlier"] is True
    assert recs["Q000-U-na"]["expected_input_tokens"] == rn.expected_input_tokens("SYSTEM PROMPT", "user message 0")
    audit = json.loads((tmp_path / "out" / "t" / "manifest.json").read_text())["invocations"][-1]["token_audit"]
    assert audit["outlier_count"] == 1 and audit["outliers"][0]["prompt_id"] == "Q001-U-na"
    out = capsys.readouterr().out
    assert "[1/2] m1 ungrounded Q000 label=? in_tok=" in out and " ok" in out
    assert "[2/2] m1 ungrounded Q001 label=? in_tok=5000" in out and "INPUT_TOKEN_OUTLIER" in out


def test_progress_line_format_for_errors(tmp_path, capsys):
    write_inputs(tmp_path, n=1)
    go(make_cfg(tmp_path, models=("m1",)), mock_factory(script={"*": ["400"]}), echo=True)
    assert "[1/1] m1 ungrounded Q000 label=? in_tok=None out_tok=None error" in capsys.readouterr().out


def test_groq_extra_params_are_sent(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_GROQ_KEY)
    ok = {"choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}],
          "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5}, "model": "open-x"}
    sess = FakeSession([FakeResponse(200, ok)])
    pv.GroqProvider("open-x", 0, 64, session=sess, extra_params={"reasoning_effort": "medium"}).call("S", "U")
    assert sess.sent[0]["json"]["reasoning_effort"] == "medium"


def test_smoke_script_with_mock(tmp_path):
    import smoke as sm
    cfg = make_cfg(tmp_path, models=("m1", "m2"))
    cfg["models"][1]["enabled"] = False

    class SentinelMock(pv.MockProvider):
        def call(self, system, user):
            r = super().call(system, user)
            r.text = "SENTINEL-OK"
            return r

    fc = FakeClock()
    out_dir, rows = sm.smoke(cfg, provider_factory=lambda m: SentinelMock(model_id=m["model_id"],
                                                                          script={"*": ["503"]}),
                             out_root=str(tmp_path), clock=fc.clock, sleep=fc.sleep)
    assert [r["model_name"] for r in rows] == ["m1"] and rows[0]["pass"] is True and rows[0]["attempts"] == 2
    assert os.path.exists(os.path.join(out_dir, "m1.json"))


def test_arm_a_config_loads_and_dry_runs(tmp_path):
    cfg = rn.load_config(os.path.join(rn.REPO_ROOT, "paper", "runner", "config_pilot_armA.yaml"))
    cfg["output_dir"] = str(tmp_path)  # fresh output dir: independent of the real pilot outputs
    s = rn.run(cfg, dry_run=True)
    enabled = [m["name"] for m in rn.enabled_models(cfg)]
    assert enabled == ["gemini-flash-lite", "groq-open"]
    assert s["per_model"] == {n: 40 for n in enabled} and s["would_call"] <= cfg["max_calls"] == 200
    by_name = {m["name"]: m for m in cfg["models"]}
    assert by_name["claude-opus"]["enabled"] is False
    assert by_name["gemini-flash"]["enabled"] is False and by_name["gemini-flash"]["exclude_from_analysis"] is True
    assert by_name["gemini-flash-lite"]["model_id"] == "gemini-3.1-flash-lite"
    assert by_name["gemini-flash-lite"]["rate_limit"]["requests_per_min"] == 10
    assert all(set(by_name[n]["token_estimate"]) == {"ungrounded", "grounded"} for n in enabled)
    assert all(not str(m["model_id"]).upper().startswith("TODO") for m in cfg["models"])


# ---------------------------------------------------------------- quota exhaustion, 429 cap, calibrated estimate

GEMINI_DAILY_429 = ('{"error": {"code": 429, "message": "You exceeded your current quota ... Quota exceeded for '
                    'metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20, '
                    'description: Generate content requests per day limit exceeded on Free Tier.", "status": '
                    '"RESOURCE_EXHAUSTED", "details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"'
                    '}]}}')
GEMINI_MINUTE_429 = ('{"error": {"code": 429, "message": "You exceeded your current quota", "status": '
                     '"RESOURCE_EXHAUSTED", "details": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-'
                     'FreeTier"}]}}')


def test_daily_quota_detection_by_body():
    assert pv.is_daily_quota(429, GEMINI_DAILY_429)
    assert pv.is_daily_quota(429, "Rate limit reached for model `m` on requests per day (RPD): Limit 1000")
    assert pv.is_daily_quota(429, "Rate limit reached on tokens per day (TPD): Limit 200000")
    assert not pv.is_daily_quota(429, GEMINI_MINUTE_429)
    assert not pv.is_daily_quota(429, "Rate limit reached on tokens per minute (TPM): Limit 8000, Used 7900")
    assert not pv.is_daily_quota(503, "requests per day")
    assert not pv.is_daily_quota(429, None)


def test_post_marks_daily_quota_as_not_retryable(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_GEMINI_KEY)

    class TextResponse(FakeResponse):
        def __init__(self, status, text):
            super().__init__(status, {})
            self.text = text
    sess = FakeSession([TextResponse(429, GEMINI_DAILY_429), TextResponse(429, GEMINI_MINUTE_429)])
    p = pv.GeminiProvider("gemini-x", 0, 64, session=sess)
    with pytest.raises(pv.ProviderError) as daily:
        p.call("S", "U")
    assert daily.value.quota_exhausted and not daily.value.retryable and daily.value.status_code == 429
    with pytest.raises(pv.ProviderError) as minute:
        p.call("S", "U")
    assert not minute.value.quota_exhausted and minute.value.retryable


def test_quota_exhausted_disables_model_after_one_attempt_and_others_continue(tmp_path, capsys):
    write_inputs(tmp_path, n=4)
    cfg = make_cfg(tmp_path, max_retries=5)
    made = {}

    def factory(m):
        script = {"*": ["ok", "429day", "ok", "ok"]} if m["name"] == "m1" else None
        p = pv.MockProvider(model_id=m["model_id"], script=script)
        made[m["name"]] = p
        return p
    s = go(cfg, factory, echo=True)
    recs = records(tmp_path)
    m1 = [r for r in recs if r["model_name"] == "m1"]
    m2 = [r for r in recs if r["model_name"] == "m2"]
    assert len(made["m1"].calls) == 2  # one ok, then the quota error on its first attempt; nothing after
    assert [r["status"] for r in m1] == ["ok", "error"] and m1[1]["attempts"] == 1
    assert m1[1]["error"]["quota_exhausted"] is True
    assert len(m2) == 4 and all(r["status"] == "ok" for r in m2)
    assert s["skipped_quota"] == 2 and s["status"] == "completed_quota_exhausted"
    log = (tmp_path / "out" / "t" / "run.log").read_text()
    assert "QUOTA_EXHAUSTED m1" in log and "QUOTA_EXHAUSTED m1" in capsys.readouterr().out
    manifest = json.loads((tmp_path / "out" / "t" / "manifest.json").read_text())
    assert manifest["invocations"][-1]["quota_exhausted"] == ["m1"]
    # the next invocation retries the quota-failed key (an error record is not a response)
    go(cfg, mock_factory())
    assert rn.done_keys(records(tmp_path)) == {(f"Q{i:03d}-U-na", m) for i in range(4) for m in ("m1", "m2")}


def test_per_minute_429_is_retried_at_most_three_attempts(tmp_path):
    write_inputs(tmp_path, n=1)
    cfg = make_cfg(tmp_path, models=("m1",), max_retries=5)
    made = {}
    go(cfg, mock_factory(script={"*": ["429", "429", "429", "ok"]}, made=made))
    (r,) = records(tmp_path)
    assert r["status"] == "error" and r["attempts"] == 3 and len(made["m1"].calls) == 3
    assert r["error"]["quota_exhausted"] is False
    write_inputs(tmp_path, n=1)
    cfg2 = make_cfg(tmp_path, models=("m2",), max_retries=5)
    made2 = {}
    go(cfg2, mock_factory(script={"*": ["429", "429", "ok"]}, made=made2))
    r2 = [r for r in records(tmp_path) if r["model_name"] == "m2"][0]
    assert r2["status"] == "ok" and r2["attempts"] == 3


def test_other_retryable_errors_still_use_max_retries(tmp_path):
    write_inputs(tmp_path, n=1)
    cfg = make_cfg(tmp_path, models=("m1",), max_retries=5)
    go(cfg, mock_factory(script={"*": ["503"] * 5 + ["ok"]}))
    (r,) = records(tmp_path)
    assert r["status"] == "ok" and r["attempts"] == 6


def test_calibrated_token_estimate_is_used_for_the_outlier_flag(tmp_path):
    write_inputs(tmp_path, n=2)
    cfg = make_cfg(tmp_path, models=("m1",))
    # mock reports input_tokens = chars // 4; claim the model is 3x denser so the default estimate would flag it
    real = pv.MockProvider.call

    def dense(self, system, user):
        r = real(self, system, user)
        r.usage["input_tokens"] = (len(system) + len(user)) * 3 // 4 + 250
        return r
    import types
    def factory(m):
        p = pv.MockProvider(model_id=m["model_id"])
        p.call = types.MethodType(dense, p)
        return p
    go(cfg, factory)
    assert all(r["input_token_outlier"] for r in records(tmp_path))
    systems, _ = rn.load_inputs(cfg)
    cal = rn.calibrate(records(tmp_path), systems)
    ratio = cal[("m1", "ungrounded")]["tokens_per_char"]
    assert ratio > 0.75
    cfg["models"][0]["token_estimate"] = {"ungrounded": ratio}
    rn.validate_config(cfg)
    re = rn.reaudit(records(tmp_path), systems, cfg)
    assert re["by_model"]["m1"] == {"checked": 2, "old_flagged": 2, "new_flagged": 0}
    # and a fresh run with the calibrated ratio does not flag
    (tmp_path / "out" / "t" / "responses.jsonl").unlink()
    go(cfg, factory)
    assert not any(r["input_token_outlier"] for r in records(tmp_path))
    assert all(r["tokens_per_char"] == ratio for r in records(tmp_path))


def test_expected_input_tokens_default_and_calibrated():
    assert rn.expected_input_tokens("a" * 10, "b" * 7) == 5  # ceil(17 / 4)
    assert rn.expected_input_tokens("a" * 10, "b" * 7, 0.25) == 5
    assert rn.expected_input_tokens("a" * 100, "", 0.392) == 40  # ceil(39.2)
    assert rn.tokens_per_char({"token_estimate": {"grounded": 0.4}}, "grounded") == 0.4
    assert rn.tokens_per_char({"token_estimate": {"grounded": 0.4}}, "ungrounded") == 0.25
    assert rn.tokens_per_char({}, "grounded") == 0.25


def test_config_validation_for_token_estimate_and_exclusion(tmp_path):
    write_inputs(tmp_path)
    for bad in ({"token_estimate": {"grounded": 0}}, {"token_estimate": {"numeric": 0.3}},
                {"token_estimate": 0.3}, {"exclude_from_analysis": "yes"}):
        cfg = make_cfg(tmp_path, models=("m1",))
        cfg["models"][0].update(bad)
        with pytest.raises(ValueError):
            rn.validate_config(cfg)
