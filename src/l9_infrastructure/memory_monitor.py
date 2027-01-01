"""Layer 9: Continuous 5s memory tracking (16GB budget)."""

from __future__ import annotations

import logging
import threading

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l9.memory")

RAM_BUDGET_GB = 16
POLL_INTERVAL_S = 5
WARN_THRESHOLD_MB = 1024


class MemoryMonitor:
    """Periodically samples system memory and warns near the budget."""

    def __init__(self, interval_s: int = POLL_INTERVAL_S) -> None:
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def sample(self) -> dict[str, float]:
        import psutil

        vm = psutil.virtual_memory()
        return {
            "total_mb": vm.total / (1024**2),
            "available_mb": vm.available / (1024**2),
            "used_percent": vm.percent,
        }

    def _loop(self) -> None:
        while not self._stop.is_set():
            sample = self.sample()
            available_gb = sample["available_mb"] / 1024
            if available_gb < WARN_THRESHOLD_MB / 1024:
                logger.warning("CRITICAL memory: %.1f GB available", available_gb)
            elif available_gb < 4:
                logger.warning("Low memory: %.1f GB available", available_gb)
            self._stop.wait(self.interval_s)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("Memory monitor started (interval=%ds)", self.interval_s)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.interval_s + 1)
