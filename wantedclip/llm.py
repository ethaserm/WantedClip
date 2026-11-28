"""Tiny LLM clients (stdlib only): Ollama (local, free) and any OpenAI-compatible API."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def extract_json(text: str):
    """Pull a JSON value out of a model reply (handles code fences, <think> blocks, chatter)."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S).strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(t[start:end + 1])
        except ValueError:
            pass
    raise LLMError(f"Model did not return valid JSON. Start of reply: {t[:200]!r}")


from . import __version__  # noqa: E402
from .net import relaxed_context  # noqa: E402

USER_AGENT = f"Mozilla/5.0 (compatible; WantedClip/{__version__}; +https://github.com/ethaserm/FreeOpusClip)"


def _request(url: str, body: dict | None, headers: dict | None, timeout: float):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method="POST" if body is not None else "GET",
        # Python's default User-Agent is blocked by Groq's firewall (HTTP 403, error code 1010), so say who we are
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT, **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=relaxed_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise LLMError(f"HTTP {e.code} from {url}: {detail}") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise LLMError(f"Could not reach {url}: {e}") from e


class _Base:
    name = "llm"

    def _chat(self, system: str, user: str) -> str:  # pragma: no cover - overridden
        raise NotImplementedError

    def ensure_ready(self) -> None:
        pass

    def complete_json(self, system: str, user: str, retries: int = 1):
        prompt, last = user, None
        for _ in range(retries + 1):
            try:
                return extract_json(self._chat(system, prompt))
            except LLMError as e:
                if not str(e).startswith("Model did not return valid JSON"):
                    raise
                last = e
                prompt = user + "\n\nYour previous reply was not valid JSON. Reply with ONLY the JSON object."
        raise last  # type: ignore[misc]


_PREFERRED = ("qwen2.5", "llama3.1", "llama3.2", "llama3", "mistral", "gemma", "qwen", "phi")


class OllamaLLM(_Base):
    def __init__(self, model: str | None = None, host: str | None = None, num_ctx: int = 8192):
        host = host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
        if not host.startswith("http"):
            host = "http://" + host
        self.host = host.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx

    @property
    def name(self) -> str:  # type: ignore[override]
        return f"ollama:{self.model}"

    def ensure_ready(self, timeout: float = 5) -> None:
        try:
            tags = _request(f"{self.host}/api/tags", None, None, timeout=timeout)
        except LLMError as e:
            raise LLMError(
                f"Can't reach Ollama at {self.host}. Open the Ollama app (or run `ollama serve`). ({e})"
            ) from e
        names = [m["name"] for m in tags.get("models", []) if "embed" not in m["name"]]
        if not names:
            raise LLMError("Ollama has no chat models installed. Try: ollama pull llama3.1:8b")
        if self.model is None:
            self.model = next((n for p in _PREFERRED for n in names if p in n), names[0])
        elif not any(n == self.model or n.split(":")[0] == self.model for n in names):
            raise LLMError(f"Ollama model '{self.model}' isn't installed. Installed: {', '.join(names)}")

    def _chat(self, system: str, user: str) -> str:
        body = {
            "model": self.model, "stream": False, "format": "json",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": 0.2, "num_ctx": self.num_ctx},
        }
        data = _request(f"{self.host}/api/chat", body, None, timeout=900)
        return data["message"]["content"]


class OpenAICompatLLM(_Base):
    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model
        self._json_mode = True

    @property
    def name(self) -> str:  # type: ignore[override]
        return f"{self.base_url.split('//')[-1].split('/')[0]}:{self.model}"

    def _chat(self, system: str, user: str) -> str:
        body = {
            "model": self.model, "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            data = _request(f"{self.base_url}/chat/completions", body, headers, timeout=300)
        except LLMError as e:
            if self._json_mode and "HTTP 400" in str(e):  # provider without JSON mode
                self._json_mode = False
                body.pop("response_format", None)
                data = _request(f"{self.base_url}/chat/completions", body, headers, timeout=300)
            else:
                raise
        return data["choices"][0]["message"]["content"]


# provider -> (base_url, api-key env var, default model). Model names change over time:
# override with --llm-model if a default stops working.
PRESETS = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "cerebras": ("https://api.cerebras.ai/v1", "CEREBRAS_API_KEY", "llama3.1-8b"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                   "meta-llama/llama-3.3-70b-instruct:free"),
    "openai": (None, "OPENAI_API_KEY", None),  # any OpenAI-compatible server: needs --llm-base-url
}


def make_llm(provider: str, model: str | None = None, base_url: str | None = None,
             api_key: str | None = None):
    """Return an LLM client, or None for provider 'none' (heuristic scoring)."""
    provider = (provider or "none").lower()
    if provider in ("none", "off", "heuristic"):
        return None
    if provider == "ollama":
        return OllamaLLM(model, host=base_url)
    if provider not in PRESETS:
        raise LLMError(f"Unknown LLM provider '{provider}'. Choose: ollama, {', '.join(PRESETS)}, none")
    preset_url, env_var, preset_model = PRESETS[provider]
    base_url, model = base_url or preset_url, model or preset_model
    api_key = api_key or os.environ.get(env_var, "")
    if not base_url:
        raise LLMError("--llm-base-url is required for the 'openai' provider")
    if not model:
        raise LLMError("--llm-model is required for the 'openai' provider")
    if not api_key:
        raise LLMError(f"Set the {env_var} environment variable (or pass --llm-api-key)")
    return OpenAICompatLLM(base_url, api_key, model)
