"""One structured record per conversational turn (last-plan.md P1).

The trace is the only place a turn's route, cost and stage timings meet, so a
slow or wrong answer can be explained after the fact instead of guessed at.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

_ACTIVE_TURN: ContextVar[str] = ContextVar("casper_turn_id", default="")


def new_turn_id() -> str:
    return uuid.uuid4().hex[:12]


def run_in_turn(turn_id: str, fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Run ``fn`` with ``turn_id`` visible, in the context that calls this.

    A worker thread inherits a copy of the submitting context, so setting the
    turn id inside it is safe to undo there. This is what attributes a research
    or coding agent's model calls to the turn that caused them, including in a
    streamed turn, where no :func:`turn_scope` is open.
    """
    token = _ACTIVE_TURN.set(turn_id or "")
    try:
        return fn(*args, **kwargs)
    finally:
        try:
            _ACTIVE_TURN.reset(token)
        except ValueError:  # pragma: no cover — context left in another task
            _ACTIVE_TURN.set("")


def current_turn_id() -> str:
    """The turn being served in this context, or "" outside a turn."""
    return _ACTIVE_TURN.get()


@contextmanager
def turn_scope(turn_id: str) -> Iterator[None]:
    """Make ``turn_id`` visible to anything that records usage during the turn.

    Only for scopes that open and close in the same context. An async
    generator can be resumed by a different task than the one that started it,
    and a token created there cannot be reset here; streaming code passes the
    turn id explicitly for that reason.
    """
    token = _ACTIVE_TURN.set(turn_id)
    try:
        yield
    finally:
        try:
            _ACTIVE_TURN.reset(token)
        except ValueError:  # exited in another context; nothing to restore here
            _ACTIVE_TURN.set("")


@dataclass
class TraceStep:
    name: str
    duration_ms: float
    status: str = "ok"
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "duration_ms": round(self.duration_ms, 1),
            "status": self.status,
            "detail": self.detail,
        }


@dataclass
class TurnTrace:
    """What happened during one turn. Cheap to build: no I/O until write()."""

    turn_id: str = field(default_factory=new_turn_id)
    route: str = ""
    route_reason: str = ""
    agent: str = ""
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    sources: list[str] = field(default_factory=list)
    # Share of a research answer's sentences whose [n] markers resolved to a
    # passage; None when the turn produced no citable answer.
    citation_support: float | None = None
    errors: list[str] = field(default_factory=list)
    steps: list[TraceStep] = field(default_factory=list)
    stage_ms: dict[str, float] = field(default_factory=dict)
    deadline_hit: bool = False
    started_at: float = field(default_factory=time.monotonic)

    def add_step(
        self, name: str, duration_ms: float, *, status: str = "ok", detail: str = ""
    ) -> None:
        self.steps.append(TraceStep(name, duration_ms, status, detail))

    @contextmanager
    def timer(self, name: str) -> Iterator[None]:
        """Time a stage and record it even when the stage raises."""
        started = time.monotonic()
        status = "ok"
        try:
            yield
        except BaseException as exc:
            status = "error"
            self.errors.append(f"{name}: {type(exc).__name__}")
            raise
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
            self.add_step(name, elapsed_ms, status=status)
            self.stage_ms[name] = round(elapsed_ms, 1)

    @property
    def elapsed_ms(self) -> float:
        return (time.monotonic() - self.started_at) * 1000

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn_id,
            "route": self.route,
            "route_reason": self.route_reason,
            "agent": self.agent,
            "model": self.model,
            "elapsed_ms": round(self.elapsed_ms, 1),
            "stage_ms": dict(self.stage_ms),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": round(self.cost_usd, 6),
            "sources": list(self.sources),
            "citation_support": (
                None if self.citation_support is None else round(self.citation_support, 3)
            ),
            "errors": list(self.errors),
            "deadline_hit": self.deadline_hit,
            "steps": [step.to_dict() for step in self.steps],
        }
