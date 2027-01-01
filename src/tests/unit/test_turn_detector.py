"""E5: optional learned turn detector with a safe heuristic fallback."""

from __future__ import annotations

from src.l2_speech.turn_detector import TurnDetector


def test_heuristic_detects_end_after_silence():
    detector = TurnDetector(model_path="", threshold=0.5)
    for _ in range(5):
        assert detector.end_of_turn(speech_prob=0.9, silence_ms=0) is False
    assert detector.end_of_turn(speech_prob=0.0, silence_ms=900) is True


def test_heuristic_ignores_short_silence():
    detector = TurnDetector(model_path="")
    for _ in range(10):
        assert detector.end_of_turn(speech_prob=0.9, silence_ms=100) is False


def test_optional_model_path_is_config_only():
    detector = TurnDetector(model_path="models/smartturn.onnx")
    assert detector.model_path == "models/smartturn.onnx"
    # no model file is downloaded/loaded here — runtime stays offline-safe
    assert detector.end_of_turn(speech_prob=0.9, silence_ms=0) is False
