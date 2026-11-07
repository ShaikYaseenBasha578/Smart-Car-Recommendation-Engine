"""LLM providers for the paper runner: Gemini (Google AI Studio REST), Groq (OpenAI-compatible REST),
Anthropic (official `anthropic` SDK), and a mock.

Every provider exposes call(system, user) -> ProviderResult, or raises ProviderError. ProviderResult.usage always
has input_tokens / output_tokens / thinking_tokens / total_tokens (None where the API does not report one).
API keys are read only from the environment (GEMINI_API_KEY, GROQ_API_KEY, ANTHROPIC_API_KEY) and sent only in
request headers, never in URLs. Nothing here logs or returns a key.
"""
import os
import re
import time
from dataclasses import dataclass, field

import requests

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
KEY_ENV = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}


@dataclass
class ProviderResult:
    text: str
    model_id_returned: str
    finish_reason: str
    usage: dict
    raw: dict


@dataclass
class ProviderError(Exception):
    message: str
    retryable: bool
    status_code: int = None
    retry_after_s: float = None
    raw: object = field(default=None)
    quota_exhausted: bool = False  # HTTP 429 whose body names a daily / per-day quota (see is_daily_quota)

    def __str__(self):
        return f"{self.message} (status={self.status_code}, retryable={self.retryable})"


class MissingKeyError(RuntimeError):
    pass


def api_key(provider):
    env = KEY_ENV[provider]
    key = os.environ.get(env)
    if not key:
        raise MissingKeyError(f"{env} is not set")
    return key


def secret_values():
    """Values that must never appear in any output; used for redaction."""
    return [v for v in (os.environ.get(e) for e in KEY_ENV.values()) if v]


def _retry_after(resp):
    try:
        return float(resp.headers.get("Retry-After"))
    except (AttributeError, TypeError, ValueError):
        return None


# A 429 is a daily-quota exhaustion (not a per-minute limit) when its body names a per-day quota. Gemini:
# "requests per day limit exceeded" / quotaId "...PerDay..."; Groq: "on requests per day (RPD)" / "(TPD)".
# Per-minute 429s ("per minute", "RPM", "TPM", quotaId "...PerMinute...") do not match.
DAILY_QUOTA_RE = re.compile(r"per[ _-]?day|PerDay|\bdaily\b|\(RPD\)|\(TPD\)|\bRPD\b|\bTPD\b", re.IGNORECASE)


def is_daily_quota(status_code, body):
    return status_code == 429 and bool(body) and bool(DAILY_QUOTA_RE.search(str(body)))


def _post(session, url, headers, body, timeout_s):
    try:
        resp = session.post(url, headers=headers, json=body, timeout=timeout_s)
    except requests.Timeout as e:
        raise ProviderError(f"timeout: {type(e).__name__}", retryable=True) from None
    except requests.ConnectionError as e:
        raise ProviderError(f"connection error: {type(e).__name__}", retryable=True) from None
    if resp.status_code == 429 or resp.status_code >= 500:
        quota = is_daily_quota(resp.status_code, resp.text)
        raise ProviderError(f"HTTP {resp.status_code}" + (" daily quota exhausted" if quota else ""),
                            retryable=not quota, status_code=resp.status_code,
                            retry_after_s=_retry_after(resp), raw=resp.text[:2000], quota_exhausted=quota)
    if resp.status_code != 200:
        raise ProviderError(f"HTTP {resp.status_code}", retryable=False, status_code=resp.status_code,
                            raw=resp.text[:2000])
    try:
        return resp.json()
    except ValueError:
        raise ProviderError("response is not JSON", retryable=True, status_code=200, raw=resp.text[:2000]) from None


class GeminiProvider:
    name = "gemini"

    def __init__(self, model_id, temperature, max_output_tokens, timeout_s=60, extra_generation_config=None,
                 session=None):
        self.model_id = model_id
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.timeout_s = timeout_s
        self.extra = dict(extra_generation_config or {})
        self.session = session or requests.Session()
        self._key = api_key("gemini")

    def call(self, system, user):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": dict({"temperature": self.temperature, "maxOutputTokens": self.max_output_tokens},
                                     **self.extra),
        }
        headers = {"x-goog-api-key": self._key, "Content-Type": "application/json"}
        raw = _post(self.session, GEMINI_URL.format(model=self.model_id), headers, body, self.timeout_s)
        cands = raw.get("candidates") or []
        if cands:
            parts = (cands[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            finish = cands[0].get("finishReason", "UNKNOWN")
        else:  # prompt blocked: a real model outcome, recorded with empty text
            text = ""
            finish = "BLOCKED:" + str((raw.get("promptFeedback") or {}).get("blockReason", "UNKNOWN"))
        um = raw.get("usageMetadata") or {}
        usage = {"input_tokens": um.get("promptTokenCount"), "output_tokens": um.get("candidatesTokenCount"),
                 "thinking_tokens": um.get("thoughtsTokenCount"), "total_tokens": um.get("totalTokenCount")}
        return ProviderResult(text, raw.get("modelVersion", ""), finish, usage, raw)


class GroqProvider:
    name = "groq"

    def __init__(self, model_id, temperature, max_output_tokens, timeout_s=60, session=None, extra_params=None, **_):
        self.model_id = model_id
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.timeout_s = timeout_s
        self.extra = dict(extra_params or {})  # e.g. {"reasoning_effort": "medium"} for gpt-oss models
        self.session = session or requests.Session()
        self._key = api_key("groq")

    def call(self, system, user):
        body = dict({"model": self.model_id, "temperature": self.temperature, "max_tokens": self.max_output_tokens,
                     "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                    **self.extra)
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        raw = _post(self.session, GROQ_URL, headers, body, self.timeout_s)
        choices = raw.get("choices") or []
        if not choices:
            raise ProviderError("no choices in response", retryable=True, status_code=200, raw=raw)
        msg = choices[0].get("message") or {}
        u = raw.get("usage") or {}
        usage = {"input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"),
                 "thinking_tokens": None, "total_tokens": u.get("total_tokens")}
        return ProviderResult(msg.get("content") or "", raw.get("model", ""), choices[0].get("finish_reason", ""),
                              usage, raw)


class AnthropicProvider:
    """Claude via the official `anthropic` SDK (Messages API).

    The installed SDK (>= 2.0) sends anthropic-version 2026-10-21, on which `temperature` / `top_p` / `top_k` are
    rejected on every model, and Claude Opus 5.5 rejects them anyway; so no sampling parameter is sent and
    `temperature` must be None in the config. Thinking cannot be disabled on Opus 5.5; depth is pinned with
    `effort` (output_config.effort; the API default on Opus 5.5 is "medium"). No refusal fallbacks are configured:
    a fallback would answer with a different model and break per-model attribution. SDK retries are off
    (max_retries=0) so the runner's own retry loop and attempt count apply.
    """
    name = "anthropic"

    def __init__(self, model_id, temperature, max_output_tokens, timeout_s=120, effort=None, client=None, **_):
        if temperature is not None:
            raise ValueError("anthropic provider: temperature must be null (the API rejects sampling parameters)")
        self.model_id = model_id
        self.max_output_tokens = max_output_tokens
        self.effort = effort
        if client is None:
            import anthropic
            client = anthropic.Anthropic(api_key=api_key("anthropic"), max_retries=0, timeout=timeout_s)
        self.client = client

    def call(self, system, user):
        import anthropic
        kwargs = {"model": self.model_id, "max_tokens": self.max_output_tokens, "system": system,
                  "messages": [{"role": "user", "content": user}]}
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        try:
            resp = self.client.messages.create(**kwargs)
        except anthropic.RateLimitError as e:
            body = _err_body(e)
            quota = is_daily_quota(429, body)
            raise ProviderError("HTTP 429" + (" daily quota exhausted" if quota else ""), retryable=not quota,
                                status_code=429, retry_after_s=_retry_after(e.response), raw=body,
                                quota_exhausted=quota) from None
        except anthropic.APIStatusError as e:
            retry = e.status_code >= 500 or e.status_code in (408, 409)
            raise ProviderError(f"HTTP {e.status_code}", retryable=retry, status_code=e.status_code,
                                retry_after_s=_retry_after(e.response), raw=_err_body(e)) from None
        except anthropic.APITimeoutError:
            raise ProviderError("timeout: APITimeoutError", retryable=True) from None
        except anthropic.APIConnectionError:
            raise ProviderError("connection error: APIConnectionError", retryable=True) from None
        text = "".join(b.text for b in resp.content if b.type == "text")
        finish = resp.stop_reason or ""
        details = getattr(resp, "stop_details", None)
        if finish == "refusal" and details is not None:
            finish = f"refusal:{getattr(details, 'category', None)}"
        u = resp.usage
        usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens, "thinking_tokens": None,
                 "total_tokens": (u.input_tokens or 0) + (u.output_tokens or 0),
                 "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", None),
                 "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", None)}
        return ProviderResult(text, resp.model, finish, usage, resp.to_dict())


def _err_body(e):
    try:
        return e.response.text[:2000]
    except AttributeError:
        return None


class MockProvider:
    """Deterministic offline provider. `script` maps a user message (or "*") to a list of outcomes consumed per
    call: "ok", "429" (per-minute), "429day" (daily quota), "500", "400",
    "timeout". Calls with no scripted outcome succeed."""
    name = "mock"

    def __init__(self, model_id="mock-1", temperature=0, max_output_tokens=256, script=None, latency_s=0.0, **_):
        self.model_id = model_id
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.latency_s = latency_s
        self.calls = []

    def call(self, system, user):
        self.calls.append(user)
        queue = self.script.get(user) or self.script.get("*")
        outcome = queue.pop(0) if queue else "ok"
        if self.latency_s:
            time.sleep(self.latency_s)
        if outcome == "timeout":
            raise ProviderError("timeout: ReadTimeout", retryable=True)
        if outcome in ("429", "500", "503"):
            raise ProviderError(f"HTTP {outcome}", retryable=True, status_code=int(outcome))
        if outcome == "429day":
            raise ProviderError("HTTP 429 daily quota exhausted", retryable=False, status_code=429,
                                raw="Quota exceeded: requests per day limit exceeded", quota_exhausted=True)
        if outcome == "400":
            raise ProviderError("HTTP 400", retryable=False, status_code=400)
        text = f"[mock {self.model_id}] reply to: {user}"
        n_in, n_out = (len(system) + len(user)) // 4, len(text) // 4
        usage = {"input_tokens": n_in, "output_tokens": n_out, "thinking_tokens": None, "total_tokens": n_in + n_out}
        return ProviderResult(text, self.model_id, "STOP", usage, {"mock": True, "text": text})


PROVIDERS = {"gemini": GeminiProvider, "groq": GroqProvider, "anthropic": AnthropicProvider, "mock": MockProvider}


def make_provider(model_cfg, timeout_s):
    cls = PROVIDERS[model_cfg["provider"]]
    kwargs = {"model_id": model_cfg["model_id"], "temperature": model_cfg["temperature"],
              "max_output_tokens": model_cfg["max_output_tokens"], "timeout_s": timeout_s}
    if model_cfg["provider"] == "gemini":
        kwargs["extra_generation_config"] = model_cfg.get("extra_generation_config")
    if model_cfg["provider"] == "groq":
        kwargs["extra_params"] = model_cfg.get("extra_params")
    if model_cfg["provider"] == "anthropic":
        kwargs["effort"] = model_cfg.get("effort")
    if model_cfg["provider"] == "mock":
        kwargs.update(model_cfg.get("mock", {}))
        kwargs.pop("timeout_s")
    return cls(**kwargs)
