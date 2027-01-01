"""Unit tests for the STT engine (L2, Moonshine)."""

from __future__ import annotations

import sys
from typing import ClassVar

from src.l2_speech.stt_engine import STTEngine


class TestSTTEngine:
    def test_defaults_read_from_config(self):
        engine = STTEngine()
        assert engine.sample_rate == 16000

    def test_transcribe_returns_empty_without_model(self):
        engine = STTEngine()
        result = engine.transcribe(b"\x00" * 3200)
        assert result.text == ""
        assert result.confidence == 0.0
        assert result.is_final is False

    def test_load_model_handles_missing_moonshine(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "moonshine_voice", None)
        engine = STTEngine()
        engine.load_model()  # should not raise
        assert engine.loaded is False

    def test_streaming_without_model_is_noop(self):
        engine = STTEngine()
        engine.begin()
        assert engine.add_audio(b"\x00" * 3200) == ""
        result = engine.end()
        assert result.text == ""
        assert result.is_final is True


class TestSTTStreamingWithFakeModel:
    def test_begin_add_end_flow(self) -> None:
        engine = STTEngine()

        class FakeLine:
            text: ClassVar[str] = "hello world"

        class FakeTranscript:
            lines: ClassVar[list[FakeLine]] = [FakeLine()]

        class FakeStream:
            def __init__(self) -> None:
                self.started = False
                self.closed = False
                self.audio: list[list[float]] = []

            def start(self) -> None:
                self.started = True

            def add_audio(self, audio: list[float], sample_rate: int = 16000) -> None:
                self.audio.append(audio)

            def update_transcription(self) -> FakeTranscript:
                return FakeTranscript()

            def stop(self) -> None:
                pass

            def close(self) -> None:
                self.closed = True

        class FakeTranscriber:
            def __init__(self) -> None:
                self.streams: list[FakeStream] = []

            def create_stream(self) -> FakeStream:
                s = FakeStream()
                self.streams.append(s)
                return s

        engine._model = FakeTranscriber()
        engine.begin()
        assert engine._stream is not None
        assert engine._stream.started is True

        partial = engine.add_audio(b"\x00" * 3200)
        assert partial == "hello world"

        result = engine.end()
        assert result.text == "hello world"
        assert result.is_final is True
        assert engine._stream is None


def test_begin_closes_a_stream_left_open_by_an_interrupted_turn():
    class Stream:
        closed = False

        def start(self) -> None: ...

        def stop(self) -> None: ...

        def close(self) -> None:
            self.closed = True

    class Model:
        def create_stream(self) -> Stream:
            return Stream()

    engine = STTEngine()
    engine._model = Model()
    engine.begin()
    leftover = engine._stream
    engine.begin()
    assert leftover is not None and leftover.closed
    assert engine._stream is not leftover
