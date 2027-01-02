"""P1: turn trace, per-route deadlines, JSONL tracing and durable job rows."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from src.l5_orchestration.jobs import DONE, FAILED, PENDING, RUNNING, JobRunner, JobStore
from src.l5_orchestration.processor import OrchestratorProcessor
from src.l9_infrastructure import tracing
from src.shared.budget import RouteBudgets, TurnBudget, budget_for, run_with_deadline
from src.shared.turn_trace import TurnTrace


def _research_job_kind() -> str:
    from src.l5_orchestration.conductor import research_depth

    return "deep_research" if research_depth() == "deep" else "research"


class TestTurnTrace:
    def test_timer_records_stage_and_duration(self):
        trace = TurnTrace(turn_id="abc")
        with trace.timer("retrieve"):
            pass
        assert trace.stage_ms["retrieve"] >= 0
        assert trace.steps[0].name == "retrieve"
        assert trace.steps[0].status == "ok"

    def test_timer_records_a_failed_stage_and_reraises(self):
        trace = TurnTrace()
        with pytest.raises(RuntimeError), trace.timer("graph.research"):
            raise RuntimeError("boom")
        assert trace.steps[0].status == "error"
        assert trace.errors == ["graph.research: RuntimeError"]

    def test_to_dict_is_serialisable(self):
        trace = TurnTrace(turn_id="t1", route="research", route_reason="supervisor")
        trace.add_step("graph.research", 12.34)
        trace.sources = ["https://example.com"]
        payload = trace.to_dict()
        assert json.loads(json.dumps(payload))["turn_id"] == "t1"
        assert payload["route_reason"] == "supervisor"
        assert payload["steps"][0]["duration_ms"] == pytest.approx(12.3, abs=0.1)


class TestBudgets:
    def test_route_defaults_and_overrides(self):
        budgets = RouteBudgets(routes={"research": 60.0, "chat": 10.0}, default_s=5.0)
        assert budgets.seconds_for("research") == 60.0
        assert budgets.seconds_for("coding") == 5.0
        assert budgets.seconds_for(None) == 5.0

    def test_settings_carry_a_deadline_per_route(self):
        budgets = RouteBudgets.from_settings()
        assert budgets.seconds_for("research") >= budgets.seconds_for("direct")
        assert budgets.degraded_answer

    def test_remaining_shrinks_and_expiry_sets_the_flag(self):
        budget = TurnBudget(route="research", seconds=5.0)
        assert 4.0 < budget.remaining_s <= 5.0
        budget.expire()
        assert budget.expired is True
        assert budget.cancel_event.is_set() is True

    def test_budget_for_uses_the_configured_route(self):
        budgets = RouteBudgets(routes={"notes": 7.0}, default_s=1.0)
        assert budget_for("notes", budgets).seconds == 7.0
        assert budget_for("unknown", budgets).seconds == 1.0

    @pytest.mark.asyncio
    async def test_deadline_returns_the_fallback_and_marks_the_budget(self):
        async def slow() -> str:
            await asyncio.sleep(0.2)
            return "late"

        budget = TurnBudget(route="research", seconds=0.05)
        result, timed_out = await run_with_deadline(slow(), budget, fallback="degraded")
        assert (result, timed_out) == ("degraded", True)
        assert budget.expired is True

    @pytest.mark.asyncio
    async def test_within_deadline_returns_the_result(self):
        async def quick() -> str:
            return "on time"

        budget = TurnBudget(route="chat", seconds=5)
        result, timed_out = await run_with_deadline(quick(), budget, fallback="degraded")
        assert (result, timed_out) == ("on time", False)


class TestTraceSink:
    def test_one_jsonl_line_per_turn(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(tracing, "tracing_enabled", lambda: True)
        sink = tracing.TraceSink(tmp_path)
        sink.write(TurnTrace(turn_id="a", route="chat"))
        sink.write(TurnTrace(turn_id="b", route="research"))
        lines = sink.path_for().read_text().strip().splitlines()
        assert [json.loads(line)["turn_id"] for line in lines] == ["a", "b"]
        assert sink.path_for() == tmp_path / f"{datetime.now(UTC):%Y-%m-%d}.jsonl"

    def test_disabled_tracing_writes_nothing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(tracing, "tracing_enabled", lambda: False)
        sink = tracing.TraceSink(tmp_path)
        assert sink.write(TurnTrace(turn_id="a")) is None
        assert list(tmp_path.iterdir()) == []

    def test_a_write_failure_never_raises(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(tracing, "tracing_enabled", lambda: True)
        blocker = tmp_path / "file"
        blocker.write_text("not a directory")
        sink = tracing.TraceSink(blocker)
        assert sink.write(TurnTrace(turn_id="a")) is None

    def test_span_is_a_noop_when_tracing_is_off(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(tracing, "tracing_enabled", lambda: False)
        with tracing.span("turn", text="hi") as current:
            assert current is None


class TestJobStore:
    def test_lifecycle(self, tmp_path: Path):
        store = JobStore(tmp_path / "jobs.db")
        job = store.create("research", {"query": "fusion"})
        assert job.state == PENDING and job.payload["query"] == "fusion"
        store.start(job.id)
        assert store.get(job.id).state == RUNNING  # type: ignore[union-attr]
        store.finish(job.id, "done")
        finished = store.get(job.id)
        assert finished is not None
        assert (finished.state, finished.result, finished.attempts) == (DONE, "done", 1)

    def test_failure_is_recorded_with_its_error(self, tmp_path: Path):
        store = JobStore(tmp_path / "jobs.db")
        job = store.create("coding")
        store.fail(job.id, "TimeoutError: slow")
        failed = store.get(job.id)
        assert failed is not None
        assert failed.state == FAILED and failed.error == "TimeoutError: slow"

    def test_a_crash_leaves_the_job_resumable(self, tmp_path: Path):
        path = tmp_path / "jobs.db"
        first = JobStore(path)
        job = first.create("research", {"query": "x"})
        first.start(job.id)
        del first
        # Reopening is the restart: the running row is still claimable.
        second = JobStore(path)
        resume = second.resumable("research")
        assert [row.id for row in resume] == [job.id]
        second.finish(job.id, "ok")
        assert second.resumable() == []
        assert second.get("missing") is None

    def test_runner_records_success_and_failure(self, tmp_path: Path):
        store = JobStore(tmp_path / "jobs.db")

        def ok(job: object) -> str:
            return "result"

        def boom(job: object) -> str:
            raise ValueError("nope")

        runner = JobRunner(store, {"research": ok, "coding": boom})
        good = store.create("research")
        runner.submit(good)
        bad = store.create("coding")
        runner.submit(bad)
        unknown = store.create("browser")
        runner.submit(unknown)

        def state_of(job_id: str) -> str:
            row = store.get(job_id)
            assert row is not None
            return row.state

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if {state_of(good.id), state_of(bad.id), state_of(unknown.id)} == {DONE, FAILED}:
                break
            time.sleep(0.02)
        runner.stop()
        assert store.get(good.id).result == "result"  # type: ignore[union-attr]
        assert store.get(bad.id).error == "ValueError: nope"  # type: ignore[union-attr]
        assert store.get(unknown.id).error.startswith("no handler")  # type: ignore[union-attr]


class SlowOrchestrator:
    def __init__(self, delay: float, output: str = "ran") -> None:
        self.delay = delay
        self.output = output

    def run(
        self, text: str, selected_agent: str | None = None, **_kwargs: object
    ) -> dict[str, object]:
        time.sleep(self.delay)
        return {"final_output": self.output}


class RecordingSink:
    def __init__(self) -> None:
        self.traces: list[TurnTrace] = []

    def write(self, trace: TurnTrace) -> None:
        self.traces.append(trace)


class FakeChat:
    def __init__(self, answer: str = "streamed") -> None:
        self.answer = answer

    async def stream(self, text, context=None, turn_id=None, history=None):
        yield self.answer


def _fake_conductor(processor: OrchestratorProcessor, executor: Any) -> None:
    """Keep the real routing table; only execution is faked."""
    from src.l5_orchestration.conductor import Conductor

    base = processor.conductor

    class FakeConductor(Conductor):
        def run(self, text: str, selected_agent: str | None = None, **kwargs: object):
            return executor.run(text, selected_agent, **kwargs)

    fake = FakeConductor()
    fake.research_threads = base.research_threads
    processor.conductor = fake


def make_processor(
    monkeypatch: pytest.MonkeyPatch, orchestrator: object, sink: RecordingSink
) -> OrchestratorProcessor:
    monkeypatch.setattr("src.l5_orchestration.processor._store_turn", lambda text, reply: None)
    monkeypatch.setattr("src.l5_orchestration.processor.get_trace_sink", lambda: sink)
    monkeypatch.setattr("src.l5_orchestration.processor._retrieve_context", lambda text, **_: "")
    processor = OrchestratorProcessor(chat=FakeChat())  # type: ignore[arg-type]
    _fake_conductor(processor, orchestrator)
    processor.budgets = RouteBudgets(
        routes={"chat": 0.05, "direct": 0.05, "research": 0.05}, default_s=0.05
    )
    return processor


class TestProcessorDeadline:
    @pytest.mark.asyncio
    async def test_a_slow_turn_answers_with_the_degraded_reply(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        sink = RecordingSink()
        processor = make_processor(monkeypatch, SlowOrchestrator(delay=0.5), sink)
        reply = await processor("what is the weather")
        assert reply == RouteBudgets.from_settings().degraded_answer
        assert len(sink.traces) == 1
        assert sink.traces[0].deadline_hit is True
        assert sink.traces[0].route == "chat"

    @pytest.mark.asyncio
    async def test_a_fast_turn_writes_one_trace_with_its_route(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        sink = RecordingSink()
        processor = make_processor(monkeypatch, SlowOrchestrator(delay=0.0, output="hello"), sink)
        processor.budgets = RouteBudgets(routes={"chat": 30.0}, default_s=30.0)
        reply = await processor("hello there")
        assert reply == "hello"
        assert len(sink.traces) == 1
        assert sink.traces[0].deadline_hit is False
        assert sink.traces[0].turn_id

    @pytest.mark.asyncio
    async def test_trace_sources_are_urls_from_dict_payloads(self, monkeypatch: pytest.MonkeyPatch):
        class WithSources:
            def run(
                self, text: str, selected_agent: str | None = None, **_kwargs: object
            ) -> dict[str, object]:
                return {
                    "final_output": "answer",
                    "sources": [
                        {
                            "title": "Clove",
                            "url": "https://en.wikipedia.org/wiki/Clove",
                            "confidence": 0.9,
                        }
                    ],
                }

        sink = RecordingSink()
        processor = make_processor(monkeypatch, WithSources(), sink)
        await processor("research the health benefits of clove")
        assert len(sink.traces) == 1
        assert sink.traces[0].route == "research"
        assert sink.traces[0].sources == ["https://en.wikipedia.org/wiki/Clove"]

    @pytest.mark.asyncio
    async def test_one_trace_per_streamed_turn(self, monkeypatch: pytest.MonkeyPatch):
        sink = RecordingSink()
        processor = make_processor(
            monkeypatch, SlowOrchestrator(delay=0.0, output="streamed"), sink
        )
        chunks = [chunk async for chunk in processor.stream("hello")]
        assert "".join(chunks) == "streamed"
        assert len(sink.traces) == 1

    @pytest.mark.asyncio
    async def test_a_research_pass_leaves_one_finished_job_row(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        sink = RecordingSink()
        processor = make_processor(monkeypatch, SlowOrchestrator(delay=0.0, output="answer"), sink)
        processor.jobs = JobStore(tmp_path / "jobs.db")
        await processor._run_research("quantum computing")
        rows = processor.jobs.all(_research_job_kind())
        assert len(rows) == 1
        assert rows[0].state == DONE
        assert rows[0].result == "answer"
        assert rows[0].payload["query"] == "quantum computing"
        assert processor.jobs.resumable() == []

    @pytest.mark.asyncio
    async def test_a_failed_research_pass_records_the_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        class Broken:
            def run(self, *args: object, **kwargs: object) -> dict[str, object]:
                raise RuntimeError("provider down")

        sink = RecordingSink()
        processor = make_processor(monkeypatch, Broken(), sink)
        processor.jobs = JobStore(tmp_path / "jobs.db")
        with pytest.raises(RuntimeError):
            await processor._run_research("quantum computing")
        rows = processor.jobs.all(_research_job_kind())
        assert rows[0].state == FAILED
        assert rows[0].error == "RuntimeError: provider down"
