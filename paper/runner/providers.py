"""LLM providers for the paper runner: Gemini (Google AI Studio REST), Groq (OpenAI-compatible REST), and a mock.

Every provider exposes call(system, user) -> ProviderResult, or raises ProviderError.
API keys are read only from the environment (GEMINI_API_KEY, GROQ_API_KEY) and sent only in request headers,
never in URLs. Nothing here logs or returns a key.
"""
import os
import time
from dataclasses import dataclass, field

import requests

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
KEY_ENV = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}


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
    except (TypeError, ValueError):
        return None


def _post(session, url, headers, body, timeout_s):
    try:
        resp = session.post(url, headers=headers, json=body, timeout=timeout_s)
    except requests.Timeout as e:
        raise ProviderError(f"timeout: {type(e).__name__}", retryable=True) from None
    except requests.ConnectionError as e:
        raise ProviderError(f"connection error: {type(e).__name__}", retryable=True) from None
    if resp.status_code == 429 or resp.status_code >= 500:
        raise ProviderError(f"HTTP {resp.status_code}", retryable=True, status_code=resp.status_code,
                            retry_after_s=_retry_after(resp), raw=resp.text[:2000])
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

    def __init__(self, model_id, temperature, max_output_tokens, timeout_s=60, session=None, **_):
        self.model_id = model_id
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.timeout_s = timeout_s
        self.session = session or requests.Session()
        self._key = api_key("groq")

    def call(self, system, user):
        body = {"model": self.model_id, "temperature": self.temperature, "max_tokens": self.max_output_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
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


class MockProvider:
    """Deterministic offline provider. `script` maps a user message (or "*") to a list of outcomes consumed per
    call: "ok", "429", "500", "400", "timeout". Calls with no scripted outcome succeed."""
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
        if outcome == "400":
            raise ProviderError("HTTP 400", retryable=False, status_code=400)
        text = f"[mock {self.model_id}] reply to: {user}"
        n_in, n_out = (len(system) + len(user)) // 4, len(text) // 4
        usage = {"input_tokens": n_in, "output_tokens": n_out, "thinking_tokens": None, "total_tokens": n_in + n_out}
        return ProviderResult(text, self.model_id, "STOP", usage, {"mock": True, "text": text})


PROVIDERS = {"gemini": GeminiProvider, "groq": GroqProvider, "mock": MockProvider}


def make_provider(model_cfg, timeout_s):
    cls = PROVIDERS[model_cfg["provider"]]
    kwargs = {"model_id": model_cfg["model_id"], "temperature": model_cfg["temperature"],
              "max_output_tokens": model_cfg["max_output_tokens"], "timeout_s": timeout_s}
    if model_cfg["provider"] == "gemini":
        kwargs["extra_generation_config"] = model_cfg.get("extra_generation_config")
    if model_cfg["provider"] == "mock":
        kwargs.update(model_cfg.get("mock", {}))
        kwargs.pop("timeout_s")
    return cls(**kwargs)
