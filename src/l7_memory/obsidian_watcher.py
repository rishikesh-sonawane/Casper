"""Layer 7: FileSystemEventHandler for vault changes.

Re-indexes notes when the Obsidian vault changes on disk (debounced).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from watchdog.observers.api import BaseObserver

logger: logging.Logger = get_logger("casper.l7.obsidian")

OnChange = Callable[[], object]


class ObsidianWatcher:
    """Watches the vault directory and triggers re-indexing."""

    def __init__(
        self,
        vault_path: str = "data/obsidian_vault",
        on_change: OnChange | None = None,
        debounce_s: float = 2.0,
    ) -> None:
        self.vault_path = Path(vault_path)
        self.on_change = on_change
        self.debounce_s = debounce_s
        self._observer: BaseObserver | None = None
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def _schedule(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self.debounce_s, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def _fire(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception as exc:  # noqa: BLE001
                logger.error("Vault re-index failed: %s", exc)

    def start(self) -> None:
        import importlib.util

        if importlib.util.find_spec("watchdog") is None:
            logger.warning("watchdog not installed")
            return
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer

        outer = self

        class _Handler(FileSystemEventHandler):
            def on_any_event(self, event) -> None:  # type: ignore[no-untyped-def]
                if not event.is_directory:
                    logger.info("Vault changed: %s", event.src_path)
                    outer._schedule()

        observer = Observer()
        observer.schedule(_Handler(), str(self.vault_path), recursive=True)
        observer.start()
        self._observer = observer
        logger.info("Obsidian watcher started on %s", self.vault_path)

    def stop(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
        if self._observer is not None:
            self._observer.stop()
            self._observer.join()
