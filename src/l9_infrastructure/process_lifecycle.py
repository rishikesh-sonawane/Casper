"""Layer 9: Daemon startup, shutdown, restart logic."""

from __future__ import annotations

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l9.lifecycle")


class ProcessLifecycle:
    """Coordinates graceful startup/shutdown of the Casper daemon."""

    def __init__(self) -> None:
        self._stop_event = asyncio.Event()

    def register_signal_handlers(self) -> None:
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.request_shutdown)

    def request_shutdown(self) -> None:
        logger.info("Shutdown requested")
        self._stop_event.set()

    async def wait_for_shutdown(self) -> None:
        await self._stop_event.wait()

    async def run_forever(
        self,
        startup: Callable[[], Awaitable[None]],
        shutdown: Callable[[], Awaitable[None]],
    ) -> None:
        self.register_signal_handlers()
        await startup()
        logger.info("Daemon running; awaiting shutdown signal")
        await self.wait_for_shutdown()
        await shutdown()
        logger.info("Daemon stopped cleanly")
