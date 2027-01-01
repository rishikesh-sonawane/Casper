"""Layer 8: Token-level streaming synthesis logic.

Buffers incoming tokens and synthesizes per sentence so the first audio
arrives as soon as the first sentence is complete (low TTS latency).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from src.l8_output.audio_queue import AudioQueue
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l8.stream")


class StreamingSynthesizer:
    """Feeds tokens to TTS and streams resulting PCM chunks."""

    def __init__(self, tts_engine: Any, queue: AudioQueue) -> None:
        self.tts = tts_engine
        self.queue = queue

    async def stream(self, tokens: AsyncIterator[str]) -> None:
        buffer = ""
        async for token in tokens:
            buffer += token
            sentences = self.tts.split_sentences(buffer)
            if not sentences:
                continue
            complete = "".join(sentences)
            buffer = buffer[len(complete) :]
            for sentence in sentences:
                if hasattr(self.tts, "synthesize_stream"):
                    for pcm in self.tts.synthesize_stream(sentence):
                        if pcm:
                            await self.queue.put(pcm)
                else:
                    pcm = self.tts.synthesize_chunk(sentence)
                    if pcm:
                        await self.queue.put(pcm)
        if buffer.strip():
            pcm = self.tts.synthesize_chunk(buffer)
            if pcm:
                await self.queue.put(pcm)
