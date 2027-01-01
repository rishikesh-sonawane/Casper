"""Per-session recent turns (production fix for fast context loss).

The LangGraph state is rebuilt each turn; this bounded, thread-safe buffer
keeps the last few turns verbatim so replies stay coherent without relying
on similarity search over stored history.
"""

from __future__ import annotations

import threading
from collections import deque

from src.shared.utils import get_setting

MAX_TURNS = 24


def _configured_max_turns() -> int:
    """Verb turns to keep verbatim, from ``memory.conversation.max_turns``."""
    try:
        value = int(get_setting("memory", "conversation", "max_turns", default=MAX_TURNS))
    except (TypeError, ValueError):
        return MAX_TURNS
    return value if value > 0 else MAX_TURNS


class ConversationMemory:
    """Bounded FIFO of recent (user, assistant) turns."""

    def __init__(self, max_turns: int | None = None) -> None:
        max_turns = _configured_max_turns() if max_turns is None else max_turns
        self._turns: deque[tuple[str, str]] = deque(maxlen=max_turns or MAX_TURNS)
        self._lock = threading.RLock()

    def append(self, user_text: str, reply: str) -> None:
        with self._lock:
            self._turns.append((user_text.strip(), reply.strip()))

    def recent(self) -> list[str]:
        with self._lock:
            return [f"User: {user}\nCasper: {reply}" for user, reply in self._turns]

    def messages(self) -> list[dict[str, str]]:
        """The same turns as chat messages, oldest first."""
        with self._lock:
            return [
                {"role": role, "content": content}
                for turn in self._turns
                for role, content in zip(("user", "assistant"), turn, strict=True)
                if content
            ]

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()


def get_conversation_memory() -> ConversationMemory:
    """Turns of the calling connection (see ``src.l5_orchestration.session``)."""
    from src.l5_orchestration.session import current_session

    return current_session().conversation
