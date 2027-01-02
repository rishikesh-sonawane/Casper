"""Unit tests for the voice pipeline coordinator (L2)."""

from __future__ import annotations

import pytest

from src.l2_speech.voice_pipeline import VoicePipeline, _async_chars
from src.shared.data_structures import STTResult


class TestVoicePipeline:
    @pytest.mark.asyncio
    async def test_default_processor_echoes(self):
        pipe = VoicePipeline()
        assert await pipe.handle_text("hello") == "hello"

    @pytest.mark.asyncio
    async def test_custom_processor(self):
        async def processor(text: str) -> str:
            return f"processed: {text}"

        pipe = VoicePipeline(processor=processor)
        assert await pipe.handle_text("hi") == "processed: hi"

    @pytest.mark.asyncio
    async def test_stream_reply_with_streaming_processor(self):
        class FakeStreamingProcessor:
            async def stream(self, text: str, *, speak: bool = True):
                for chunk in ["Hello. ", "How ", "are ", "you? 😊"]:
                    yield chunk

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

        pipe = VoicePipeline(processor=FakeStreamingProcessor(), tts=FakeTTS())
        sentences = [s async for s in pipe.stream_reply("hi")]
        assert sentences == ["Hello.", "How are you?", "😊"]

    @pytest.mark.asyncio
    async def test_stream_reply_falls_back_to_full_reply(self):
        async def processor(text: str) -> str:
            return "Hello world. This is a reply. 😊"

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [s for s in ["Hello world.", " This is a reply.", " 😊"] if s]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

        pipe = VoicePipeline(processor=processor, tts=FakeTTS())
        sentences = [s async for s in pipe.stream_reply("hi")]
        assert sentences == ["Hello world.", "This is a reply.", "😊"]

    @pytest.mark.asyncio
    async def test_stream_reply_keeps_fenced_code_atomic(self):
        code = "```python\ndef f():\n    x = ''.join([])\n    return x\n```"
        reply = f"Here's the script:\n\n{code}\n\nDone."

        class FakeStreamingProcessor:
            async def stream(self, text: str, *, speak: bool = True):
                yield reply

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00"

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00"

        pipe = VoicePipeline(processor=FakeStreamingProcessor(), tts=FakeTTS())
        segments = [s async for s in pipe.stream_reply("hi")]
        assert code in segments
        assert any("def f():" in s and "return x" in s and "\n" in s for s in segments)
        assert not any(s == "x = ''." for s in segments)

    @pytest.mark.asyncio
    async def test_stream_reply_preserves_markdown_newlines(self):
        reply = "## Benefits\n\nGreen tea contains catechins. It also has caffeine.\n\n## Risks\nToo much iron."

        class FakeStreamingProcessor:
            async def stream(self, text: str, *, speak: bool = True):
                yield reply

        pipe = VoicePipeline(processor=FakeStreamingProcessor())
        segments = [s async for s in pipe.stream_reply("hi", speak=False)]
        assert any(s.endswith("\n") for s in segments)
        # Same join the chat UI uses (a space only where neither side has whitespace).
        joined = ""
        for segment in segments:
            if joined and not joined[-1].isspace() and not segment[0].isspace():
                joined += " "
            joined += segment
        assert joined == reply

    @pytest.mark.asyncio
    async def test_stream_reply_detects_emotion_tag(self):
        class FakeStreamingProcessor:
            async def stream(self, text: str, *, speak: bool = True):
                for chunk in ["[joy] ", "Hello! ", "This ", "is ", "great!"]:
                    yield chunk

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

        pipe = VoicePipeline(processor=FakeStreamingProcessor(), tts=FakeTTS())
        sentences = [s async for s in pipe.stream_reply("hi")]
        assert sentences == ["Hello!", "This is great!"]
        assert pipe.current_emotion == "joy"

    @pytest.mark.asyncio
    async def test_synthesize_stream_async_yields_kokoro_chunks(self):
        class FakeTTS:
            loaded = True

            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b""

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b""

            def synthesize_stream(self, text: str, *, speed: float = 1.0):
                yield b"\x01\x00"
                yield b"\x02\x00"

        pipe = VoicePipeline(tts=FakeTTS())
        chunks = [c async for c in pipe.synthesize_stream_async("hi")]
        assert chunks == [b"\x01\x00", b"\x02\x00"]

    @pytest.mark.asyncio
    async def test_synthesize_stream_async_falls_back_when_not_loaded(self, monkeypatch):
        pipe = VoicePipeline(processor=None)

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00\x01"

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        chunks = [c async for c in pipe.synthesize_stream_async("hi")]
        assert chunks == [b"\x00\x01"]

    def test_emotion_speed_uses_config(self, monkeypatch):
        pipe = VoicePipeline()
        pipe.current_emotion = "joy"
        monkeypatch.setattr("src.l2_speech.voice_pipeline.random.uniform", lambda a, b: 0.0)
        assert pipe.emotion_speed() == pytest.approx(1.08)

    def test_emotion_speed_rolls_once_per_reply(self, monkeypatch):
        """Jitter is rolled ONCE per reply — every sentence speaks at the same rate."""
        pipe = VoicePipeline()
        pipe.current_emotion = "joy"
        rolls = iter([0.03, -0.03])
        monkeypatch.setattr(
            "src.l2_speech.voice_pipeline.random.uniform",
            lambda a, b: next(rolls),
        )
        first = pipe.emotion_speed()
        second = pipe.emotion_speed()
        assert second == first
        assert first == pytest.approx(1.11)  # joy 1.08 + first roll 0.03

    @pytest.mark.asyncio
    async def test_emotion_speed_rerolls_for_new_reply(self, monkeypatch):
        """Starting a new reply invalidates the cached roll (no stale speed)."""
        pipe = VoicePipeline()
        pipe.current_emotion = "calm"
        rolls = iter([0.03, -0.03])
        monkeypatch.setattr(
            "src.l2_speech.voice_pipeline.random.uniform",
            lambda a, b: next(rolls),
        )
        first = pipe.emotion_speed()
        assert first == pytest.approx(0.95)  # calm 0.92 + 0.03

        sentences = [s async for s in pipe.stream_reply("[joy] Hi there.")]
        assert sentences  # reply streamed
        assert pipe.current_emotion == "joy"
        second = pipe.emotion_speed()
        assert second == pytest.approx(1.05)  # joy 1.08 - 0.03 (fresh roll)
        assert second != first

    def test_extract_emotion(self):
        pipe = VoicePipeline()
        assert pipe._extract_emotion("[calm] Take your time.") == ("calm", "Take your time.")
        assert pipe._extract_emotion("No tag here.") == (None, "No tag here.")

    @pytest.mark.asyncio
    async def test_speak_queues_audio(self):
        class FakeTTS:
            def __init__(self) -> None:
                self.chunks: list[str] = []

            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text] if text.endswith(".") else []

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                self.chunks.append(text)
                return b"\x00" * 100

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                self.chunks.append(text)
                return b"\x00" * 100

        tts = FakeTTS()
        pipe = VoicePipeline(tts=tts)
        await pipe.speak("Hi there.")
        assert tts.chunks == ["Hi there."]

    @pytest.mark.asyncio
    async def test_synthesize_async_returns_pcm(self):
        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 100

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x01" * 200

        pipe = VoicePipeline(tts=FakeTTS())
        pipe._models_loaded = True  # the real transcriber would be downloaded
        pcm = await pipe.synthesize_async("hi")
        assert pcm == b"\x01" * 200

    @pytest.mark.asyncio
    async def test_run_utterance_returns_reply(self):
        pipe = VoicePipeline()
        assert await pipe.run_utterance("hello") == "hello"

    def test_transcribe_audio_delegates(self):
        class FakeSTT:
            def load_model(self) -> None:
                pass

            def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
                return STTResult(text="hi", confidence=1.0, is_final=final)

        pipe = VoicePipeline(stt=FakeSTT())
        result = pipe.transcribe_audio(b"\x00" * 3200, final=True)
        assert result.text == "hi"
        assert result.is_final is True

    def test_load_models_safe(self):
        class FakeSTT:
            def load_model(self) -> None:
                pass

            def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
                return STTResult(text="", confidence=0.0, is_final=final)

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return []

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes | None:
                return None

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None:
                return None

        class FakeVAD:
            def load_model(self) -> None:
                pass

        pipe = VoicePipeline(stt=FakeSTT(), tts=FakeTTS(), vad=FakeVAD())
        pipe.load_models()  # no raise


class TestAsyncChars:
    @pytest.mark.asyncio
    async def test_yields_each_char(self):
        chars = [c async for c in _async_chars("ab")]
        assert chars == ["a", "b"]

    @pytest.mark.asyncio
    async def test_stream_reply_fallback_flushes_unpunctuated_tail(self):
        """A4: replies without terminal punctuation must not be dropped."""

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return []  # no boundaries — trailing partial only

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 10

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 10

        pipe = VoicePipeline(processor=None, tts=FakeTTS())
        sentences = [s async for s in pipe.stream_reply("hello casper")]
        assert sentences == ["hello casper"]


def test_retrieve_context_includes_recent_daily_summaries(monkeypatch, tmp_path):
    from pathlib import Path

    from src.l5_orchestration import intent

    class FakeVault:
        def search_text(self, text, top_k=2):
            return ["related note"]

        def named_notes(self, text, limit=2):
            return []

        def fact_bullets(self, limit=20):
            return []

        def fact_lines(self, query, limit=4):
            return []

        def list_notes(self):
            folder = Path(tmp_path) / "vault"
            folder.mkdir(exist_ok=True)
            notes = []
            for name in ("2026-11-18.md", "2026-11-17.md", "other.md"):
                path = folder / name
                path.write_text(f"Summary in {name}")
                notes.append(path)
            return notes

    monkeypatch.setattr("src.l7_memory.vault_memory.VaultMemory", lambda: FakeVault())
    monkeypatch.setattr(
        "src.l7_memory.rolling_memory.RollingMemory.retrieve",
        lambda self, query: ["2026-W48: User likes jazz"],
    )
    context = intent._retrieve_context("hello")
    assert "2026-11-18" in context
    assert "other.md" not in context
    assert "LONG-TERM SUMMARIES" in context
    assert "User likes jazz" in context


def test_streaming_stt_throttles_transcription_updates():
    from src.l2_speech.stt_engine import STTEngine

    class FakeStream:
        def __init__(self) -> None:
            self.adds = 0
            self.updates = 0

        def add_audio(self, *a, **k):
            self.adds += 1

        def update_transcription(self):
            self.updates += 1
            return type("T", (), {"lines": [type("L", (), {"text": "partial"})()]})()

    engine = STTEngine()
    stream = FakeStream()
    engine._stream = stream
    engine._model = object()
    engine.partial_update_interval_s = 10.0  # force throttle
    import struct

    chunk = struct.pack("<512h", *([100] * 512))
    assert engine.add_audio(chunk) == "partial"
    assert engine.add_audio(chunk) == "partial"
    assert stream.adds == 2
    assert stream.updates == 1  # second update skipped while throttled
