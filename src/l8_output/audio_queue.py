"""Layer 8: asyncio.Queue(maxsize) for buffering TTS audio."""

from __future__ import annotations

import asyncio

from src.shared.utils import get_setting


class AudioQueue:
    """Bounded queue buffering PCM chunks before playback."""

    def __init__(self, maxsize: int | None = None) -> None:
        maxsize = maxsize or int(get_setting("audio", "audio_queue_maxsize", default=100))
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=maxsize)

    async def put(self, chunk: bytes) -> None:
        await self._queue.put(chunk)

    async def get(self) -> bytes | None:
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=0.05)
        except TimeoutError:
            return None

    @property
    def qsize(self) -> int:
        return self._queue.qsize()

    async def clear(self) -> None:
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
