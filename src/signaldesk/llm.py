import logging
import os
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable

import httpx
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger(__name__)

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_ANTHROPIC_MODEL = "claude-haiku-5-5"


class LLMError(Exception):
    pass


class _Retryable(Exception):
    pass

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_DASHES = str.maketrans({"\u2010": "-", "\u2011": "-"})
def clean_output(text: str | None) -> str:
    """Trim whitespace and strip a wrapping code fence if the model added one."""
    text = _THINK.sub("", text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text.translate(_DASHES)


def _error_text(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        err = data.get("error", data)
        message = err.get("message") if isinstance(err, dict) else str(err)
        return str(message or "")[:200]
    except Exception:
        return resp.text[:200]


class LLMClient(ABC):
    name: str

    @abstractmethod
    def complete(self, system: str, user: str, max_tokens: int = 400) -> str:
        """Return the model's text answer. Raises LLMError on failure."""


class StubLLM(LLMClient):
    """For tests: answers from a queue or a function, and records every call."""

    name = "stub"

    def __init__(self, responses=None, responder: Callable[[str, str], str] | None = None):
        self.calls: list[tuple[str, str]] = []
        self._responses = list(responses or [])
        self._responder = responder

    def complete(self, system: str, user: str, max_tokens: int = 400) -> str:
        self.calls.append((system, user))
        if self._responder:
            return clean_output(self._responder(system, user))
        if not self._responses:
            raise LLMError("stub has no more responses")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return clean_output(item)


class _HTTPClient(LLMClient):
    def __init__(
    self, http: httpx.Client | None = None, sleep=time.sleep, max_attempts: int = 4,
    min_tokens: int = 0,
    ):
        self._http = http or httpx.Client(timeout=60)
        self._sleep = sleep
        self._max_attempts = max_attempts
        self._min_tokens = min_tokens

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential_jitter(initial=1, max=20),
            retry=retry_if_exception_type(_Retryable),
            sleep=self._sleep,
            reraise=True,
        )
        try:
            for attempt in retrying:
                with attempt:
                    try:
                        resp = self._http.post(url, headers=headers, json=body)
                    except httpx.TransportError as exc:
                        # Only the type: the message could contain the URL.
                        raise _Retryable(type(exc).__name__) from None
                    if resp.status_code == 429 or resp.status_code >= 500:
                        raise _Retryable(f"HTTP {resp.status_code}")
                    if resp.status_code >= 400:
                        message = _error_text(resp)
                        raise LLMError(f"{self.name}: HTTP {resp.status_code}: {message}")
                    try:
                        return resp.json()
                    except ValueError:
                        raise LLMError(f"{self.name}: the response was not JSON") from None
        except _Retryable as exc:
            raise LLMError(f"{self.name}: unavailable after retries: {exc}") from None


class AnthropicLLM(_HTTPClient):
    name = "anthropic"

    def __init__(self, api_key: str, model: str = DEFAULT_ANTHROPIC_MODEL, **kwargs):
        super().__init__(**kwargs)
        self._key = api_key.strip()
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int = 400) -> str:
        max_tokens = max(max_tokens, self._min_tokens)
        data = self._post(
            ANTHROPIC_URL,
            {
                "x-api-key": self._key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            {
                "model": self.model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
        )
        blocks = data.get("content") or []
        text = "".join(
            b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
        )
        text = clean_output(text)
        if not text:
            raise LLMError("anthropic: the answer was empty")
        return text


class OpenAICompatLLM(_HTTPClient):
    """Any endpoint that speaks the OpenAI chat-completions format."""

    name = "openai_compat"

    def __init__(self, base_url: str, api_key: str, model: str, **kwargs):
        super().__init__(**kwargs)
        self._url = base_url.strip().rstrip("/") + "/chat/completions"
        self._key = api_key.strip()
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int = 400) -> str:
        max_tokens = max(max_tokens, self._min_tokens)
        data = self._post(
            self._url,
            {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
            {
                "model": self.model,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        try:
            text = clean_output(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            raise LLMError("openai_compat: unexpected response shape") from None
        if not text:
            raise LLMError("openai_compat: the answer was empty")
        return text


def llm_from_env(**kwargs) -> LLMClient:
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not provider or not key:
        raise LLMError("set LLM_PROVIDER and LLM_API_KEY")
    model = os.environ.get("LLM_MODEL", "").strip()
    raw_tokens = os.environ.get("LLM_MAX_TOKENS", "").strip()
    if raw_tokens:
        try:
            kwargs.setdefault("min_tokens", int(raw_tokens))
        except ValueError:
            raise LLMError("LLM_MAX_TOKENS must be a whole number") from None
    if provider == "anthropic":
        return AnthropicLLM(key, model or DEFAULT_ANTHROPIC_MODEL, **kwargs)
    if provider == "openai_compat":
        base = os.environ.get("LLM_BASE_URL", "").strip()
        if not base or not model:
            raise LLMError("openai_compat needs LLM_BASE_URL and LLM_MODEL")
        return OpenAICompatLLM(base, key, model, **kwargs)
    raise LLMError(f"unknown LLM_PROVIDER {provider!r}")