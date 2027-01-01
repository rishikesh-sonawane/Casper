"""Layer 7: per-session daily log summaries.

Buffers the turns of a conversation "session" (bounded by idle time, a turn
count cap, or a new day), then flushes ONE concise summary into today's
daily log note (``<vault>/YYYY-MM-DD.md``) and refreshes the Timeline canvas.

Only summaries are written — individual turns still go to SQLite/Chroma as
before; the daily log is a lightweight human-readable overview per session.
"""

from __future__ import annotations

import logging
import threading

from src.l7_memory.canvas_manager import CanvasManager, daily_note_stem
from src.l7_memory.rolling_memory import RollingMemory
from src.l7_memory.vault_memory import VaultMemory
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l7.session")


class SessionLogger:
    """Accumulate turns and flush a single summary when the session ends."""

    def __init__(
        self,
        vault: VaultMemory,
        idle_seconds: int = 300,
        max_turns: int = 50,
    ) -> None:
        self.vault = vault
        self.idle_seconds = idle_seconds
        self.max_turns = max_turns
        self._turns: list[tuple[str, str]] = []
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._started = False

    def start(self) -> None:
        self._started = True

    def log_turn(self, text: str, reply: str) -> None:
        if not self._started:
            return
        with self._lock:
            self._turns.append((text, reply))
            self._reset_timer_locked()
            if len(self._turns) >= self.max_turns:
                self._flush_locked()

    def flush(self, *, rollup: bool = True) -> None:
        """Synchronously flush the current session summary.

        ``rollup=False`` skips cloud-backed long-term rollups so shutdown stays
        fast; ``MemoryService.start()`` catches them up on the next launch.
        """
        with self._lock:
            self._flush_locked(rollup=rollup)

    def stop(self) -> None:
        self._started = False
        self.flush(rollup=False)

    def _reset_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(self.idle_seconds, self.flush)
        self._timer.daemon = True
        self._timer.start()

    def _flush_locked(self, *, rollup: bool = True) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if not self._turns:
            return
        turns, self._turns = self._turns, []
        try:
            summary = self._summarize(turns)
        except BaseException as exc:  # noqa: BLE001
            logger.debug("Session summary failed: %s", exc)
            summary = ""
        if not summary:
            summary = self._fallback_summary(turns)
        if not summary:
            return
        try:
            self.vault.append_session_summary(summary)
        except BaseException as exc:  # noqa: BLE001
            logger.warning("Could not write session summary to the vault: %s", exc)
        if rollup:
            try:
                RollingMemory(self.vault).rollup()
            except Exception as exc:  # noqa: BLE001 — rollups are best-effort
                logger.debug("Long-term rollup skipped: %s", exc)
        else:
            logger.debug("Long-term rollup deferred to next startup")
        self._refresh_timeline()

    def _summarize(self, turns: list[tuple[str, str]]) -> str:
        from src.l3_llm.llm_processor import LLMProcessor

        transcript = "\n".join(f"User: {u}\nCasper: {r}" for u, r in turns)
        prompt = (
            "Summarize this conversation session in 3-5 concise bullet points "
            "covering what was discussed, decided, or requested. Do not include "
            "details that belong in long-term memory notes.\n\n"
            f"Transcript:\n{transcript}\n\nSummary:"
        )
        reply = LLMProcessor().generate(prompt)
        return reply.strip()

    def _fallback_summary(self, turns: list[tuple[str, str]]) -> str:
        """Raw, offline-safe summary so a session is never lost to an LLM outage
        or an interrupt during shutdown (KeyboardInterrupt is a BaseException)."""
        lines = [
            f"- {user.strip() if user.strip() else '(inaudible)'} -> {reply.strip() if reply.strip() else '(no reply)'}"
            for user, reply in turns
        ]
        return "\n".join(lines)

    def _refresh_timeline(self) -> None:
        try:
            canvas = CanvasManager(self.vault.vault_path)
            daily = [
                str(p.relative_to(self.vault.vault_path))
                for p in self.vault.list_notes()
                if daily_note_stem(p.name)
            ]
            canvas.write_timeline(daily)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Timeline canvas refresh skipped: %s", exc)
