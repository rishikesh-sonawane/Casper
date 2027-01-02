"""Unit tests for the LLM processor (L3)."""

from __future__ import annotations

from datetime import datetime

import pytest

from src.l3_llm.gateway import CallUsage, LLMGateway, LLMReply
from src.l3_llm.llm_processor import (
    LLMProcessor,
    make_processor,
    take_complete_sentences,
)
from src.l3_llm.provider import OpenAICompatibleClient, ProviderError
from src.shared.utils import get_setting


class TestTakeCompleteSentences:
    def test_single_sentence_stays_in_remainder(self):
        done, rest = take_complete_sentences("Hello")
        assert done == []
        assert rest == "Hello"

    def test_complete_sentence_split(self):
        done, rest = take_complete_sentences("Hello. How are you?")
        assert done == ["Hello."]
        assert rest == "How are you?"

    def test_multiple_complete_sentences(self):
        done, rest = take_complete_sentences("One. Two! Three? still going")
        assert done == ["One.", "Two!", "Three?"]
        assert rest == "still going"

    def test_newline_boundary(self):
        done, rest = take_complete_sentences("Line one\nLine two")
        assert done == ["Line one\n"]
        assert rest == "Line two"

    def test_no_boundary_returns_empty(self):
        done, rest = take_complete_sentences("no punctuation here")
        assert done == []
        assert rest == "no punctuation here"


class TestLLMProcessor:
    def test_defaults_from_config(self):
        proc = LLMProcessor()
        assert proc.provider == "gemini"
        assert proc.model == "gemini-3.1-flash-lite"
        assert proc.host == "https://generativelanguage.googleapis.com/v1beta/openai"
        assert proc.system_prompt  # loaded from config/system_prompts.json
        assert "function calling" not in proc.system_prompt.lower()
        assert "use function calling" not in proc.system_prompt.lower()

    def test_ollama_provider_uses_local_model_defaults(self):
        proc = LLMProcessor(provider="ollama")
        assert proc.model == "qwen3:8b"
        assert proc.host == "http://127.0.0.1:11434"

    def test_overrides_win(self):
        proc = LLMProcessor(model="qwen2.5-coder:7b", temperature=0.2, max_tokens=512)
        assert proc.model == "qwen2.5-coder:7b"
        assert proc.temperature == 0.2
        assert proc.max_tokens == 512

    @pytest.mark.asyncio
    async def test_generate_returns_reply(self, monkeypatch):

        def fake_chat(**kwargs):
            assert kwargs["model"] == "qwen3:8b"
            assert kwargs["think"] is False
            return {"message": {"content": "  A thoughtful answer.  "}}

        monkeypatch.setattr("ollama.chat", fake_chat)
        proc = LLMProcessor(provider="ollama")
        reply = await proc("hello casper")
        assert reply == "A thoughtful answer."

    @pytest.mark.asyncio
    async def test_failure_falls_back_gracefully(self, monkeypatch):
        def fake_chat(**kwargs):
            raise RuntimeError("ollama down")

        monkeypatch.setattr("ollama.chat", fake_chat)
        proc = LLMProcessor(provider="ollama")
        reply = await proc("hello casper")
        assert "Sorry" in reply

    @pytest.mark.asyncio
    async def test_stream_yields_tokens(self, monkeypatch):
        def fake_chat(**kwargs):
            assert kwargs["stream"] is True
            assert kwargs["think"] is False
            for token in ["Hello", "!", " ", "How", " ", "are", " ", "you", "?"]:
                yield {"message": {"content": token}}

        monkeypatch.setattr("ollama.chat", fake_chat)
        proc = LLMProcessor(provider="ollama")
        tokens = [t async for t in proc.stream("hello casper")]
        assert "".join(tokens) == "Hello! How are you?"

    @pytest.mark.asyncio
    async def test_stream_failure_speaks_one_fallback(self, monkeypatch):
        # A silent stream (e.g. provider HTTP 429) used to return an empty
        # reply; the user must hear that the model is unreachable.
        def fake_chat(**kwargs):
            raise RuntimeError("ollama down")

        monkeypatch.setattr("ollama.chat", fake_chat)
        proc = LLMProcessor(provider="ollama")
        tokens = [t async for t in proc.stream("hello casper")]
        assert len(tokens) == 1
        assert "language model" in tokens[0]

    @pytest.mark.asyncio
    async def test_stream_failure_after_tokens_keeps_partial_reply(self, monkeypatch):
        def fake_chat(**kwargs):
            yield {"message": {"content": "Hello"}}
            raise RuntimeError("connection dropped")

        monkeypatch.setattr("ollama.chat", fake_chat)
        proc = LLMProcessor(provider="ollama")
        tokens = [t async for t in proc.stream("hello casper")]
        assert tokens == ["Hello"]

    def test_messages_carry_todays_date_and_history(self):
        processor = LLMProcessor(provider="ollama")
        history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
        messages = processor._messages("and tomorrow?", history=history)
        now = datetime.now().astimezone()
        assert f"{now:%A}, {now.day} {now:%B %Y}" in messages[0]["content"]
        assert messages[1:] == [*history, {"role": "user", "content": "and tomorrow?"}]

    def test_make_processor_returns_callable(self):
        proc = make_processor()
        assert callable(proc)


class TestCloudProvider:
    @pytest.mark.asyncio
    async def test_cloud_generate_returns_reply(self, monkeypatch):
        def fake_complete(self, messages, *, tools=None, max_tokens=None, turn_id=None):
            assert self.entries[0].provider == "groq"
            return LLMReply(text="Cloud answer.", usage=CallUsage(provider="groq"))

        monkeypatch.setattr(LLMGateway, "complete", fake_complete)
        proc = LLMProcessor(provider="groq")
        assert await proc("hello casper") == "Cloud answer."
        assert proc.last_usage is not None

    @pytest.mark.asyncio
    async def test_cloud_stream_yields_tokens(self, monkeypatch):
        def fake_stream(self, messages, *, max_tokens=None, turn_id=None):
            yield from ["Hello", "!", " How", " are you?"]
            self.last_usage = CallUsage(provider="groq", tokens_in=3, tokens_out=4)

        monkeypatch.setattr(LLMGateway, "stream", fake_stream)
        proc = LLMProcessor(provider="groq")
        tokens = [t async for t in proc.stream("hello casper")]
        assert "".join(tokens) == "Hello! How are you?"
        assert proc.last_usage is not None
        assert proc.last_usage.tokens_out == 4

    @pytest.mark.asyncio
    async def test_cloud_missing_key_fails_gracefully(self, monkeypatch):
        for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
            monkeypatch.setenv(name, "")

        def fake_complete(self, *args, **kwargs):
            raise ProviderError("GROQ_API_KEY is not set.")

        monkeypatch.setattr(LLMGateway, "complete", fake_complete)
        proc = LLMProcessor(provider="groq")
        assert "GEMINI_API_KEY" in await proc("hello casper")

    def test_provider_detail_is_not_spoken(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "a-key")
        detail = (
            "https://api.groq.com/openai/v1 returned HTTP 429: org_01abc tokens "
            "per minute (TPM): Limit 8000, Used 7583. Upgrade to Dev Tier."
        )

        def fake_complete(self, *args, **kwargs):
            raise ProviderError(detail, status_code=429)

        monkeypatch.setattr(LLMGateway, "complete", fake_complete)
        proc = LLMProcessor(provider="groq")
        reply = proc.generate("hello casper")

        assert "Sorry" in reply
        for leaked in ("HTTP", "429", "api.groq", "org_", "TPM", "Dev Tier"):
            assert leaked not in reply

    def test_legacy_mode_still_uses_the_http_client(self, monkeypatch):
        """`llm.gateway: legacy` is the documented rollback."""
        real = get_setting

        def fake_setting(*keys, default=None):
            if keys == ("llm", "gateway"):
                return "legacy"
            return real(*keys, default=default)

        def fake_complete(self, messages, *, tools=None, max_tokens=None):
            return {"content": "legacy answer"}

        monkeypatch.setattr("src.l3_llm.llm_processor.get_setting", fake_setting)
        monkeypatch.setattr(OpenAICompatibleClient, "complete", fake_complete)

        proc = LLMProcessor(provider="groq")
        assert proc.gateway is None
        assert proc.generate("hello casper") == "legacy answer"


@pytest.mark.parametrize(
    ("key", "line"), [("", "no_key_message"), ("a-key", "stream_error_message")]
)
async def test_a_missing_key_is_named_instead_of_try_again(monkeypatch, key, line):
    from src.l3_llm.gateway import GatewayError, LLMGateway
    from src.shared.utils import get_system_prompt

    for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.setenv(name, key)

    def nobody_answers(*args, **kwargs):
        raise GatewayError("nobody", attempts=[])

    monkeypatch.setattr(LLMGateway, "stream", nobody_answers)
    said = [token async for token in LLMProcessor().stream("hi")]
    assert said == [get_system_prompt("chat", line)]
