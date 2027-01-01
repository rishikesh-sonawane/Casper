"""Layer 7: Memory service — vault indexing, watcher, SQLite.

Owns the long-running memory pieces (Obsidian watcher + vault index, SQLite
history/preferences) and exposes them to the daemon and the orchestrator.
"""

from __future__ import annotations

import logging

from src.l7_memory.canvas_manager import CanvasManager, daily_note_stem
from src.l7_memory.obsidian_watcher import ObsidianWatcher
from src.l7_memory.rolling_memory import RollingMemory
from src.l7_memory.session_logger import SessionLogger
from src.l7_memory.sqlite_manager import SQLiteManager
from src.l7_memory.vault_memory import VaultMemory
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l7.memory")


class MemoryService:
    """Wires vault indexing, the watcher, SQLite, session logs, and canvases."""

    def __init__(self, vault: VaultMemory | None = None) -> None:
        self.vault = vault or VaultMemory()
        self.watcher: ObsidianWatcher | None = None
        self.session_logger: SessionLogger | None = None
        self._sqlite: SQLiteManager | None = None

    @property
    def sqlite(self) -> SQLiteManager:
        if self._sqlite is None:
            db_path = str(get_setting("storage", "sqlite_db_path", default="data/sqlite/casper.db"))
            self._sqlite = SQLiteManager(db_path)
        return self._sqlite

    def start(self) -> None:
        """Index the vault once, then watch it for changes."""
        try:
            count = self.vault.index()
            logger.info("Vault indexed at startup (%d notes)", count)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Initial vault index failed: %s", exc)
        self.watcher = ObsidianWatcher(str(self.vault.vault_path), on_change=self.vault.index)
        self.watcher.start()
        idle = int(get_setting("session_logger", "idle_seconds", default=300))
        max_turns = int(get_setting("session_logger", "max_turns_before_flush", default=50))
        self.session_logger = SessionLogger(self.vault, idle_seconds=idle, max_turns=max_turns)
        self.session_logger.start()
        try:
            written = RollingMemory(self.vault).rollup()
            if written:
                logger.info("Long-term rollups written: %d", len(written))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Long-term rollup failed: %s", exc)
        self.refresh_canvases()

    def stop(self) -> None:
        if self.session_logger is not None:
            self.session_logger.stop()
        if self.watcher is not None:
            self.watcher.stop()

    def log_turn(self, text: str, reply: str) -> None:
        """Feed one conversational turn into the per-session summary buffer."""
        if self.session_logger is not None:
            self.session_logger.log_turn(text, reply)

    def refresh_canvases(self) -> None:
        """Rebuild the Timeline + Knowledge Map canvases from current notes."""
        try:
            canvas = CanvasManager(self.vault.vault_path)
            notes = self.vault.list_notes()
            daily = [
                str(p.relative_to(self.vault.vault_path)) for p in notes if daily_note_stem(p.name)
            ]
            canvas.write_timeline(daily)
            hub = str(get_setting("storage", "knowledge_map_hub", default="Casper Memory"))
            hub = hub.removesuffix(".md").strip()
            anchors: list[str] = []
            for p in notes:
                if daily_note_stem(p.name):
                    continue
                stem = p.stem
                if stem.lower() == hub.lower():
                    continue
                anchors.append(str(p.relative_to(self.vault.vault_path)))
            related: dict[str, list[str]] = {}
            for anchor in anchors:
                # Query with the note's own text, not its title: a title is too
                # short to find what the note is actually about.
                try:
                    content = (self.vault.vault_path / anchor).read_text(
                        encoding="utf-8", errors="replace"
                    )
                except OSError:
                    content = anchor.removesuffix(".md")
                related[anchor] = self.vault.related_notes(content[:600], top_k=4)
            canvas.write_knowledge_map(hub, anchors, related)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Canvas refresh skipped: %s", exc)


_memory_service: MemoryService | None = None


def get_memory_service() -> MemoryService:
    """Process-wide singleton memory service."""
    global _memory_service
    if _memory_service is None:
        _memory_service = MemoryService()
    return _memory_service
