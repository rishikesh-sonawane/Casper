"""P3 gates: fallback chain, per-call deadlines, retry hints and cost accounting."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.l3_llm import gateway as gw
from src.l3_llm.gateway import (
    CallUsage,
    ChainEntry,
    CostLedger,
    GatewayError,
    LLMGateway,
    chain_entries,
    gateway_status,
)
from src.l3_llm.provider import ProviderError
from src.shared.turn_trace import TurnTrace, current_turn_id, turn_scope


class FakeLLM:
    """Records each attempt and answers whatever the script says."""

    def __init__(self, script: list[object]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if not self.script:
            raise AssertionError("unexpected extra call")
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


def response(text: str, *, tokens_in: int = 10, tokens_out: int = 5) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=tokens_in, completion_tokens=tokens_out),
    )


def chunk(text: str | None, usage: object = None) -> SimpleNamespace:
    delta = SimpleNamespace(content=text)
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=delta)] if text is not None else [],
        usage=usage,
    )


def make_gateway(
    tmp_path: Path,
    completion: FakeLLM,
    *,
    entries: list[ChainEntry] | None = None,
    pricing: dict[str, object] | None = None,
) -> LLMGateway:
    return LLMGateway(
        entries=entries
        or [
            ChainEntry("groq", "groq/openai/gpt-oss-120b", api_key="gsk-test"),
            ChainEntry("gemini", "gemini/gemini-2.5-flash", api_key="gm-test"),
        ],
        ledger=CostLedger(tmp_path / "ledger.db"),
        completion_fn=completion,
        pricing=pricing
        or {"groq/openai/gpt-oss-120b": {"input_per_1m": 1.0, "output_per_1m": 2.0}},
        max_attempts=2,
        retry_max_wait_s=20.0,
        retry_hint_buffer_s=0.0,
    )


def messages() -> list[dict[str, str]]:
    return [{"role": "user", "content": "hello"}]


# --- chain resolution ------------------------------------------------------


class TestChain:
    def test_config_chain_resolves_each_provider(self, monkeypatch):
        monkeypatch.setattr(
            gw, "get_env", lambda name, default="": {"GROQ_API_KEY": "gsk"}.get(name, default)
        )
        entries = chain_entries()
        assert [entry.provider for entry in entries] == ["gemini", "groq", "ollama"]
        assert entries[0].model == "gemini/gemini-3.1-flash-lite"
        assert entries[0].ready is False
        assert entries[1].model == "groq/openai/gpt-oss-120b"
        assert entries[1].ready is True
        # The local provider needs no key: it is the offline floor of the chain.
        assert entries[2].model.startswith("ollama/")
        assert entries[2].ready is True
        assert entries[2].api_base.startswith("http://127.0.0.1")

    def test_ready_follows_the_key(self, monkeypatch):
        keys = {"GROQ_API_KEY": "gsk", "GEMINI_API_KEY": "gm"}
        monkeypatch.setattr(gw, "get_env", lambda name, default="": keys.get(name, default))
        entries = chain_entries()
        assert [entry.ready for entry in entries] == [True, True, True]

    def test_agent_head_moves_to_front_with_its_own_model(self):
        entries = chain_entries(provider="gemini", model="gemini-2.5-pro")
        assert [entry.provider for entry in entries] == ["gemini", "groq", "ollama"]
        assert entries[0].model == "gemini/gemini-2.5-pro"

    def test_configured_provider_is_always_the_head(self):
        # Health and the caller use this function, so the advertised order must
        # be the order actually tried.
        assert chain_entries()[0].provider == "gemini"
        assert chain_entries(provider="ollama")[0].provider == "ollama"

    def test_duplicate_providers_appear_once(self):
        entries = chain_entries(provider="groq")
        assert [entry.provider for entry in entries].count("groq") == 1


# --- failover --------------------------------------------------------------


class TestFailover:
    def test_invalid_primary_is_replaced_by_the_secondary(self, tmp_path):
        fake = FakeLLM(
            [ProviderError("401 invalid api key", status_code=401), response("second provider")]
        )
        reply = make_gateway(tmp_path, fake).complete(messages())

        assert reply.text == "second provider"
        assert reply.usage.provider == "gemini"
        assert reply.usage.attempts == 1
        assert [call["model"] for call in fake.calls] == [
            "groq/openai/gpt-oss-120b",
            "gemini/gemini-2.5-flash",
        ]

    def test_a_timeout_moves_on_without_stalling(self, tmp_path):
        fake = FakeLLM(
            [ProviderError("Request timed out", status_code=None), response("fast provider")]
        )
        reply = make_gateway(tmp_path, fake).complete(messages())

        assert reply.text == "fast provider"
        assert reply.usage.provider == "gemini"

    def test_each_attempt_carries_its_own_deadline(self, tmp_path):
        fake = FakeLLM([response("ok")])
        gateway = make_gateway(
            tmp_path,
            fake,
            entries=[
                ChainEntry("groq", "groq/x", api_key="k", timeout_s=7.5),
                ChainEntry("gemini", "gemini/y", api_key="k", timeout_s=9.0),
            ],
        )
        gateway.complete(messages())
        assert fake.calls[0]["timeout"] == 7.5

    def test_total_failure_names_every_provider(self, tmp_path):
        fake = FakeLLM(
            [ProviderError("boom", status_code=500), ProviderError("nope", status_code=401)]
        )
        with pytest.raises(GatewayError) as caught:
            make_gateway(tmp_path, fake).complete(messages())

        assert "groq" in str(caught.value) and "gemini" in str(caught.value)
        assert len(caught.value.attempts) == 2


# --- retry hints -----------------------------------------------------------


class TestRetry:
    def test_rate_limit_waits_the_stated_hint_and_succeeds(self, tmp_path, monkeypatch):
        waits: list[float] = []
        monkeypatch.setattr("src.l3_llm.gateway.time.sleep", lambda seconds: waits.append(seconds))
        fake = FakeLLM(
            [
                ProviderError(
                    "Rate limit reached. Please try again in 1.5s",
                    status_code=429,
                    retry_after_s=1.5,
                ),
                response("after the wait", tokens_in=100, tokens_out=50),
            ]
        )
        ledger = CostLedger(tmp_path / "ledger.db")
        gateway = make_gateway(tmp_path, fake)
        gateway.ledger = ledger

        reply = gateway.complete(messages(), turn_id="turn-1")

        assert waits == [1.5]
        assert reply.text == "after the wait"
        assert reply.usage.attempts == 2
        # One row, not two: a retried 429 must not be billed twice.
        assert ledger.summary()["calls"] == 1
        assert ledger.turn_total("turn-1")["calls"] == 1

    def test_hint_above_the_ceiling_fails_over_instead_of_waiting(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "src.l3_llm.gateway.time.sleep", lambda seconds: pytest.fail("no sleep")
        )
        fake = FakeLLM(
            [
                ProviderError("try again in 52s", status_code=429, retry_after_s=52.0),
                response("secondary took it"),
            ]
        )
        reply = make_gateway(tmp_path, fake).complete(messages())

        assert reply.text == "secondary took it"
        assert reply.usage.provider == "gemini"

    def test_rate_limit_without_a_hint_fails_over(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "src.l3_llm.gateway.time.sleep", lambda seconds: pytest.fail("no sleep")
        )
        fake = FakeLLM([ProviderError("throttled", status_code=429), response("next")])
        assert make_gateway(tmp_path, fake).complete(messages()).text == "next"


# --- cost ------------------------------------------------------------------


class TestCost:
    def test_cost_arithmetic_uses_the_configured_price(self, tmp_path):
        fake = FakeLLM([response("priced", tokens_in=1_000_000, tokens_out=500_000)])
        reply = make_gateway(tmp_path, fake).complete(messages())

        # 1M input at $1/1M + 0.5M output at $2/1M
        assert reply.usage.cost_usd == pytest.approx(2.0)
        assert reply.usage.priced is True

    def test_unknown_price_is_recorded_as_unpriced_not_free(self, tmp_path):
        fake = FakeLLM([response("mystery")])
        gateway = make_gateway(
            tmp_path,
            fake,
            entries=[ChainEntry("local", "local/unknown-model-xyz", api_key="k")],
            pricing={},
        )
        gateway.pricing = {}
        reply = gateway.complete(messages())

        assert reply.usage.priced is False
        assert reply.usage.cost_usd == 0.0

    def test_ledger_sums_today_and_per_turn(self, tmp_path):
        ledger = CostLedger(tmp_path / "ledger.db")
        fake = FakeLLM(
            [response("a", tokens_in=10, tokens_out=10), response("b", tokens_in=20, tokens_out=10)]
        )
        gateway = make_gateway(tmp_path, fake)
        gateway.ledger = ledger

        gateway.complete(messages(), turn_id="t1")
        gateway.complete(messages(), turn_id="t2")

        today = ledger.summary()
        assert today["calls"] == 2
        assert today["tokens_in"] == 30
        assert today["tokens_out"] == 20
        assert ledger.turn_total("t1")["tokens_in"] == 10
        assert ledger.turn_total("missing")["calls"] == 0
        assert ledger.recent()[0]["calls"] == 2


# --- streaming -------------------------------------------------------------


class TestStream:
    def test_stream_fails_over_before_the_first_token(self, tmp_path):
        def completion(**kwargs):
            if kwargs["model"].startswith("groq/"):
                raise ProviderError("429", status_code=429)
            return iter(
                [
                    chunk("Hello"),
                    chunk(" there"),
                    chunk(None, {"prompt_tokens": 4, "completion_tokens": 2}),
                ]
            )

        gateway = make_gateway(tmp_path, completion)  # type: ignore[arg-type]
        tokens = list(gateway.stream(messages()))

        assert "".join(tokens) == "Hello there"
        assert gateway.last_usage is not None
        assert gateway.last_usage.provider == "gemini"
        assert gateway.last_usage.tokens_in == 4
        assert gateway.last_usage.tokens_out == 2

    def test_vendor_error_raised_while_streaming_fails_over(self, tmp_path):
        class NotFoundError(Exception):
            status_code = 404

        def completion(**kwargs):
            if kwargs["model"].startswith("groq/"):

                def retired() -> Iterator[SimpleNamespace]:
                    raise NotFoundError("model retired")
                    yield

                return retired()
            return iter([chunk("Hello")])

        gateway = make_gateway(tmp_path, completion)  # type: ignore[arg-type]
        assert list(gateway.stream(messages())) == ["Hello"]

    def test_stream_failure_after_a_token_does_not_restart(self, tmp_path):
        calls: list[str] = []

        def completion(**kwargs):
            calls.append(str(kwargs["model"]))
            if kwargs["model"].startswith("groq/"):

                def broken() -> Iterator[SimpleNamespace]:
                    yield chunk("Half an answer")
                    raise ProviderError("connection dropped", status_code=500)

                return broken()
            return iter([chunk("unused")])

        gateway = make_gateway(tmp_path, completion)  # type: ignore[arg-type]
        stream = gateway.stream(messages())
        assert next(stream) == "Half an answer"
        with pytest.raises(ProviderError):
            next(stream)

        # The failure came after a token, so the secondary was never asked:
        # restarting would repeat the first half of the answer.
        assert calls == ["groq/openai/gpt-oss-120b"]

    def test_stream_without_usage_records_no_bill(self, tmp_path):
        def completion(**kwargs):
            return iter([chunk("only text")])

        ledger = CostLedger(tmp_path / "ledger.db")
        gateway = make_gateway(tmp_path, completion)  # type: ignore[arg-type]
        gateway.ledger = ledger
        assert "".join(gateway.stream(messages())) == "only text"
        assert ledger.summary()["tokens_out"] == 0


# --- turn attribution ------------------------------------------------------


class TestTurnAttribution:
    def test_usage_is_attributed_to_the_active_turn(self, tmp_path):
        ledger = CostLedger(tmp_path / "ledger.db")
        gateway = make_gateway(tmp_path, FakeLLM([response("hi")]))
        gateway.ledger = ledger

        assert current_turn_id() == ""
        with turn_scope("turn-abc"):
            assert current_turn_id() == "turn-abc"
            gateway.complete(messages())

        assert ledger.turn_total("turn-abc")["calls"] == 1
        assert current_turn_id() == ""


class TestProcessorTrace:
    def test_trace_carries_the_turn_cost(self, tmp_path, monkeypatch):
        from src.l5_orchestration.processor import OrchestratorProcessor

        ledger = CostLedger(tmp_path / "ledger.db")
        gateway = make_gateway(tmp_path, FakeLLM([response("hi", tokens_in=1000, tokens_out=1000)]))
        gateway.ledger = ledger

        class _Chat:
            last_usage: CallUsage | None = None

            def generate(self, text: str, context: str | None = None) -> str:
                gateway.complete(messages())
                self.last_usage = gateway.last_usage
                return "hi"

        chat = _Chat()
        processor = OrchestratorProcessor.__new__(OrchestratorProcessor)
        # Only the chat handle matters here; the rest of the processor is unused.
        processor.__dict__["chat"] = chat
        monkeypatch.setattr("src.l3_llm.gateway.get_ledger", lambda: ledger)

        trace = TurnTrace(turn_id="turn-cost")
        with turn_scope("turn-cost"):
            chat.generate("hello")
        processor._record_cost(trace)

        assert trace.tokens_in == 1000
        assert trace.tokens_out == 1000
        assert trace.cost_usd == pytest.approx(0.003)
        assert trace.model == "groq/openai/gpt-oss-120b"


# --- health ----------------------------------------------------------------


class TestHealthStatus:
    def test_gateway_status_reports_chain_and_spend(self, tmp_path, monkeypatch):
        ledger = CostLedger(tmp_path / "ledger.db")
        ledger.record(
            CallUsage(
                provider="groq",
                model="groq/x",
                tokens_in=10,
                tokens_out=5,
                cost_usd=0.25,
                priced=True,
            )
        )
        monkeypatch.setattr(gw, "get_ledger", lambda: ledger)

        status = gateway_status()

        assert status["mode"] in {"litellm", "legacy"}
        assert next(entry["provider"] for entry in status["chain"]) == "gemini"
        assert status["spend"]["cost_usd"] == pytest.approx(0.25)
        assert status["spend"]["calls"] == 1

    def test_gateway_status_never_raises(self, monkeypatch):
        def explode(*args, **kwargs):
            raise RuntimeError("no config")

        monkeypatch.setattr(gw, "chain_entries", explode)
        monkeypatch.setattr(gw, "get_ledger", explode)

        status = gateway_status()
        assert status["chain"] == []
        assert status["spend"] == {}


def test_a_provider_out_of_requests_is_not_tried_again(tmp_path: Path) -> None:
    limit = ProviderError("limit", status_code=429, retry_after_s=840.0)
    fake = FakeLLM([limit, response("ok"), response("ok")])
    gateway = make_gateway(tmp_path, fake)

    gateway.complete(messages())
    gateway.complete(messages())

    assert [str(call["model"]).split("/")[0] for call in fake.calls] == ["groq", "gemini", "gemini"]


def test_a_provider_can_think_less_for_chat(tmp_path: Path) -> None:
    entries = [ChainEntry("gemini", "gemini/x", api_key="k", chat_effort="minimal")]
    fake = FakeLLM([response("ok"), response("ok")])
    gateway = make_gateway(tmp_path, fake, entries=entries)
    gateway.reasoning_effort = "low"

    gateway.complete(messages())
    gateway.role = "research"
    gateway.complete(messages())

    assert [call["reasoning_effort"] for call in fake.calls] == ["minimal", "low"]
