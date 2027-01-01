"""What a long turn is doing right now, and whether anyone still wants it.

A cancelled turn's worker thread cannot be stopped from outside, so it stops
itself at its next progress report, before spending more of the model budget.
"""

from __future__ import annotations

import contextvars
import threading

from src.shared.utils import get_system_prompt


class TurnCancelled(BaseException):
    """Not an ``Exception``: the agents' fallbacks must not swallow it."""


class TurnProgress:
    def __init__(self) -> None:
        self.text = ""
        self.cancelled = threading.Event()


_current: contextvars.ContextVar[TurnProgress | None] = contextvars.ContextVar(
    "casper_progress", default=None
)


def track() -> TurnProgress:
    """Follow the turn running in this context (and the threads it starts)."""
    progress = TurnProgress()
    _current.set(progress)
    return progress


def report(step: str, **values: object) -> None:
    """Say what is happening; ``step`` names a ``system_messages.progress_*`` line."""
    progress = _current.get()
    if progress is None:
        return
    if progress.cancelled.is_set():
        raise TurnCancelled
    progress.text = get_system_prompt("system_messages", f"progress_{step}").format(**values)
