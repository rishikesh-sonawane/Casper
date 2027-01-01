"""OpenAI-compatible chat provider for cloud LLMs (Groq, OpenAI, ...).

One thin HTTP client covers every vendor that speaks the OpenAI Chat
Completions schema, so switching providers is a config change:

    llm:
      provider: groq
      groq:
        base_url: https://api.groq.com/openai/v1
        model: openai/gpt-oss-120b
        api_key_env: GROQ_API_KEY

Ollama remains available through the native ``ollama`` client when
``llm.provider`` is ``ollama``.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterator
from typing import Any

import requests

from src.shared.logging_config import get_logger
from src.shared.utils import get_env, get_setting

logger: logging.Logger = get_logger("casper.l3.provider")

_DEFAULT_TIMEOUT_S = 60.0
_ERROR_DETAIL_CHARS = 300
_RETRY_HINT_RE = re.compile(r"try again in\s+([\d.]+)\s*(ms|s|m|h)?", re.IGNORECASE)
_RETRY_HINT_SECONDS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}


def _retry_hint_seconds(text: str) -> float | None:
    """Read the provider's own wait hint ("Please try again in 5.745s")."""
    match = _RETRY_HINT_RE.search(text or "")
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    unit = (match.group(2) or "s").lower()
    return value * _RETRY_HINT_SECONDS.get(unit, 1.0)


class ProviderError(RuntimeError):
    """A cloud LLM call failed (missing key, HTTP error, bad response)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_s = retry_after_s

    @property
    def retryable(self) -> bool:
        """Only a rate limit is worth another attempt."""
        return self.status_code == 429


class OpenAICompatibleClient:
    """Minimal streaming + tool-call client for OpenAI-compatible endpoints."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        api_key_env: str = "",
        temperature: float = 0.55,
        max_tokens: int = 800,
        reasoning_effort: str | None = None,
        timeout_s: float = _DEFAULT_TIMEOUT_S,
        retry_attempts: int = 1,
        retry_backoff_s: float = 0.0,
        retry_max_wait_s: float = 20.0,
        retry_hint_buffer_s: float = 2.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.api_key_env = api_key_env
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort
        self.timeout_s = timeout_s
        self.retry_attempts = max(1, retry_attempts)
        self.retry_backoff_s = max(0.0, retry_backoff_s)
        self.retry_max_wait_s = max(0.0, retry_max_wait_s)
        self.retry_hint_buffer_s = max(0.0, retry_hint_buffer_s)
        self._session = requests.Session()

    @classmethod
    def from_config(
        cls,
        *,
        provider: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        timeout_s: float | None = None,
    ) -> OpenAICompatibleClient:
        """Build a client from ``config/settings.yaml -> llm``."""
        name = (provider or str(get_setting("llm", "provider", default="groq"))).strip().lower()
        base_url = str(get_setting("llm", name, "base_url", default="")).strip()
        if not base_url:
            raise ProviderError(
                f"No base_url configured for LLM provider '{name}' "
                f"(config/settings.yaml -> llm.{name}.base_url)"
            )
        configured_model = str(get_setting("llm", name, "model", default="")).strip()
        api_key_env = str(get_setting("llm", name, "api_key_env", default="")).strip()
        return cls(
            base_url=base_url,
            model=model or configured_model,
            api_key=get_env(api_key_env, "") if api_key_env else "",
            api_key_env=api_key_env,
            temperature=(
                temperature
                if temperature is not None
                else float(get_setting("llm", "temperature", default=0.55))
            ),
            max_tokens=(
                max_tokens
                if max_tokens is not None
                else int(get_setting("llm", "max_tokens", default=800))
            ),
            reasoning_effort=(
                reasoning_effort.strip()
                if reasoning_effort is not None and reasoning_effort.strip()
                else (str(get_setting("llm", "reasoning_effort", default="") or "").strip() or None)
            ),
            timeout_s=(
                timeout_s
                if timeout_s is not None
                else float(get_setting("llm", "timeout_s", default=_DEFAULT_TIMEOUT_S))
            ),
            retry_attempts=int(get_setting("llm", "retry", "max_attempts", default=1)),
            retry_backoff_s=float(get_setting("llm", "retry", "backoff_s", default=0.0)),
            retry_max_wait_s=float(get_setting("llm", "retry", "max_wait_s", default=20.0)),
            retry_hint_buffer_s=float(get_setting("llm", "retry", "hint_buffer_s", default=2.0)),
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Return the first choice's ``message`` dict (content + tool_calls)."""
        attempt = 0
        while True:
            attempt += 1
            response = self._session.post(
                self._url(),
                headers=self._headers(),
                json=self._payload(messages, stream=False, tools=tools, max_tokens=max_tokens),
                timeout=self.timeout_s,
            )
            response.encoding = "utf-8"
            try:
                self._raise_for_status(response)
            except ProviderError as exc:
                if not self._should_retry(exc, attempt):
                    raise
                wait = self._retry_wait(exc)
                assert wait is not None
                logger.warning("LLM provider rate limited; retrying in %.1fs", wait)
                time.sleep(wait)
                continue
            break
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError("LLM endpoint returned invalid JSON") from exc
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("LLM endpoint returned no choices")
        message = choices[0].get("message") or {}
        return dict(message)

    def _retry_wait(self, exc: ProviderError) -> float | None:
        """Seconds to wait before retrying, or None to give up now.

        The provider states how long its window needs ("try again in 27.5s");
        a fixed short backoff retries inside the same window and fails anyway.
        When the hint exceeds ``retry_max_wait_s`` the turn fails fast instead
        of stalling the conversation.
        """
        hint = exc.retry_after_s
        if hint is None:
            return self.retry_backoff_s
        if self.retry_max_wait_s and hint > self.retry_max_wait_s:
            logger.warning(
                "Provider asked for %.1fs, above the %.1fs ceiling; not retrying",
                hint,
                self.retry_max_wait_s,
            )
            return None
        # Retrying exactly at the stated boundary still lands inside the window
        # (measured: 16.1 s hint + 0.25 s retried into another 429); the buffer
        # is what makes the second attempt succeed.
        return hint + self.retry_hint_buffer_s

    def _should_retry(self, exc: ProviderError, attempt: int) -> bool:
        return exc.retryable and attempt < self.retry_attempts and self._retry_wait(exc) is not None

    def _open_stream(self, messages: list[dict[str, Any]]) -> requests.Response:
        """POST a streaming request, retrying a rate limit before any token."""
        attempt = 0
        while True:
            attempt += 1
            response = self._session.post(
                self._url(),
                headers=self._headers(),
                json=self._payload(messages, stream=True),
                timeout=self.timeout_s,
                stream=True,
            )
            response.encoding = "utf-8"
            try:
                self._raise_for_status(response)
            except ProviderError as exc:
                response.close()
                if not self._should_retry(exc, attempt):
                    raise
                wait = self._retry_wait(exc)
                assert wait is not None
                logger.warning("LLM provider rate limited; retrying in %.1fs", wait)
                time.sleep(wait)
                continue
            return response

    def stream(self, messages: list[dict[str, Any]]) -> Iterator[str]:
        """Yield content deltas as the model writes them."""
        with self._open_stream(messages) as response:
            for raw in response.iter_lines(decode_unicode=False):
                line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
                token = self._parse_sse_line(line)
                if token is None:
                    continue
                if token:
                    yield token

    def _url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            hint = " Set it in .env." if self.api_key_env else ""
            raise ProviderError(f"{self.api_key_env or 'LLM API key'} is not set.{hint}")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

    def _payload(
        self,
        messages: list[dict[str, Any]],
        *,
        stream: bool,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_completion_tokens": max_tokens or self.max_tokens,
            "stream": stream,
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        return payload

    def _raise_for_status(self, response: requests.Response) -> None:
        if response.status_code < 400:
            return
        body = response.text or ""
        detail = body.strip().replace("\n", " ")[:_ERROR_DETAIL_CHARS]
        hint = ""
        retry_after_s: float | None = None
        if response.status_code == 401:
            hint = f" Check {self.api_key_env or 'the API key'} in .env."
        elif response.status_code == 429:
            hint = " Rate limit or quota hit; wait a moment or check the provider limits."
            retry_after_s = _retry_hint_seconds(body)
            header = response.headers.get("Retry-After")
            if retry_after_s is None and header:
                try:
                    retry_after_s = float(header)
                except ValueError:
                    retry_after_s = None
        raise ProviderError(
            f"{self.base_url} returned HTTP {response.status_code}: {detail}{hint}",
            status_code=response.status_code,
            retry_after_s=retry_after_s,
        )

    @staticmethod
    def _parse_sse_line(raw: str | None) -> str | None:
        """Decode one SSE line. Returns None for non-data control lines."""
        if not raw:
            return None
        line = raw.strip()
        if not line.startswith("data:"):
            return None
        data = line[len("data:") :].strip()
        if data == "[DONE]":
            return None
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError:
            logger.debug("Skipping malformed SSE chunk: %s", data[:120])
            return None
        choices = chunk.get("choices") or []
        if not choices:
            return None
        delta = choices[0].get("delta") or {}
        content = delta.get("content")
        return str(content) if content else ""
