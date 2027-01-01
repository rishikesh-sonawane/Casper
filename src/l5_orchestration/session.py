"""Per-connection conversation session state.

The models, the vault and the research threads are process-wide; the
*conversation* is not. Each ``/ws`` connection owns one :class:`SessionState`,
made current for the frames it handles, so a second client — or the same client
after a reconnect — starts with an empty conversation instead of inheriting the
tail of someone else's. Code reads the state through :func:`current_session`.
"""

from __future__ import annotations

import contextvars
import itertools
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.l5_orchestration.conversation import ConversationMemory
from src.l5_orchestration.documents import Document
from src.shared.data_structures import CodingArtifact, ResearchSource
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, project_path

logger = get_logger("casper.l5.session")

_ids = itertools.count(1)


def _notes_state_path() -> Path:
    configured = str(get_setting("storage", "notes_state_file", default="data/state/notes.json"))
    path = Path(configured)
    return path if path.is_absolute() else project_path(str(path))


def read_last_note_title() -> str | None:
    """Last note Casper wrote to, persisted so a restart keeps "to it" working."""
    try:
        data = json.loads(_notes_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    title = data.get("last_note_title") if isinstance(data, dict) else None
    return str(title).strip() or None if title else None


def write_last_note_title(title: str | None) -> None:
    path = _notes_state_path()
    payload = {"last_note_title": (title or "").strip() or None}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(payload), encoding="utf-8")
        temp.replace(path)
    except OSError as exc:
        logger.debug("Notes state not saved: %s", exc)


@dataclass
class SessionState:
    """One conversation: recent turns plus per-turn routing state."""

    session_id: int = 0
    conversation: ConversationMemory = field(default_factory=ConversationMemory)
    last_agent: str | None = None
    last_sources: list[ResearchSource] = field(default_factory=list)
    last_artifact: CodingArtifact | None = None
    last_research_failed: bool = False
    # Share of the last research answer's sentences that carried a resolvable
    # citation, measured by the post-check (None when nothing was measured).
    last_citation_support: float | None = None
    # A deep run's report summary: path, words, sections, truncated, unsourced.
    last_research_report: dict[str, Any] | None = None
    last_research_query: str | None = None
    last_research_answer: str | None = None
    notes_last_note: str | None = field(default_factory=read_last_note_title)
    # First half of a question the user paused in; its reply was dropped unheard.
    unfinished_text: str = ""
    unfinished_audio: bytes = b""
    # (kind, label) of a reminder whose time Casper has just asked for.
    reminder_waiting: tuple[str, str] | None = None
    # Tool calls waiting for the user's yes: (name, arguments).
    pending_actions: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    document: Document | None = None
    research_full_answer: str | None = None
    research_spoken_offset: int = 0

    def restart(self, turns: object = None, *, keep_document: bool = False) -> None:
        """Start over, optionally from ``[user, reply]`` pairs the client saved."""
        document = self.document if keep_document else None
        limit = int(get_setting("memory", "conversation", "resume_max_chars", default=4000))
        self.__dict__.update(SessionState(session_id=self.session_id).__dict__)
        self.document = document
        for turn in turns if isinstance(turns, list) else []:
            if isinstance(turn, list) and len(turn) == 2 and all(isinstance(t, str) for t in turn):
                self.conversation.append(turn[0][:limit], turn[1][:limit])

    def clear_research_detail(self) -> None:
        self.research_full_answer = None
        self.research_spoken_offset = 0


_current: contextvars.ContextVar[SessionState | None] = contextvars.ContextVar(
    "casper_session", default=None
)
_default_session = SessionState()
_default_lock = threading.RLock()


def current_session() -> SessionState:
    """The session the calling task belongs to (a default one outside ``/ws``)."""
    return _current.get() or _default_session


def new_session() -> SessionState:
    """Create a session for a fresh connection."""
    return SessionState(session_id=next(_ids))


def reset_default_session() -> None:
    """Drop the fallback session's turns (CLI and test entry points)."""
    global _default_session
    with _default_lock:
        _default_session = SessionState()


@contextmanager
def session_scope(state: SessionState) -> Iterator[SessionState]:
    """Make ``state`` current for the duration of the block."""
    token = _current.set(state)
    try:
        yield state
    finally:
        _current.reset(token)


def set_last_note_title(title: str | None) -> None:
    """Record the last note written to, for this session and across restarts."""
    cleaned = (title or "").strip() or None
    current_session().notes_last_note = cleaned
    write_last_note_title(cleaned)
