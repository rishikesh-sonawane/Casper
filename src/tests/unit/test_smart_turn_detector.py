"""Unit tests for the Smart Turn v3.2 ONNX detector (no real model required)."""

from __future__ import annotations

import numpy as np
import pytest

from src.l2_speech import smart_turn_features
from src.l2_speech.smart_turn_detector import SmartTurnDetector


class FakeSession:
    """Stands in for an onnxruntime session; records the features it is given."""

    def __init__(self, score: float = 0.9, *, error: Exception | None = None) -> None:
        self.score = score
        self.error = error
        self.features: np.ndarray | None = None

    def run(self, _outputs, feeds):
        if self.error is not None:
            raise self.error
        self.features = feeds["input_features"]
        return [np.array([[self.score]], dtype=np.float32)]


def test_missing_model_is_not_loaded(tmp_path):
    detector = SmartTurnDetector(str(tmp_path / "absent.onnx"))
    assert detector.load_model() is False
    assert detector.loaded is False
    assert detector.predict(b"\x00\x00" * 1600) is None


def test_empty_model_path_is_not_loaded():
    detector = SmartTurnDetector("")
    assert detector.load_model() is False
    assert detector.predict(b"\x00\x00" * 1600) is None


def test_predict_returns_the_model_probability():
    detector = SmartTurnDetector("unused.onnx")
    detector._session = FakeSession(score=0.72)
    assert detector.predict(b"\x01\x00" * 1600) == pytest.approx(0.72)
    assert detector.last_score == pytest.approx(0.72)
    assert detector.last_inference_ms >= 0.0


def test_short_audio_is_padded_at_the_start(monkeypatch):
    captured: dict[str, np.ndarray] = {}
    real = smart_turn_features.compute_whisper_log_mel_features

    def spy(audio: np.ndarray) -> np.ndarray:
        captured["audio"] = audio
        return real(audio)

    monkeypatch.setattr(smart_turn_features, "compute_whisper_log_mel_features", spy)
    detector = SmartTurnDetector("unused.onnx", max_audio_s=8.0)
    detector._session = FakeSession()
    pcm = (np.ones(1600, dtype=np.int16) * 1000).tobytes()
    detector.predict(pcm)

    window = captured["audio"]
    assert window.size == 128000
    assert window[-1600:].any()  # speech sits at the end
    assert not window[:1600].any()  # zeros padded before it


def test_long_audio_keeps_the_last_eight_seconds(monkeypatch):
    captured: dict[str, np.ndarray] = {}
    real = smart_turn_features.compute_whisper_log_mel_features

    def spy(audio: np.ndarray) -> np.ndarray:
        captured["audio"] = audio
        return real(audio)

    monkeypatch.setattr(smart_turn_features, "compute_whisper_log_mel_features", spy)
    detector = SmartTurnDetector("unused.onnx", max_audio_s=8.0)
    detector._session = FakeSession()
    samples = np.arange(16000 * 10, dtype=np.int16)
    detector.predict(samples.tobytes())

    window = captured["audio"]
    assert window.size == 128000
    assert window[-1] == samples[-1] / 32768.0


def test_inference_error_falls_back_instead_of_raising():
    detector = SmartTurnDetector("unused.onnx")
    detector._session = FakeSession(error=RuntimeError("boom"))
    assert detector.predict(b"\x01\x00" * 1600) is None
    assert detector.failed is True
