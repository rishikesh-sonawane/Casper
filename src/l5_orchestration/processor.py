"""Layer 5: Async/streaming adapter between the conductor and the voice loop.

``VoicePipeline.processor`` is async; ``Conductor.run`` is synchronous. This
adapter bridges the two and owns everything that belongs to the *turn* rather
than to routing: the deadline, the trace, the job row, spoken trimming and the
single write path.

Chat replies stream token by token; every other route runs the conductor in a
worker thread under the route's deadline.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import re
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from typing import Any, cast

from src.l3_llm.llm_processor import LLMProcessor, take_complete_sentences
from src.l5_orchestration import intent
from src.l5_orchestration.conductor import Conductor, Decision, ReasonCode
from src.l5_orchestration.jobs import Job, JobStore
from src.l5_orchestration.session import SessionState, current_session
from src.l7_memory.research_threads import ResearchThreadStore
from src.l9_infrastructure.tracing import get_trace_sink, span, start_span
from src.shared.budget import RouteBudgets, TurnBudget, run_with_deadline
from src.shared.data_structures import CodingArtifact, ResearchSource
from src.shared.logging_config import get_logger
from src.shared.turn_trace import TurnTrace, new_turn_id, run_in_turn, turn_scope
from src.shared.utils import get_setting, get_system_prompt

logger: logging.Logger = get_logger("casper.l5.processor")


def _retrieve_context(text: str, *, include_recent: bool = True) -> str:
    """Compose context with an explicit trust boundary and session continuity."""
    return intent._retrieve_context(text, include_recent=include_recent)


_ASKED_TOPIC = re.compile(
    r"^(?:.*[.?!]\s+)?(?:(?:now|so|ok|okay|and|also|casper)[,\s]+)*(?:can|could|would)\s+you\s+(?:please\s+)?"
    r"(?:research|tell\s+me|look\s+up|find\s+out)(?:\s+(?:about|on))?\s+(?P<topic>.+)$",
    re.IGNORECASE | re.DOTALL,
)


def _research_topic(text: str) -> str:
    """The subject of the last thing asked, without what was said on the way to it."""
    match = _ASKED_TOPIC.match(text.strip())
    if not match or match["topic"].split()[0].lower().strip(".?!") in {
        "it",
        "that",
        "this",
        "them",
    }:
        return text
    return match["topic"].strip()


def _store_turn(text: str, reply: str) -> None:
    """Best-effort persistence of one conversational turn."""
    from src.l5_orchestration.conversation import get_conversation_memory

    get_conversation_memory().append(text, reply)
    try:
        from src.l7_memory.chroma_manager import ChromaManager

        ChromaManager().store_chat(text, reply)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Turn storage skipped: %s", exc)
    try:
        from src.l7_memory.sqlite_manager import SQLiteManager

        SQLiteManager().record_task(text, reply)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Task history skipped: %s", exc)
    try:
        from src.l7_memory.memory_service import get_memory_service

        get_memory_service().log_turn(text, reply)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Session log skipped: %s", exc)


def _source_url(source: Any) -> str:
    """Read a source URL from either a dict payload or a typed source object."""
    if isinstance(source, dict):
        return str(source.get("url") or "")
    return str(getattr(source, "url", "") or "")


def _split_spoken(text: str, limit: int) -> tuple[str, int]:
    """Spoken prefix of ``text`` within ``limit`` chars, and where the rest starts.

    Splits on a sentence end within the limit so the reply is not cut
    mid-sentence; falls back to a word boundary, then to the hard limit.
    """
    if limit <= 0 or len(text) <= limit:
        return text.strip(), len(text)
    window = text[:limit]
    cut = -1
    for match in re.finditer(r"[.!?](?=\s|$)", window):
        cut = match.end()
    if cut >= 0:
        return text[:cut].strip(), cut
    space = window.rfind(" ")
    if space > 0:
        return text[:space].strip(), space + 1
    return window.strip(), limit


class OrchestratorProcessor:
    """Async + streaming front-end for the conductor."""

    def __init__(
        self,
        conductor: Conductor | None = None,
        chat: LLMProcessor | None = None,
        research_threads: ResearchThreadStore | None = None,
    ) -> None:
        self.conductor = conductor or Conductor(research_threads=research_threads)
        self.chat = chat or LLMProcessor()
        self.budgets = RouteBudgets.from_settings()
        self.jobs = JobStore()
        self._budget: TurnBudget | None = None
        self._trace: TurnTrace | None = None
        self._turn_started = 0.0
        self._route_reason = ""

    @property
    def research_threads(self) -> ResearchThreadStore:
        return self.conductor.research_threads

    @research_threads.setter
    def research_threads(self, value: ResearchThreadStore) -> None:
        self.conductor.research_threads = value

    # Per-turn routing state belongs to the conversation, not the process: two
    # connections must not see each other's agent, sources or research thread
    # (src/l5_orchestration/session.py).
    @property
    def last_agent(self) -> str | None:
        return current_session().last_agent

    @last_agent.setter
    def last_agent(self, value: str | None) -> None:
        current_session().last_agent = value

    @property
    def last_sources(self) -> list[ResearchSource]:
        return current_session().last_sources

    @last_sources.setter
    def last_sources(self, value: list[ResearchSource]) -> None:
        current_session().last_sources = value

    @property
    def last_artifact(self) -> CodingArtifact | None:
        return current_session().last_artifact

    @last_artifact.setter
    def last_artifact(self, value: CodingArtifact | None) -> None:
        current_session().last_artifact = value

    @property
    def last_research_report(self) -> dict[str, Any] | None:
        return current_session().last_research_report

    @last_research_report.setter
    def last_research_report(self, value: dict[str, Any] | None) -> None:
        current_session().last_research_report = value

    @property
    def last_citation_support(self) -> float | None:
        return current_session().last_citation_support

    @last_citation_support.setter
    def last_citation_support(self, value: float | None) -> None:
        current_session().last_citation_support = value

    @property
    def last_research_failed(self) -> bool:
        return current_session().last_research_failed

    @last_research_failed.setter
    def last_research_failed(self, value: bool) -> None:
        current_session().last_research_failed = value

    @property
    def last_research_query(self) -> str | None:
        return current_session().last_research_query

    @last_research_query.setter
    def last_research_query(self, value: str | None) -> None:
        current_session().last_research_query = value

    @property
    def last_research_answer(self) -> str | None:
        return current_session().last_research_answer

    @last_research_answer.setter
    def last_research_answer(self, value: str | None) -> None:
        current_session().last_research_answer = value

    def _turn_budget(self, route: str) -> TurnBudget:
        """One deadline per turn, started when the turn arrived, not per node."""
        if self._budget is None:
            self._budget = TurnBudget(
                route=route,
                seconds=self.budgets.seconds_for(route),
                started_at=self._turn_started or time.monotonic(),
            )
        return self._budget

    async def _run_route(
        self,
        decision: Decision,
        text: str,
        *,
        research_alternate: bool = False,
        research_refinement: str | None = None,
        context: str | None = None,
        budget_route: str | None = None,
    ) -> str:
        """Run one route in a worker thread under the turn's deadline."""
        loop = asyncio.get_running_loop()
        budget = self._turn_budget(budget_route or decision.route)
        # The worker thread needs this connection's session, or it would read
        # another connection's turns from the default one.
        extra: dict[str, Any] = {}
        if research_alternate:
            extra["research_alternate"] = True
        if research_refinement:
            extra["research_refinement"] = research_refinement
        if context:
            extra["context"] = context
        # The worker's model calls must carry this turn's id, whether or not a
        # turn_scope is open: a streamed turn has none, and its research and
        # coding calls would otherwise be billed to no turn at all.
        worker = contextvars.copy_context()
        turn_id = self._trace.turn_id if self._trace else ""
        pending = loop.run_in_executor(
            None,
            lambda: worker.run(
                run_in_turn, turn_id, self.conductor.run, text, decision.route, **extra
            ),
        )
        if self._trace is not None:
            with self._trace.timer(f"route.{decision.route}"):
                result, timed_out = await run_with_deadline(
                    pending, budget, fallback=self.budgets.degraded_answer
                )
        else:
            result, timed_out = await run_with_deadline(
                pending, budget, fallback=self.budgets.degraded_answer
            )
        if timed_out:
            self.last_sources = []
            if decision.route == "research":
                # A deadline is not evidence about the topic, so the thread keeps
                # its previous answer instead of storing an apology.
                self.last_research_failed = True
            return str(self.budgets.degraded_answer)
        payload = cast(dict[str, Any], result)
        self.last_sources = list(payload.get("sources") or [])
        self.last_research_failed = bool(payload.get("research_failed"))
        support = payload.get("citation_support")
        self.last_citation_support = float(support) if support is not None else None
        self.last_research_report = payload.get("research_report") or None
        if self._trace is not None:
            # A deep run's steps are the record of how the report was built; the
            # UI's live view of them is P10's job.
            for step in payload.get("research_steps") or []:
                self._trace.add_step(
                    str(step.get("name", "research")),
                    float(step.get("duration_ms", 0.0)),
                    status=str(step.get("status", "ok")),
                    detail=str(step.get("detail", ""))[:120],
                )
        self.last_artifact = payload.get("artifact")
        return str(
            payload.get("final_output")
            or get_system_prompt("system_messages", "no_output_produced")
        )

    # A research pass is a long task, so it gets a durable job row that a restart
    # can find (last-plan.md P1). Bookkeeping failures never block the answer.
    def _open_job(self, kind: str, payload: dict[str, object]) -> Job | None:
        try:
            job = self.jobs.create(kind, payload)
            self.jobs.start(job.id)
            return job
        except Exception as exc:  # noqa: BLE001
            logger.debug("Job row not created: %s", exc)
            return None

    def _close_job(self, job: Job | None, result: str, error: str | None = None) -> None:
        if job is None:
            return
        try:
            if error is None:
                self.jobs.finish(job.id, result[:2000])
            else:
                self.jobs.fail(job.id, error)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Job row not updated: %s", exc)

    async def _run_research(
        self,
        text: str,
        *,
        focus: str | None = None,
        alternate: bool = False,
        reason: ReasonCode = ReasonCode.KEYWORD_FALLBACK,
    ) -> str:
        from src.l5_orchestration.conductor import research_depth

        # A planned report takes minutes, not seconds, so it gets the deep
        # route's own deadline and job kind (last-plan.md P5).
        deep = research_depth() == "deep" and not alternate and not focus
        job = self._open_job(
            "deep_research" if deep else "research",
            {"query": text, "focus": focus or "", "alternate": alternate, "deep": deep},
        )
        try:
            output = await self._run_route(
                Decision("research", reason),
                text,
                research_alternate=alternate,
                research_refinement=focus,
                budget_route="deep_research" if deep else None,
            )
        except (Exception, asyncio.CancelledError) as exc:
            # A job left "running" is picked up again after a restart.
            self._close_job(job, "", f"{type(exc).__name__}: {exc}")
            raise
        self._close_job(job, output)
        return output

    def _remember_research(
        self,
        query: str,
        answer: str,
        *,
        topic: str | None = None,
    ) -> None:
        from src.l6_agents.research_agent import ResearchAgent

        if self.last_research_failed:
            # A provider failure says nothing about the topic; storing it would
            # replace a real thread answer with an apology.
            logger.info("Research thread not saved: the answer was unavailable")
            return
        key = ResearchAgent.topic_key(query)
        label = topic or ResearchAgent._subject_query(ResearchAgent._normalize_query(query))
        self.research_threads.upsert(
            key=key,
            topic=label,
            query=query,
            answer=answer,
            sources=list(self.last_sources),
        )
        self.last_research_query = query
        self.last_research_answer = answer

    @staticmethod
    def _spoken_limit() -> int:
        try:
            return int(get_setting("research", "max_spoken_chars", default=0) or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _detail_chunk(session: SessionState, limit: int) -> str:
        """Speak the next slice of the kept answer, with the "more" cue if any is left."""
        full = session.research_full_answer or ""
        start = session.research_spoken_offset
        spoken, consumed = _split_spoken(full[start:], limit)
        session.research_spoken_offset = start + consumed
        remaining = full[session.research_spoken_offset :].strip()
        cue = str(get_system_prompt("agents", "research", "more_detail_cue", default="")).strip()
        if remaining and cue:
            return f"{spoken} {cue}".strip()
        if not remaining:
            session.clear_research_detail()
        return spoken

    def _spoken_research(self, output: str) -> str:
        """Trim a research answer to voice length; keep the rest for "tell me more".

        A full answer runs 700-950 chars, about 50 s of speech, which is long
        for voice. The stored thread answer stays complete, so asking for more
        speaks the remainder instead of researching again.
        """
        # Headings and source numbers belong on the screen, not in speech.
        output = re.sub(r"^#{1,6} .*$\n*|[ \t]*\[\d+\]", "", output, flags=re.MULTILINE).strip()
        session = current_session()
        limit = self._spoken_limit()
        if limit <= 0 or len(output.strip()) <= limit:
            session.clear_research_detail()
            return output
        session.research_full_answer = output.strip()
        session.research_spoken_offset = 0
        return self._detail_chunk(session, limit)

    @staticmethod
    def _research_display(output: str) -> str:
        """The whole answer for a typed turn; there is no listening budget to trim to."""
        current_session().clear_research_detail()
        return output

    @staticmethod
    def _remaining_research() -> str | None:
        """The whole unspoken remainder, for a typed "tell me more"."""
        session = current_session()
        rest = (session.research_full_answer or "")[session.research_spoken_offset :].strip()
        session.clear_research_detail()
        return rest or None

    def _detail_continuation(self) -> str | None:
        session = current_session()
        if not session.research_full_answer:
            return None
        rest = session.research_full_answer[session.research_spoken_offset :].strip()
        if not rest:
            session.clear_research_detail()
            return None
        return self._detail_chunk(session, self._spoken_limit())

    async def __call__(self, text: str) -> str:
        """Run one turn under its deadline and write a trace for it."""
        return await self._traced(text, self._answer_turn)

    def _route(self, agent: str, reason: ReasonCode | str) -> None:
        self.last_agent = agent
        self._route_reason = reason.value if isinstance(reason, ReasonCode) else str(reason)

    async def _traced(self, text: str, run: Callable[[str], Awaitable[str]]) -> str:
        self._trace = TurnTrace(turn_id=new_turn_id())
        self._turn_started = time.monotonic()
        self._budget = None
        self._route_reason = ""
        try:
            # The turn id is what attributes worker-thread model calls to the
            # trace they belong to (cost ledger -> turn cost).
            with turn_scope(self._trace.turn_id), span("turn", text=text[:120]):
                return await run(text)
        finally:
            self._finish_trace()

    def _finish_trace(self) -> None:
        trace = self._trace
        if trace is None:
            return
        trace.agent = self.last_agent or ""
        trace.route = trace.agent or "chat"
        trace.route_reason = self._route_reason
        trace.sources = [_source_url(source) for source in self.last_sources]
        trace.citation_support = self.last_citation_support
        self._record_cost(trace)
        if self._budget is not None:
            trace.deadline_hit = trace.deadline_hit or self._budget.expired
        get_trace_sink().write(trace)
        self._trace = None
        self._budget = None

    def _record_cost(self, trace: TurnTrace) -> None:
        """Copy this turn's model spend into its trace.

        The ledger is the source: it also catches the research and coding
        agents, which do not pass through the chat processor.
        """
        usage = getattr(self.chat, "last_usage", None)
        if usage is not None:
            trace.model = str(getattr(usage, "model", "") or trace.model)
        try:
            from src.l3_llm.gateway import get_ledger

            totals = get_ledger().turn_total(trace.turn_id)
        except Exception as exc:  # noqa: BLE001 - a trace is not worth failing a turn
            logger.debug("Turn cost unavailable: %s", exc)
            return
        trace.tokens_in = int(totals.get("tokens_in") or 0)
        trace.tokens_out = int(totals.get("tokens_out") or 0)
        trace.cost_usd = float(totals.get("cost_usd") or 0.0)

    async def _answer_turn(self, text: str) -> str:
        """Decide the route, run it, and store the turn once."""
        self.last_agent = None
        self.last_sources = []
        decision = self.conductor.decide(text, previous_agent=self.last_agent)
        if decision.reason is ReasonCode.TOPICLESS_RESEARCH:
            # "Can you do some research for me?" names no subject; searching its
            # own filler once answered about an album called "Just Testing".
            self._route_reason = decision.reason.value
            return await self._answer_and_store(
                text, get_system_prompt("agents", "research", "missing_topic")
            )
        self._route(decision.route, decision.reason)
        context = await asyncio.to_thread(_retrieve_context, text)
        output = await self._run_route(decision, text, context=context)
        return await self._answer_and_store(text, output)

    @staticmethod
    async def _answer_and_store(text: str, output: str) -> str:
        """Persist the turn so later turns can see it (every route, not just chat)."""
        await asyncio.to_thread(_store_turn, text, output)
        return output

    async def stream(self, text: str, *, speak: bool = True) -> AsyncIterator[str]:
        """Yield the reply as tokens; every other route yields one answer.

        ``speak=False`` marks a typed turn: nothing is synthesized, so a
        research answer is yielded whole instead of trimmed to speech length.
        """
        self._trace = TurnTrace(turn_id=new_turn_id())
        self._turn_started = time.monotonic()
        self._budget = None
        self._route_reason = ""
        # No turn_scope and no context-attached span here: an async generator can
        # be resumed by a different task, so the turn id travels as an argument
        # and the span is ended explicitly instead of being detached.
        turn_span = start_span("turn.stream", text=text[:120])
        try:
            async with aclosing(self._stream_turn(text, speak=speak)) as chunks:
                async for chunk in chunks:
                    yield chunk
        finally:
            turn_span.end()
            self._finish_trace()

    async def _stream_turn(self, text: str, *, speak: bool = True) -> AsyncGenerator[str, None]:
        """The streaming turn body."""
        previous_agent = self.last_agent
        decision = self.conductor.decide(text, previous_agent=previous_agent)

        if decision.reason is ReasonCode.MORE_DETAIL:
            # The previous answer was trimmed to voice length; the remainder is
            # already in hand, so this needs no research pass. A typed turn
            # reads the whole remainder at once instead of another slice.
            more = self._detail_continuation() if speak else self._remaining_research()
            if more:
                logger.info("Speaking the next part of the trimmed research answer")
                self._route("research", decision.reason)
                await self._answer_and_store(text, more)
                yield more
                return
            if previous_agent == "research":
                # Nothing is left. Saying so beats letting chat improvise more
                # claims on the topic from context alone.
                logger.info("Detail request after the whole answer was spoken")
                self._route("research", decision.reason)
                reply = get_system_prompt("agents", "research", "no_more_detail")
                await self._answer_and_store(text, reply)
                yield reply
                return

        if decision.reason is ReasonCode.TOPICLESS_RESEARCH:
            logger.info("Research request without a topic -> asking for one")
            self._route_reason = decision.reason.value
            output = get_system_prompt("agents", "research", "missing_topic")
            await self._answer_and_store(text, output)
            yield output
            return

        self.last_agent = None
        self.last_sources = []
        self.last_artifact = None

        if decision.route == "chat":
            context = await asyncio.to_thread(_retrieve_context, text, include_recent=False)
            self._route("chat", decision.reason)
            streamed: list[str] = []
            buffer = ""
            tokens = self.chat.stream(
                text,
                context=context or None,
                turn_id=self._trace.turn_id if self._trace else "",
                history=intent.chat_history(text),
            )
            try:
                async with aclosing(cast(AsyncGenerator[str, None], tokens)) as stream:
                    async for token in stream:
                        buffer += token
                        sentences, buffer = take_complete_sentences(buffer)
                        for sentence in sentences:
                            segment = intent._guard_save_claim(sentence.rstrip(" \t"))
                            if segment:
                                streamed.append(segment)
                                # The splitter ate the space; "sir.Your" would read as one word.
                                yield segment if segment.endswith("\n") else f"{segment} "
                if buffer.strip():
                    segment = intent._guard_save_claim(buffer.strip())
                    if segment:
                        streamed.append(segment)
                        yield segment
            except (GeneratorExit, asyncio.CancelledError):
                # Interrupted: keep what was said, so "go on" still has a referent.
                # A reply dropped because the user was still asking was not heard.
                if streamed and not current_session().unfinished_text:
                    await asyncio.to_thread(_store_turn, text, " ".join(streamed).strip())
                raise
            await asyncio.to_thread(_store_turn, text, " ".join(streamed).strip())
            await asyncio.to_thread(intent.save_quiet_fact, text)
            return

        self._route(decision.route, decision.reason)
        if decision.route == "research":
            query = decision.query or text
            if decision.reason is ReasonCode.RESEARCH_FOLLOWUP:
                logger.info("Continuing research thread with alternate sources: %s", query)
                output = await self._run_research(query, alternate=True, reason=decision.reason)
            elif decision.reason is ReasonCode.RESEARCH_REFINEMENT:
                logger.info("Refining research thread %s with: %s", query, decision.focus)
                output = await self._run_research(
                    query, focus=decision.focus, reason=decision.reason
                )
            else:
                query = _research_topic(text)
                self.last_research_query = query
                self.last_research_answer = None
                output = await self._run_research(query, reason=decision.reason)
            self._remember_research(query, output, topic=decision.topic)
            # Only speech has a listening budget: a typed turn shows and stores
            # the whole report, so a deep report is not seen as its first slice.
            reply = self._spoken_research(output) if speak else self._research_display(output)
            await self._answer_and_store(text, reply)
            yield reply
            return

        logger.info("Dispatching %r -> %s", text[:60], decision.route)
        output = await self._run_route(decision, text)
        await self._answer_and_store(text, output)
        yield output


def make_orchestrator_processor() -> OrchestratorProcessor:
    """Build the processor the voice pipeline expects (Phase 3 entry point)."""
    return OrchestratorProcessor()
