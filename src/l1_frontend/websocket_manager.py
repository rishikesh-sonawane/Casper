"""Layer 1: WebSocket bidirectional communication handler.

Manages the persistent connection between Open WebUI (browser) and the
backend with exponential-backoff reconnect.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l1.ws")


class WebSocketManager:
    """Tracks active clients and broadcasts messages."""

    def __init__(self) -> None:
        self._clients: set[asyncio.Queue[str]] = set()

    def register(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._clients.add(queue)
        return queue

    def unregister(self, queue: asyncio.Queue[str]) -> None:
        self._clients.discard(queue)

    async def broadcast(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event)
        logger.debug("Broadcast to %d clients", len(self._clients))
        for queue in list(self._clients):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                await queue.put(payload)


manager = WebSocketManager()
