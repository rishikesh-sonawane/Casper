"""Unit tests for the OpenAI-compatible cloud provider (L3)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal, Self

import pytest

from src.l3_llm.provider import OpenAICompatibleClient, ProviderError


class _FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        payload: dict[str, Any] | None = None,
        lines: Sequence[str | bytes] | None = None,
        text: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self._lines = list(lines or [])
        self.text = text
        self.headers = headers or {}

    def json(self) -> dict[str, Any]:
        return self._payload

    def iter_lines(self, decode_unicode: bool = False) -> list[str | bytes]:
        return list(self._lines)

    def close(self) -> None:
        return None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        return False


def _client(api_key: str = "test-key", retry_attempts: int = 1) -> OpenAICompatibleClient:
    return OpenAICompatibleClient(
        base_url="https://api.groq.com/openai/v1",
        model="openai/gpt-oss-120b",
        api_key=api_key,
        api_key_env="GROQ_API_KEY",
        reasoning_effort="low",
        retry_attempts=retry_attempts,
    )


class TestComplete:
    def test_parses_content_and_sends_provider_payload(self, monkeypatch):
        captured: dict[str, Any] = {}

        def fake_post(url, **kwargs):
            captured["url"] = url
            captured.update(kwargs)
            return _FakeResponse(payload={"choices": [{"message": {"content": "hello"}}]})

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        message = client.complete([{"role": "user", "content": "hi"}])

        assert message["content"] == "hello"
        assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
        assert captured["headers"]["Authorization"] == "Bearer test-key"
        assert captured["json"]["model"] == "openai/gpt-oss-120b"
        assert captured["json"]["max_completion_tokens"] == 800
        assert captured["json"]["reasoning_effort"] == "low"
        assert captured["json"]["stream"] is False

    def test_passes_tools_and_returns_tool_calls(self, monkeypatch):
        captured: dict[str, Any] = {}

        def fake_post(url, **kwargs):
            captured.update(kwargs)
            return _FakeResponse(
                payload={
                    "choices": [
                        {
                            "message": {
                                "content": "",
                                "tool_calls": [{"function": {"name": "coding"}}],
                            }
                        }
                    ]
                }
            )

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        tools = [{"type": "function", "function": {"name": "coding"}}]
        message = client.complete([{"role": "user", "content": "x"}], tools=tools, max_tokens=64)

        assert message["tool_calls"][0]["function"]["name"] == "coding"
        assert captured["json"]["tools"] == tools
        assert captured["json"]["tool_choice"] == "auto"
        assert captured["json"]["max_completion_tokens"] == 64

    def test_http_error_raises_with_key_hint(self, monkeypatch):
        def fake_post(url, **kwargs):
            return _FakeResponse(status_code=401, text="invalid api key")

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        with pytest.raises(ProviderError, match="GROQ_API_KEY"):
            client.complete([{"role": "user", "content": "hi"}])

    def test_rate_limit_error_mentions_quota(self, monkeypatch):
        def fake_post(url, **kwargs):
            return _FakeResponse(status_code=429, text="rate limit")

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        with pytest.raises(ProviderError, match="Rate limit"):
            client.complete([{"role": "user", "content": "hi"}])

    def test_rate_limit_is_retried_once(self, monkeypatch):
        calls: list[int] = []

        def fake_post(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return _FakeResponse(status_code=429, text="rate limit")
            return _FakeResponse(payload={"choices": [{"message": {"content": "after retry"}}]})

        client = _client(retry_attempts=2)
        monkeypatch.setattr(client._session, "post", fake_post)
        message = client.complete([{"role": "user", "content": "hi"}])

        assert message["content"] == "after retry"
        assert len(calls) == 2

    def test_rate_limit_waits_the_providers_hint(self, monkeypatch):
        calls: list[int] = []
        waits: list[float] = []

        def fake_post(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return _FakeResponse(
                    status_code=429,
                    text="Rate limit reached. Please try again in 5.745s.",
                )
            return _FakeResponse(payload={"choices": [{"message": {"content": "after retry"}}]})

        client = _client(retry_attempts=2)
        monkeypatch.setattr(client._session, "post", fake_post)
        monkeypatch.setattr("src.l3_llm.provider.time.sleep", waits.append)

        assert client.complete([{"role": "user", "content": "hi"}])["content"] == ("after retry")
        assert calls == [1, 1]
        # The hint plus the buffer: retrying at the boundary lands in another
        # 429 (measured against the live provider).
        assert waits and 7.6 <= waits[0] <= 8.0

    def test_a_hint_above_the_ceiling_fails_fast(self, monkeypatch):
        calls: list[int] = []

        def fake_post(url, **kwargs):
            calls.append(1)
            return _FakeResponse(
                status_code=429,
                text="Rate limit reached. Please try again in 52.5s.",
            )

        client = OpenAICompatibleClient(
            base_url="https://api.groq.com/openai/v1",
            model="openai/gpt-oss-120b",
            api_key="test-key",
            retry_attempts=2,
            retry_max_wait_s=10.0,
        )
        monkeypatch.setattr(client._session, "post", fake_post)

        with pytest.raises(ProviderError) as excinfo:
            client.complete([{"role": "user", "content": "hi"}])
        assert excinfo.value.retry_after_s == pytest.approx(52.5)
        assert calls == [1]

    def test_retry_after_header_is_honoured(self, monkeypatch):
        calls: list[int] = []
        waits: list[float] = []

        def fake_post(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return _FakeResponse(status_code=429, headers={"Retry-After": "3"})
            return _FakeResponse(payload={"choices": [{"message": {"content": "after retry"}}]})

        client = _client(retry_attempts=2)
        monkeypatch.setattr(client._session, "post", fake_post)
        monkeypatch.setattr("src.l3_llm.provider.time.sleep", waits.append)

        client.complete([{"role": "user", "content": "hi"}])
        assert waits and 4.9 <= waits[0] <= 5.2

    def test_other_errors_are_not_retried(self, monkeypatch):
        calls: list[int] = []

        def fake_post(url, **kwargs):
            calls.append(1)
            return _FakeResponse(status_code=401, text="invalid api key")

        client = _client(retry_attempts=2)
        monkeypatch.setattr(client._session, "post", fake_post)
        with pytest.raises(ProviderError, match="GROQ_API_KEY"):
            client.complete([{"role": "user", "content": "hi"}])
        assert len(calls) == 1

    def test_missing_api_key_raises_before_request(self):
        client = _client(api_key="")
        with pytest.raises(ProviderError, match="GROQ_API_KEY is not set"):
            client.complete([{"role": "user", "content": "hi"}])

    def test_empty_choices_raise(self, monkeypatch):
        def fake_post(url, **kwargs):
            return _FakeResponse(payload={"choices": []})

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        with pytest.raises(ProviderError, match="no choices"):
            client.complete([{"role": "user", "content": "hi"}])


class TestStream:
    def test_parses_sse_content_and_ignores_control_lines(self, monkeypatch):
        lines = [
            ": ping",
            "",
            'data: {"choices":[{"delta":{"content":"Hi"}}]}',
            'data: {"choices":[{"delta":{"content":" there"}}]}',
            'data: {"choices":[{"delta":{}}]}',
            "data: [DONE]",
        ]

        def fake_post(url, **kwargs):
            assert kwargs["json"]["stream"] is True
            return _FakeResponse(lines=lines)

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        assert "".join(client.stream([{"role": "user", "content": "hi"}])) == "Hi there"

    def test_stream_decodes_utf8_bytes(self, monkeypatch):
        lines = [
            b'data: {"choices":[{"delta":{"content":"you\xe2\x80\x99d"}}]}',
            b"data: [DONE]",
        ]

        def fake_post(url, **kwargs):
            return _FakeResponse(lines=lines)

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        assert "".join(client.stream([{"role": "user", "content": "hi"}])) == "you\u2019d"

    def test_malformed_chunk_is_skipped(self, monkeypatch):
        lines = [
            "data: not-json",
            'data: {"choices":[{"delta":{"content":"ok"}}]}',
        ]

        def fake_post(url, **kwargs):
            return _FakeResponse(lines=lines)

        client = _client()
        monkeypatch.setattr(client._session, "post", fake_post)
        assert "".join(client.stream([{"role": "user", "content": "hi"}])) == "ok"

    def test_rate_limit_is_retried_before_the_first_token(self, monkeypatch):
        calls: list[int] = []
        lines = ['data: {"choices":[{"delta":{"content":"ok"}}]}']

        def fake_post(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return _FakeResponse(status_code=429, text="rate limit")
            return _FakeResponse(lines=lines)

        client = _client(retry_attempts=2)
        monkeypatch.setattr(client._session, "post", fake_post)
        assert "".join(client.stream([{"role": "user", "content": "hi"}])) == "ok"
        assert len(calls) == 2


class TestFromConfig:
    def test_reads_groq_settings(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "from-env")
        client = OpenAICompatibleClient.from_config(provider="groq")
        assert client.base_url == "https://api.groq.com/openai/v1"
        assert client.model == "openai/gpt-oss-120b"
        assert client.api_key == "from-env"
        assert client.api_key_env == "GROQ_API_KEY"
        assert client.reasoning_effort == "low"
        assert client.retry_attempts == 2
        assert client.retry_backoff_s == 2.0

    def test_explicit_reasoning_and_timeout_overrides(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "from-env")
        client = OpenAICompatibleClient.from_config(
            provider="groq",
            reasoning_effort="medium",
            timeout_s=42,
        )
        assert client.reasoning_effort == "medium"
        assert client.timeout_s == 42
