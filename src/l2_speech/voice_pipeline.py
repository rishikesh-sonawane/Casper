"""Layer 2: Voice pipeline coordinator.

Ties STT + TTS + audio queue into a single voice conversation loop.
The ``processor`` hook is where NLU/orchestrator dispatch plugs in
(Phase 3) — until then it defaults to echoing the user's text.

Dependencies are defined as structural protocols so tests can inject
lightweight fakes (the concrete engines satisfy them implicitly).
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import threading
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from typing import Protocol, cast, runtime_checkable

from src.l2_speech.stt_engine import STTEngine
from src.l2_speech.vad_engine import VADEngine
from src.l3_llm.llm_processor import take_complete_sentences
from src.l8_output.audio_queue import AudioQueue
from src.l8_output.streaming_synthesizer import StreamingSynthesizer
from src.l8_output.tts_engine import TTSEngine
from src.shared.data_structures import STTResult
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l2.pipeline")

Processor = Callable[[str], Awaitable[str]]

_EMOTION_TAG_RE = re.compile(r"^\s*\[([a-z_]+)\]\s*")


@runtime_checkable
class StreamProcessor(Protocol):
    """A processor that can stream reply tokens as they are generated."""

    def stream(self, text: str, *, speak: bool = True) -> AsyncIterator[str]: ...


SpeechProcessor = Processor | StreamProcessor


@runtime_checkable
class STTProvider(Protocol):
    def load_model(self) -> None: ...

    def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult: ...


@runtime_checkable
class TTSProvider(Protocol):
    def load_model(self) -> None: ...

    def split_sentences(self, text: str) -> list[str]: ...

    def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes | None: ...

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None: ...


@runtime_checkable
class VADProvider(Protocol):
    def load_model(self) -> None: ...


class VoicePipeline:
    """Coordinates the realtime voice loop (listener → understand → speak)."""

    def __init__(
        self,
        stt: STTProvider | None = None,
        tts: TTSProvider | None = None,
        vad: VADProvider | None = None,
        queue: AudioQueue | None = None,
        processor: SpeechProcessor | None = None,
    ) -> None:
        self.stt: STTProvider = stt or STTEngine()
        self.tts: TTSProvider = tts or TTSEngine()
        self.vad: VADProvider = vad or VADEngine()
        self.queue = queue or AudioQueue()
        self.synthesizer = StreamingSynthesizer(self.tts, self.queue)
        self.processor = processor
        self.current_emotion = "neutral"
        self._reply_speed: float | None = None
        self._models_loaded = False
        self._load_lock = threading.Lock()

    def load_models(self) -> None:
        """Load all speech models (safe to call more than once)."""
        with self._load_lock:
            if self._models_loaded:
                return
            self.stt.load_model()
            self.vad.load_model()
            self.tts.load_model()
            self._models_loaded = True
            logger.info("Voice pipeline models loaded")

    async def handle_text(self, text: str) -> str:
        """Route user text to the processor (orchestrator) and return the reply.

        Default processor echoes the input so the pipeline is usable before
        Phase 3 wires in NLU/agent dispatch.
        """
        processor = self.processor
        if isinstance(processor, StreamProcessor):
            parts = [part async for part in processor.stream(text)]
            reply = "".join(parts).strip() or text
        elif processor is not None:
            reply = await processor(text)
        else:
            reply = text
        emotion, reply = self._extract_emotion(reply)
        if emotion:
            self._set_emotion(emotion)
        return reply

    def _extract_emotion(self, reply: str) -> tuple[str | None, str]:
        """Detect and strip a leading ``[emotion]`` tag, e.g. ``[joy]``."""
        m = _EMOTION_TAG_RE.match(reply)
        if not m:
            return None, reply
        return m.group(1), reply[m.end() :]

    def _set_emotion(self, emotion: str) -> None:
        """Establish the emotion for the current reply and re-roll its speed."""
        self.current_emotion = emotion
        self._reply_speed = None

    def emotion_speed(self) -> float:
        """Speaking-rate multiplier for the current emotion, with light jitter.

        The jitter roll is cached for the whole reply — every sentence of one
        reply speaks at the same rate. The cache is invalidated whenever the
        emotion is (re)established (``_set_emotion``), so a new reply gets a
        fresh roll.
        """
        if self._reply_speed is not None:
            return self._reply_speed
        speeds = get_setting("audio", "emotion_speed", default={}) or {}
        base = float(speeds.get(self.current_emotion, 1.0))
        jitter = float(get_setting("audio", "emotion_jitter", default=0.03))
        self._reply_speed = max(0.8, min(1.2, base + random.uniform(-jitter, jitter)))
        return self._reply_speed

    async def stream_reply(self, text: str, *, speak: bool = True) -> AsyncIterator[str]:
        """Yield reply segments, keeping fenced code blocks intact.

        ``speak=False`` marks a typed turn: nothing will be synthesized, so the
        processor is told to yield a research report whole rather than trimmed.

        Text is yielded **raw** so the chat UI keeps markdown/code formatting;
        the WebSocket layer sanitizes each segment separately for TTS. Code
        blocks (``` ... ```) are atomic: periods inside code never split a
        segment, and their newlines survive. A leading ``[emotion]`` tag is
        consumed and sets ``self.current_emotion``.
        """
        self._set_emotion("neutral")
        processor = self.processor

        def split_prose(prose: str) -> tuple[list[str], str]:
            done, remainder = take_complete_sentences(prose)
            return [s.rstrip(" \t") for s in done if s.strip(" \t")], remainder

        def pump(buffer: str, in_code: bool) -> tuple[list[str], str, bool]:
            """Extract complete segments; return pending buffer + code state."""
            segments: list[str] = []
            while True:
                if in_code:
                    close = buffer.find("```", 3)
                    if close < 0:
                        break
                    segments.append(buffer[: close + 3])
                    buffer = buffer[close + 3 :]
                    in_code = False
                    continue
                fence = buffer.find("```")
                if fence < 0:
                    done, buffer = split_prose(buffer)
                    segments.extend(done)
                    break
                done, pending = split_prose(buffer[:fence])
                segments.extend(done)
                if pending.strip():
                    segments.append(pending)
                buffer = buffer[fence:]
                in_code = True
            return segments, buffer, in_code

        def finish(buffer: str, in_code: bool) -> list[str]:
            segments, buffer, in_code = pump(buffer, in_code)
            if buffer.strip():
                segments.append(buffer if in_code else buffer.strip())
            return segments

        if isinstance(processor, StreamProcessor):
            buffer = ""
            in_code = False
            async with aclosing(
                cast(AsyncGenerator[str, None], processor.stream(text, speak=speak))
            ) as chunks:
                async for chunk in chunks:
                    buffer += chunk
                    emotion, remainder = self._extract_emotion(buffer)
                    if emotion:
                        self._set_emotion(emotion)
                        buffer = remainder
                    segments, buffer, in_code = pump(buffer, in_code)
                    for segment in segments:
                        yield segment
            for segment in finish(buffer, in_code):
                yield segment
            return

        reply = await self.handle_text(text)
        emotion, reply = self._extract_emotion(reply)
        if emotion:
            self._set_emotion(emotion)
        for segment in finish(reply, False):
            yield segment

    async def speak(self, reply: str) -> None:
        """Synthesize the reply and stream it to the audio queue."""
        await self.synthesizer.stream(_async_chars(reply))

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None:
        """Synthesize text into raw PCM bytes (24kHz) for sending over the wire."""
        self.load_models()
        return self.tts.synthesize(text, speed=speed)

    async def synthesize_async(self, text: str, *, speed: float = 1.0) -> bytes | None:
        """Synthesize without blocking the event loop (TTS is slow)."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: self.synthesize(text, speed=speed))

    async def synthesize_stream_async(
        self, text: str, *, speed: float = 1.0
    ) -> AsyncIterator[bytes]:
        """Yield PCM chunks while Kokoro is still synthesizing the sentence.

        Falls back to one full chunk when the TTS engine is not loaded yet or
        does not support streaming, so tests and non-Kokoro providers keep the
        old contract.
        """
        streamer = getattr(self.tts, "synthesize_stream", None)
        if not getattr(self.tts, "loaded", False) or not callable(streamer):
            audio = await self.synthesize_async(text, speed=speed)
            if audio:
                yield audio
            return

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        stopped = threading.Event()

        def _pump() -> None:
            try:
                for chunk in streamer(text, speed=speed):
                    if stopped.is_set():
                        break
                    if chunk:
                        loop.call_soon_threadsafe(queue.put_nowait, chunk)
            except Exception as exc:  # noqa: BLE001
                logger.warning("TTS stream failed: %s", exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        loop.run_in_executor(None, _pump)
        try:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    return
                yield chunk
        finally:
            stopped.set()

    async def run_utterance(self, text: str) -> str:
        """Full cycle: handle text, speak reply, return the reply."""
        reply = await self.handle_text(text)
        await self.speak(reply)
        return reply

    def transcribe_audio(self, pcm: bytes, *, final: bool = False) -> STTResult:
        """Transcribe a PCM chunk (delegates to the STT engine)."""
        self.load_models()
        return self.stt.transcribe(pcm, final=final)


async def _async_chars(text: str) -> AsyncIterator[str]:
    for char in text:
        yield char
