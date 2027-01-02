"""Per-route turn deadlines (last-plan.md P1).

A voice assistant that can wait forever is not one: every route gets a deadline
and, when it expires, the turn ends with the configured honest answer instead of
silence. Cancellation is cooperative — a worker thread already running cannot be
killed, so the deadline stops *the turn* and the work is abandoned.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import TypeVar

from src.shared.utils import get_setting

logger = logging.getLogger("casper.shared.budget")

T = TypeVar("T")

DEFAULT_ROUTES: dict[str, float] = {
    "chat": 30.0,
    "direct": 5.0,
    "memory_access": 20.0,
    "notes": 20.0,
    "research": 120.0,
    "deep_research": 240.0,
    "coding": 90.0,
    "browser": 60.0,
}

DEFAULT_DEGRADED_ANSWER = (
    "I couldn't finish that in time, so I'm stopping here rather than leaving you "
    "waiting. Ask again and I'll take another run at it."
)


@dataclass(frozen=True)
class RouteBudgets:
    routes: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_ROUTES))
    default_s: float = 30.0
    degraded_answer: str = DEFAULT_DEGRADED_ANSWER

    @classmethod
    def from_settings(cls) -> RouteBudgets:
        configured = get_setting("turn_budget", "routes", default={}) or {}
        routes = dict(DEFAULT_ROUTES)
        if isinstance(configured, dict):
            for route, seconds in configured.items():
                try:
                    value = float(seconds)
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    routes[str(route)] = value
        try:
            default_s = float(get_setting("turn_budget", "default_s", default=30.0))
        except (TypeError, ValueError):
            default_s = 30.0
        answer = str(
            get_setting("turn_budget", "degraded_answer", default=DEFAULT_DEGRADED_ANSWER)
            or DEFAULT_DEGRADED_ANSWER
        )
        return cls(
            routes=routes, default_s=default_s if default_s > 0 else 30.0, degraded_answer=answer
        )

    def seconds_for(self, route: str | None) -> float:
        if not route:
            return self.default_s
        return self.routes.get(route, self.default_s)


@dataclass
class TurnBudget:
    """Deadline for one turn, plus a flag tasks can check before doing more work."""

    route: str
    seconds: float
    started_at: float = field(default_factory=time.monotonic)
    expired: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event)

    @property
    def remaining_s(self) -> float:
        return max(0.0, self.seconds - (time.monotonic() - self.started_at))

    @property
    def elapsed_s(self) -> float:
        return time.monotonic() - self.started_at

    def expire(self) -> None:
        self.expired = True
        self.cancel_event.set()


def budget_for(route: str | None, budgets: RouteBudgets | None = None) -> TurnBudget:
    table = budgets or RouteBudgets.from_settings()
    resolved = route or ""
    return TurnBudget(route=resolved, seconds=table.seconds_for(resolved))


async def run_with_deadline(
    awaitable: Awaitable[T],
    budget: TurnBudget,
    *,
    fallback: str,
) -> tuple[T | str, bool]:
    """Await ``awaitable`` within the budget.

    Returns ``(result, False)`` on success and ``(fallback, True)`` once the
    deadline passes. A cancelled worker thread is abandoned on purpose: the turn
    must answer, and the thread holds no state the next turn depends on.
    """
    try:
        result = await asyncio.wait_for(awaitable, timeout=budget.remaining_s)
    except TimeoutError:
        budget.expire()
        logger.warning(
            "Turn deadline hit: route=%s after %.1fs (limit %.0fs)",
            budget.route or "unknown",
            budget.elapsed_s,
            budget.seconds,
        )
        return fallback, True
    return result, False
