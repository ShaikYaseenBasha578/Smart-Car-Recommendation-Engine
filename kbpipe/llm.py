"""One adapter for every LLM call (brochure extraction and verification). Backends are chosen in config:
  gemini      Google Generative Language REST API (free tier works; key in GEMINI_API_KEY)
  openai      any OpenAI-compatible endpoint, e.g. Groq (key in GROQ_API_KEY) or a local server
  ollama      local models through Ollama
  claude_cli  the `claude -p` command (optional; not free)
  mock        tests
Keys come from environment variables only. Every call is logged (backend, model, tokens when reported, seconds)."""
import base64
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request


class LLMError(Exception):
    pass


class QuotaExhausted(LLMError):
    pass


def key_env(spec):
    """The environment variable a backend takes its key from ('' when none is configured)."""
    return spec.get("key_env") or ("GEMINI_API_KEY" if spec.get("kind") == "gemini" else "")


def _bad_key_chars(value):
    return any(c.isspace() or not c.isprintable() for c in value)


def mask(cfg, text):
    """`text` with every configured key value removed, also in the escaped forms an error message may carry it."""
    for env in {key_env(s) for s in cfg["llm"]["backends"].values()} - {""}:
        v = os.environ.get(env, "")
        if not v.strip():
            continue
        forms = {v, v.strip(), repr(v)[1:-1], repr(v.encode("utf-8", "replace"))[2:-1], json.dumps(v)[1:-1]}
        for f in sorted(forms, key=len, reverse=True):
            text = text.replace(f, "***")
    return text


def unusable(spec):
    """Why this backend cannot be used, or None when it can. Never contains a key value."""
    kind = spec.get("kind")
    if kind in ("gemini", "openai"):
        env = key_env(spec)
        if not env:
            return "no key_env is configured"
        value = os.environ.get(env, "")
        if not value.strip():
            return "%s is not set" % env
        return "%s holds a space or a control character" % env if _bad_key_chars(value) else None
    if kind == "claude_cli":
        return None if shutil.which("claude") else "the claude command is not on PATH"
    return None if kind in ("mock", "ollama") else "unknown backend kind %r" % kind


def checker_problem(cfg, role="verify"):
    """(error, warning) for a role before a run starts: error when none of its backends is usable, warning when only some are."""
    names = cfg["llm"][role]
    names = [names] if isinstance(names, str) else names
    good, why, unset = [], [], []
    for n in names:
        spec = cfg["llm"]["backends"][n]
        w = unusable(spec)
        if w is None:
            good.append(n)
        elif w == "%s is not set" % key_env(spec):
            unset.append(key_env(spec))
        else:
            why.append(w)
    unset = list(dict.fromkeys(unset))
    reasons = ["%s %s not set" % (" and ".join(unset), "are" if len(unset) > 1 else "is")] if unset else []
    reasons = "; ".join(reasons + list(dict.fromkeys(why)))
    if not good:
        fix = "Set them in ~/.zshrc" if len(unset) > 1 else ("Set it in ~/.zshrc" if unset else "Fix this")
        return "No AI checker is available: %s. %s, then close and reopen the panel." % (reasons or "none is configured", fix), None
    if reasons:
        return None, "only %s can check this run: %s" % (", ".join(good), reasons)
    return None, None


class Backend:
    def __init__(self, name, spec, calls_log=None, state_path=None):
        self.name, self.spec = name, spec
        self.kind, self.model = spec["kind"], spec.get("model", "")
        self.gap = 60.0 / max(1, spec.get("rpm", 10))
        self.daily = spec.get("daily_calls", 10 ** 9)
        self._last = 0.0
        self.calls = []
        self.calls_log = calls_log
        self.state_path = state_path
        self.mock = None

    # daily budget is kept per backend per UTC day so a rerun the same day does not overshoot a free tier
    def _used_today(self, add=0):
        if not self.state_path:
            return 0
        day = time.strftime("%Y-%m-%d", time.gmtime())
        st = {}
        if os.path.exists(self.state_path):
            with open(self.state_path) as f:
                st = json.load(f)
        key = "%s/%s" % (self.name, day)
        st[key] = st.get(key, 0) + add
        if add:
            with open(self.state_path, "w") as f:
                json.dump(st, f)
        return st[key]

    def _post(self, url, body, headers):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=dict(headers, **{"Content-Type": "application/json", "User-Agent": "kbpipe/1.0"}))
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read().decode())

    def complete(self, prompt, images=None, json_mode=True, label=""):
        """Return the model's text. images: list of PNG file paths."""
        if self.kind == "mock":
            return self.mock(prompt, images) if self.mock else "{}"
        if self._used_today() >= self.daily:
            raise QuotaExhausted("%s: daily call budget (%d) reached" % (self.name, self.daily))
        last_err = None
        for attempt in range(13):          # 429 per-minute waits can need many; other errors stop after 5 attempts
            if attempt >= 5 and not getattr(self, "_429", 0):
                break
            wait = self.gap - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            t0 = time.time()
            try:
                text, usage = self._call(prompt, images or [], json_mode)
                rec = {"backend": self.name, "model": self.model, "label": label, "seconds": round(time.time() - t0, 2),
                       "tokens_in": usage.get("in"), "tokens_out": usage.get("out"), "ok": True}
                self.calls.append(rec)
                self._429 = 0
                self._used_today(1)
                if self.calls_log:
                    with open(self.calls_log, "a") as f:
                        f.write(json.dumps(rec) + "\n")
                return text
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")[:1500]
                last_err = "HTTP %s %s" % (e.code, body)
                if e.code == 429:
                    self._429 = getattr(self, "_429", 0) + 1
                    per_minute = "per minute" in body.lower() or "(TPM)" in body or "(RPM)" in body or "PerMinute" in body
                    if "per day" in body.lower() or "daily" in body.lower() or "PerDay" in body or self._429 >= (12 if per_minute else 4):
                        raise QuotaExhausted("%s: %s" % (self.name, last_err))   # give way to the next backend instead of waiting
                    ra = e.headers.get("Retry-After")
                    import re as _re
                    m = _re.search(r"retry in ([0-9.]+)s", body, _re.I) or _re.search(r"try again in ([0-9.]+)s", body, _re.I)
                    time.sleep(min(90, max(5.0, float(ra)) if ra and ra.replace(".", "").isdigit() else (float(m.group(1)) + 2 if m else 20 * (attempt + 1))))
                elif e.code in (500, 502, 503, 504):
                    time.sleep(10 * (attempt + 1))
                elif e.code == 400 and json_mode and "json_validate_failed" in body:
                    json_mode = False        # the model could not produce strict JSON mode; ask for plain text, parse_json is tolerant
                    last_err = "HTTP 400 json_validate_failed (retrying without JSON mode)"
                else:
                    break
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = "%s" % e
                time.sleep(10 * (attempt + 1))
        raise LLMError("%s failed: %s" % (self.name, last_err))

    def _key(self):
        """The key, or an LLMError naming the variable: an empty or malformed key is never put in a request."""
        why = unusable(self.spec)
        if why:
            raise LLMError("%s: environment variable %s" % (self.name, why) if key_env(self.spec) else "%s: %s" % (self.name, why))
        return os.environ[key_env(self.spec)]

    def _call(self, prompt, images, json_mode):
        s = self.spec
        if self.kind == "gemini":
            key = self._key()
            parts = [{"text": prompt}]
            for p in images:
                with open(p, "rb") as f:
                    parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(f.read()).decode()}})
            cfg = {"temperature": 0}
            if json_mode:
                cfg["responseMimeType"] = "application/json"
            out = self._post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % self.model,
                             {"contents": [{"parts": parts}], "generationConfig": cfg}, {"x-goog-api-key": key})
            try:
                text = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"])
            except (KeyError, IndexError):
                raise LLMError("gemini returned no text: %s" % json.dumps(out)[:300])
            u = out.get("usageMetadata", {})
            return text, {"in": u.get("promptTokenCount"), "out": u.get("candidatesTokenCount")}
        if self.kind == "openai":
            key = self._key()
            content = [{"type": "text", "text": prompt}]
            for p in images:
                with open(p, "rb") as f:
                    content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(f.read()).decode()}})
            body = {"model": self.model, "temperature": 0, "messages": [{"role": "user", "content": content if images else prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            out = self._post(s["base_url"].rstrip("/") + "/chat/completions", body, {"Authorization": "Bearer " + key})
            u = out.get("usage", {})
            return out["choices"][0]["message"]["content"], {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")}
        if self.kind == "ollama":
            body = {"model": self.model, "prompt": prompt, "stream": False, "options": {"temperature": 0}}
            if json_mode:
                body["format"] = "json"
            if images:
                body["images"] = [base64.b64encode(open(p, "rb").read()).decode() for p in images]
            out = self._post(s["base_url"].rstrip("/") + "/api/generate", body, {})
            return out.get("response", ""), {"in": out.get("prompt_eval_count"), "out": out.get("eval_count")}
        if self.kind == "claude_cli":
            # Images: the CLI may only Read files under its working directory, so copy them into a private temp folder
            # and run there; the prompt names them by their short file names.
            import tempfile
            work = None
            try:
                if images:
                    work = tempfile.mkdtemp(prefix="kbpipe_img_")
                    names = []
                    for i, p in enumerate(images, 1):
                        n = "img%d.png" % i
                        shutil.copyfile(p, os.path.join(work, n))
                        names.append(n)
                    prompt += "\nRead these image files first (use the Read tool): " + ", ".join(names)
                r = subprocess.run(["claude", "-p", prompt, "--model", self.model, "--output-format", "json",
                                    "--tools", "Read" if images else "", "--strict-mcp-config", "--disable-slash-commands",
                                    "--setting-sources", "", "--no-session-persistence"],
                                   capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600,
                                   cwd=work or os.path.expanduser("~/carrec_kb_cache"))
            finally:
                if work:
                    shutil.rmtree(work, ignore_errors=True)
            import re as _re
            limit = lambda t: bool(_re.search(r"usage limit|limit reached|hit your (\d+-hour |weekly |session )?limit|reached your limit|hour limit|limit will reset|rate limit|quota|out of (extra )?usage|too many requests|overloaded_error|resets? at", t or "", _re.I))
            if r.returncode != 0:
                msg = (r.stderr or "")
                try:
                    msg += " " + str(json.loads(r.stdout).get("result"))
                except ValueError:
                    pass
                msg += " " + (r.stdout or "")[:600]
                raise (QuotaExhausted if limit(msg) else LLMError)("claude cli: %s" % msg[:300])
            out = json.loads(r.stdout)
            if out.get("is_error"):
                msg = str(out.get("result"))
                raise (QuotaExhausted if limit(msg) else LLMError)("claude cli: %s" % msg[:300])
            if out.get("permission_denials"):
                raise LLMError("claude cli: tool use denied: %s" % json.dumps(out["permission_denials"])[:300])
            u = out.get("usage") or {}
            return out.get("result", ""), {"in": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                                           + (u.get("cache_creation_input_tokens") or 0), "out": u.get("output_tokens")}
        raise LLMError("unknown backend kind %r" % self.kind)


class Chain:
    """Backends tried in order. A backend that runs out of quota or fails is skipped for the rest of the run."""
    def __init__(self, backends):
        self.backends, self.dead = backends, set()
        self.last = None              # name of the backend that answered the latest call

    @property
    def name(self):
        live = [b for b in self.backends if b.name not in self.dead]
        return live[0].name if live else "none"

    @property
    def model(self):
        live = [b for b in self.backends if b.name not in self.dead]
        return live[0].model if live else "none"

    @property
    def calls(self):
        return [c for b in self.backends for c in b.calls]

    def complete(self, prompt, images=None, json_mode=True, label=""):
        err = None
        for b in self.backends:
            if b.name in self.dead:
                continue
            try:
                out = b.complete(prompt, images=images, json_mode=json_mode, label=label)
                self.last = b.name
                return out
            except QuotaExhausted as e:
                self.dead.add(b.name)
                self.dead_why = getattr(self, "dead_why", {})
                self.dead_why[b.name] = str(e)[:200]
                err = e
            except LLMError as e:
                err = e
        if all(b.name in self.dead for b in self.backends):
            raise QuotaExhausted("every backend for this role is out of quota: %s" % err)
        raise LLMError(str(err))


def get(cfg, role, run_dir=None, exclude=()):
    """Backend chain for a role: 'extract', 'verify', 'verify_image', 'brochure_read' or 'brochure_check'.
    `exclude`: backend names or model ids that must not be in the chain (a checker never uses the backend that read)."""
    names = cfg["llm"][role]
    names = [names] if isinstance(names, str) else names
    ex = {str(x) for x in exclude}
    names = [n for n in names if n not in ex and cfg["llm"]["backends"][n].get("model") not in ex]
    if not names:
        raise LLMError("no backend left for role %s after excluding %s" % (role, sorted(ex)))
    # a backend whose key is missing or malformed is left out, so that running out of quota on the others is reported as quota.
    # With none left they all stay: the error then names the variable.
    names = [n for n in names if cfg["llm"]["backends"][n]["kind"] not in ("gemini", "openai")
             or not unusable(cfg["llm"]["backends"][n])] or names
    os.makedirs(cfg["cache_dir"], exist_ok=True)
    return Chain([Backend(n, cfg["llm"]["backends"][n], calls_log=os.path.join(run_dir, "llm_calls.jsonl") if run_dir else None,
                          state_path=os.path.join(cfg["cache_dir"], "llm_budget.json")) for n in names])


def parse_json(text):
    """Tolerant JSON read: strips code fences and leading prose."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("no JSON object in the reply")
    return json.loads(t[i:j + 1])
