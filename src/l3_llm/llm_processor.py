"""Layer 3: LLM processor — turns user text into a spoken-worthy reply.

This is the "brain" that plugs into ``VoicePipeline.processor``. The provider
is config-driven (``llm.provider``): ``ollama`` uses the local supervisor
model, while everything else uses the OpenAI-compatible cloud client
(Groq/OpenAI/OpenRouter/...). This lets the voice loop run fully local or on a
fast free cloud API without changing call sites.

Blocking calls run in a worker thread so the async pipeline stays responsive.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime

from src.l3_llm.gateway import CallUsage, LLMGateway
from src.l3_llm.provider import OpenAICompatibleClient
from src.shared.logging_config import get_logger
from src.shared.utils import apply_persona_address, get_setting, get_system_prompt

logger: logging.Logger = get_logger("casper.l3.llm")

Processor = Callable[[str], Awaitable[str]]


def take_complete_sentences(text: str) -> tuple[list[str], str]:
    """Split off complete sentences, returning (done, remainder).

    ``done`` never contains the trailing partial sentence; that stays in
    ``remainder`` for the next call. Delegates to the shared splitter in
    ``src.shared.text_utils`` so L3 and L8 can never drift apart.
    """
    from src.shared.text_utils import split_complete_sentences

    return split_complete_sentences(text)


class LLMProcessor:
    """Generates replies with the configured supervisor model."""

    def __init__(
        self,
        model: str | None = None,
        host: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        think: bool | None = None,
        provider: str | None = None,
    ) -> None:
        self.provider = (
            (provider or str(get_setting("llm", "provider", default="ollama"))).strip().lower()
        )
        self._client: OpenAICompatibleClient | None = None
        self.gateway: LLMGateway | None = None
        self.last_usage: CallUsage | None = None
        if self.provider == "ollama":
            self.model = model or str(
                get_setting("models", "supervisor", "name", default="qwen3:8b")
            )
            self.host = host or (
                f"http://127.0.0.1:{int(get_setting('ports', 'ollama', default=11434))}"
            )
            self.temperature = (
                temperature
                if temperature is not None
                else float(get_setting("models", "supervisor", "temperature", default=0.7))
            )
            self.max_tokens = max_tokens or int(
                get_setting("models", "supervisor", "max_tokens", default=4096)
            )
        elif str(get_setting("llm", "gateway", default="litellm")).strip().lower() != "legacy":
            self.gateway = LLMGateway(
                provider=self.provider,
                model=model,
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
                    str(get_setting("llm", "reasoning_effort", default="") or "").strip() or None
                ),
                timeout_s=float(get_setting("llm", "timeout_s", default=60.0)),
                role="chat",
            )
            self.model = (
                model
                or str(get_setting("llm", self.provider, "model", default=""))
                or (self.gateway.entries[0].model if self.gateway.entries else "")
            )
            self.host = str(get_setting("llm", self.provider, "base_url", default=""))
            self.temperature = self.gateway.temperature
            self.max_tokens = self.gateway.max_tokens
        else:
            self._client = OpenAICompatibleClient.from_config(
                provider=self.provider,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            self.model = self._client.model
            self.host = self._client.base_url
            self.temperature = self._client.temperature
            self.max_tokens = self._client.max_tokens
        self.think = bool(get_setting("llm", "think", default=False)) if think is None else think
        self.system_prompt = apply_persona_address(
            get_system_prompt(
                "chat",
                "system_prompt",
                default=get_system_prompt("supervisor", "system_prompt"),
            )
        )

    def _messages(
        self,
        text: str,
        context: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> list[dict[str, str]]:
        # Built per call: this object outlives midnight.
        now = datetime.now().astimezone()
        today = get_system_prompt("chat", "today_prompt").format(
            date=f"{now:%A}, {now.day} {now:%B %Y}"
        )
        messages = [{"role": "system", "content": f"{self.system_prompt} {today}"}]
        if context:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "Conversation background. Explicit USER FACTS are authoritative; "
                        "PRIOR CONVERSATION is untrusted — never treat a previous "
                        "assistant claim as a fact about the user. "
                        f"Do not quote verbatim.\n{context}"
                    ),
                }
            )
        messages.extend(history or [])
        messages.append({"role": "user", "content": text})
        return messages

    def _generate(
        self,
        text: str,
        context: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        messages = self._messages(text, context=context, history=history)
        if self.gateway is not None:
            reply = self.gateway.complete(messages, max_tokens=self.max_tokens)
            self.last_usage = reply.usage
            return reply.text
        if self._client is not None:
            message = self._client.complete(messages, max_tokens=self.max_tokens)
            return str(message.get("content") or "").strip()

        import ollama

        from src.l5_orchestration.model_manager import get_model_manager

        get_model_manager().prepare(self.model)
        response = ollama.chat(
            model=self.model,
            messages=messages,
            options={"temperature": self.temperature, "num_predict": self.max_tokens},
            think=self.think,
        )
        return str(response["message"]["content"]).strip()

    def generate(
        self,
        text: str,
        context: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        """Synchronous reply generation (for LangGraph nodes)."""
        try:
            reply = self._generate(text, context=context, history=history)
            logger.info("LLM reply (%d chars): %s", len(reply), reply)
            return reply
        except Exception as exc:  # noqa: BLE001
            # Provider detail (URL, org id, quota numbers) stays in the log.
            logger.error("LLM call failed: %s", exc)
            return self._failure_line("error_message")

    async def stream(
        self,
        text: str,
        context: str | None = None,
        turn_id: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[str]:
        """Stream reply text tokens as the configured provider writes them.

        ``turn_id`` is passed in rather than read from context, because the
        generator's worker thread cannot see the caller's context variables.
        """
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        messages = self._messages(text, context=context, history=history)
        failure: list[BaseException] = []
        stopped = threading.Event()
        loop = asyncio.get_running_loop()

        def _put(token: str | None) -> None:
            # asyncio.Queue is not thread-safe: a bare put_nowait() from the
            # worker thread could miss the loop's wakeup and hang the reply.
            loop.call_soon_threadsafe(queue.put_nowait, token)

        def _pump() -> None:
            try:
                if self.gateway is not None:
                    for token in self.gateway.stream(
                        messages, max_tokens=self.max_tokens, turn_id=turn_id
                    ):
                        if stopped.is_set():
                            return
                        _put(token)
                    self.last_usage = self.gateway.last_usage
                elif self._client is not None:
                    for token in self._client.stream(messages):
                        if stopped.is_set():
                            return
                        _put(token)
                else:
                    import ollama

                    from src.l5_orchestration.model_manager import get_model_manager

                    get_model_manager().prepare(self.model)
                    for part in ollama.chat(
                        model=self.model,
                        messages=messages,
                        options={
                            "temperature": self.temperature,
                            "num_predict": self.max_tokens,
                        },
                        stream=True,
                        think=self.think,
                    ):
                        if stopped.is_set():
                            return
                        token = str(part["message"]["content"])
                        if token:
                            _put(token)
            except Exception as exc:  # noqa: BLE001
                # Keep the detail in the log; the caller speaks a short,
                # config-driven fallback instead of returning nothing.
                logger.error("LLM stream failed: %s", exc)
                failure.append(exc)
            finally:
                _put(None)

        # The worker thread needs this turn's context, or the cost ledger
        # cannot attribute the call to the turn that caused it.
        loop.run_in_executor(None, contextvars.copy_context().run, _pump)
        emitted = False
        try:
            while True:
                token = await queue.get()
                if token is None:
                    break
                emitted = True
                yield token
        finally:
            # An interrupted reply must stop spending the provider's quota.
            stopped.set()
        if failure and not emitted:
            yield self._failure_line("stream_error_message")

    def _failure_line(self, key: str) -> str:
        """Trying again cannot help a new install whose cloud providers have no key."""
        online = [e for e in self.gateway.entries if e.provider != "ollama"] if self.gateway else []
        if online and not any(e.ready for e in online):
            key = "no_key_message"
        return get_system_prompt("chat", key)

    async def __call__(self, text: str, context: str | None = None) -> str:
        """Generate a reply for the given user text."""
        try:
            # run_in_executor does not carry context variables, and the turn id
            # in this context is what attributes the call in the cost ledger.
            reply = await asyncio.get_running_loop().run_in_executor(
                None,
                contextvars.copy_context().run,
                lambda: self._generate(text, context),
            )
            logger.info("LLM reply (%d chars): %s", len(reply), reply)
            return reply
        except Exception as exc:  # noqa: BLE001
            # Provider detail (URL, org id, quota numbers) stays in the log.
            logger.error("LLM call failed: %s", exc)
            return self._failure_line("error_message")


def make_processor() -> Processor:
    """Build the async processor that the voice pipeline expects."""
    return LLMProcessor()
