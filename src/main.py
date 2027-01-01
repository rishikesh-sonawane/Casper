"""Casper application entry point (daemon listener).

Brings up the FastAPI backend, WebSocket manager, and long-running services
(wake word listener, memory watchers, TTS queue) as a background daemon.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from src.l1_frontend.webui_server import start_server
from src.l7_memory.memory_service import get_memory_service
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.main")


async def _run(stop_event: asyncio.Event) -> None:
    logger.info("Starting Casper daemon")
    memory = get_memory_service()
    memory.start()
    try:
        await start_server(stop_event=stop_event)
    finally:
        memory.stop()


def main() -> None:
    stop_event = asyncio.Event()

    def _request_shutdown(signum: int, frame: object) -> None:
        logger.info("Received signal %s — shutting down gracefully", signal.Signals(signum).name)
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _request_shutdown)
        except ValueError:
            # Not the main thread — fall back to KeyboardInterrupt handling below.
            pass

    try:
        asyncio.run(_run(stop_event))
    except KeyboardInterrupt:
        stop_event.set()
        logger.info("Casper daemon stopped")


if __name__ == "__main__":
    main()
