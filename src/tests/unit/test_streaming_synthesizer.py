"""Unit tests for the streaming synthesizer (L8)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from src.l8_output.streaming_synthesizer import StreamingSynthesizer


class FakeTTSEngine:
    def __init__(self) -> None:
        self.synthesized: list[str] = []

    def split_sentences(self, text: str) -> list[str]:
        boundaries = (".", "!", "?", "\n", ";", ":")
        out: list[str] = []
        current = ""
        for char in text:
            current += char
            if char in boundaries:
                out.append(current)
                current = ""
        return out

    def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
        self.synthesized.append(text)
        return text.encode()


class TestStreamingSynthesizer:
    @pytest.mark.asyncio
    async def test_streams_per_sentence(self) -> None:
        from src.l8_output.audio_queue import AudioQueue

        tts = FakeTTSEngine()
        synth = StreamingSynthesizer(tts, AudioQueue())

        async def tokens() -> AsyncIterator[str]:
            for t in ["Hello world. How are you? ", "Fine! trailing"]:
                yield t

        await synth.stream(tokens())
        assert tts.synthesized == ["Hello world.", " How are you?", " Fine!", " trailing"]

    @pytest.mark.asyncio
    async def test_queues_audio_chunks(self) -> None:
        from src.l8_output.audio_queue import AudioQueue

        tts = FakeTTSEngine()
        queue = AudioQueue()
        synth = StreamingSynthesizer(tts, queue)

        async def tokens() -> AsyncIterator[str]:
            yield "First sentence. Second!"

        await synth.stream(tokens())
        assert queue.qsize == 2


class TestGenerateStreamPath:
    @pytest.mark.asyncio
    async def test_uses_generate_stream_when_available(self) -> None:
        from src.l8_output.audio_queue import AudioQueue
        from src.l8_output.streaming_synthesizer import StreamingSynthesizer

        class StreamTTS(FakeTTSEngine):
            def synthesize_stream(self, text: str, *, speed: float = 1.0):
                yield b"part1"
                yield b"part2"

        tts = StreamTTS()
        queue = AudioQueue()
        synth = StreamingSynthesizer(tts, queue)

        async def tokens() -> AsyncIterator[str]:
            yield "Hello. Bye."

        await synth.stream(tokens())
        assert queue.qsize == 4  # two stream chunks per sentence, no old chunk calls
        assert tts.synthesized == []  # synthesize_chunk was bypassed
