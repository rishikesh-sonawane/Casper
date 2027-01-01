"""Unit tests for the L2 speech layer's error codes and engine edge cases.

Voice must keep working when a model misbehaves: the tests pin the failure
paths of the STT stream, the VAD gate, the heuristic turn detector and the
optional Smart Turn model.
"""

from __future__ import annotations

import sys
import time
from typing import Any

import pytest

from src.l2_speech import error_handlers as speech_errors
from src.l2_speech import turn_detector as turn_detector_module
from src.l2_speech import types as speech_types
from src.l2_speech.smart_turn_detector import SmartTurnDetector
from src.l2_speech.stt_engine import STTEngine
from src.l2_speech.turn_detector import TurnDetector
from src.l2_speech.vad_engine import FRAME_SAMPLES, VADEngine
from src.shared.error_base import SpeechError


@pytest.mark.parametrize(
    ("error_type", "code", "message"),
    [
        (
            speech_errors.STTConfidenceLowError,
            "STT_CONFIDENCE_LOW_001",
            "STT confidence below threshold",
        ),
        (speech_errors.STTTimeoutError, "STT_TIMEOUT_002", "STT inference timeout"),
        (speech_errors.STTNoSpeechError, "STT_NO_SPEECH_003", "No speech detected"),
        (speech_errors.VADProcessingError, "VAD_PROCESSING_004", "VAD processing error"),
    ],
)
def test_speech_errors_carry_their_layer_and_code(error_type: type, code: str, message: str):
    error = error_type()
    assert isinstance(error, SpeechError)
    assert error.code == code
    assert error.layer == "L2_SPEECH"
    assert error.trace_id is None
    assert message in str(error)

    tagged = error_type("custom detail", trace_id="trace-1")
    assert tagged.trace_id == "trace-1"
    assert "custom detail" in str(tagged)


def test_layer_types_reexport_the_shared_structures():
    from src.shared.data_structures import STTResult, VADEvent

    assert set(speech_types.__all__) == {"STTResult", "VADEvent"}
    assert speech_types.STTResult is STTResult
    assert speech_types.VADEvent is VADEvent


class _Line:
    def __init__(self, text: str) -> None:
        self.text = text


class _Transcript:
    def __init__(self, *texts: str) -> None:
        self.lines: list[_Line] = [_Line(text) for text in texts]


class _FakeStream:
    def __init__(self, transcript: _Transcript, error: Exception | None = None) -> None:
        self.transcript = transcript
        self.error = error
        self.started = False
        self.stopped = False
        self.closed = False
        self.updates = 0

    def start(self) -> None:
        self.started = True

    def add_audio(self, audio: list[float], sample_rate: int = 16000) -> None:
        pass

    def update_transcription(self) -> _Transcript:
        self.updates += 1
        if self.error is not None:
            raise self.error
        return self.transcript

    def stop(self) -> None:
        self.stopped = True

    def close(self) -> None:
        self.closed = True


class _FakeTranscriber:
    def __init__(self, transcript: _Transcript, error: Exception | None = None) -> None:
        self.transcript = transcript
        self.error = error
        self.transcribe_calls: list[tuple[int, int]] = []
        self.stream: _FakeStream | None = None

    def transcribe_without_streaming(self, audio: list[float], *, sample_rate: int) -> _Transcript:
        self.transcribe_calls.append((len(audio), sample_rate))
        return self.transcript

    def create_stream(self) -> _FakeStream:
        self.stream = _FakeStream(self.transcript, self.error)
        return self.stream


class TestSTTFailurePaths:
    def test_one_shot_transcribe_joins_every_line(self):
        engine = STTEngine()
        engine._model = _FakeTranscriber(_Transcript("hello", "world"))

        result = engine.transcribe(b"\x00" * 4, final=True)

        assert result.text == "hello world"
        assert result.confidence == 1.0
        assert result.is_final is True
        assert engine._model.transcribe_calls == [(2, 16000)]

    def test_partial_updates_are_throttled(self):
        engine = STTEngine()
        model = _FakeTranscriber(_Transcript("hello"))
        engine._model = model
        engine.begin()
        assert model.stream is not None and model.stream.started

        engine._last_update = time.monotonic()
        engine._last_transcript = "cached"

        assert engine.add_audio(b"\x00" * 4) == "cached"
        assert model.stream.updates == 0

    def test_stream_update_failure_keeps_the_last_transcript(self):
        engine = STTEngine()
        model = _FakeTranscriber(_Transcript("hello"), error=RuntimeError("inference died"))
        engine._model = model
        engine.begin()
        engine._last_transcript = "hello"

        assert engine.add_audio(b"\x00" * 4) == "hello"

    def test_end_finalizes_and_closes_even_when_it_fails(self):
        engine = STTEngine()
        model = _FakeTranscriber(_Transcript("hello"), error=RuntimeError("inference died"))
        engine._model = model
        engine.begin()
        stream = model.stream
        assert stream is not None

        result = engine.end()

        assert result.text == ""
        assert result.is_final is True
        assert stream.stopped and stream.closed
        assert engine._stream is None


class TestVADFailurePaths:
    def test_inference_failure_reads_as_no_speech(self):
        engine = VADEngine()

        class _Boom:
            def __call__(self, audio: Any, sample_rate: int) -> Any:
                raise RuntimeError("bad frame")

        engine._model = _Boom()  # type: ignore[assignment]

        assert engine.process_frame(b"\x00" * (FRAME_SAMPLES * 2)) == 0.0
        assert engine.process(b"\x00" * (FRAME_SAMPLES * 2)).is_speech is False


class TestTurnDetectorConfig:
    def test_defaults_come_from_config(self, monkeypatch: pytest.MonkeyPatch):
        def fake_get_setting(section: str, key: str, default: Any = None) -> Any:
            if (section, key) == ("turn_detector", "silence_ms"):
                return 1200
            if (section, key) == ("vad", "threshold"):
                return 0.7
            return default

        monkeypatch.setattr(turn_detector_module, "get_setting", fake_get_setting)
        detector = TurnDetector()

        assert detector.silence_ms == 1200
        assert detector.threshold == 0.7
        assert detector.model_path == ""

    def test_explicit_values_win_over_config(self):
        detector = TurnDetector(model_path="m.onnx", threshold=0.9, silence_ms=200)
        assert (detector.model_path, detector.threshold, detector.silence_ms) == (
            "m.onnx",
            0.9,
            200,
        )

    def test_reset_forgets_speech_frames(self):
        detector = TurnDetector(silence_ms=100, min_speech_frames=2)
        for _ in range(2):
            detector.end_of_turn(speech_prob=0.9, silence_ms=0)
        detector.reset()
        assert detector.end_of_turn(speech_prob=0.0, silence_ms=500) is False


class TestSmartTurnFallbacks:
    def test_unusable_onnx_runtime_falls_back_once(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ):
        model = tmp_path / "smart_turn.onnx"
        model.write_bytes(b"not a model")
        monkeypatch.setattr("src.l2_speech.smart_turn_detector.project_path", lambda path: model)

        class _Options:
            pass

        class _Session:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                raise RuntimeError("bad graph")

        fake_ort = type(
            "onnxruntime",
            (),
            {"SessionOptions": _Options, "InferenceSession": _Session},
        )
        monkeypatch.setitem(sys.modules, "onnxruntime", fake_ort)

        detector = SmartTurnDetector(model_path="models/smart_turn.onnx")
        assert detector.load_model() is False
        assert detector.loaded is False
        # a failed load is cached: no second attempt, no exception for the caller
        assert detector.load_model() is False
        assert detector.predict(b"\x00\x00") is None

    def test_empty_audio_scores_nothing(self):
        detector = SmartTurnDetector(model_path="")
        detector._session = object()  # pretend the model is loaded

        assert detector.load_model() is True
        assert detector.predict(b"") is None
        assert detector.predict(b"\x00") is None  # odd byte is trimmed away
