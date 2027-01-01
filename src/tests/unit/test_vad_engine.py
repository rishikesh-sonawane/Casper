"""Unit tests for VAD (L2, Silero)."""

from __future__ import annotations

from src.l2_speech.vad_engine import FRAME_SAMPLES, VADEngine


class TestVADEngine:
    def test_defaults_read_from_config(self):
        engine = VADEngine()
        assert engine.threshold == 0.5
        assert engine.sample_rate == 16000

    def test_overrides_wins(self):
        engine = VADEngine(threshold=0.9, sample_rate=8000)
        assert engine.threshold == 0.9
        assert engine.sample_rate == 8000

    def test_process_returns_no_speech_without_model(self):
        engine = VADEngine()
        event = engine.process(b"\x00" * (FRAME_SAMPLES * 2))
        assert event.is_speech is False

    def test_process_frame_returns_zero_without_model(self):
        engine = VADEngine()
        assert engine.process_frame(b"\x00" * (FRAME_SAMPLES * 2)) == 0.0

    def test_load_model_handles_missing_silero(self, monkeypatch):
        import sys

        monkeypatch.setitem(sys.modules, "silero_vad", None)
        engine = VADEngine()
        engine.load_model()  # should not raise
        assert engine.loaded is False


class TestVADWithFakeModel:
    def test_process_frame_uses_threshold_gate(self) -> None:
        engine = VADEngine()

        class FakeModel:
            def __call__(self, audio: object, sample_rate: int) -> object:
                return type("P", (), {"item": lambda s: 0.9})()

        engine._model = FakeModel()  # type: ignore[assignment]
        assert engine.process_frame(b"\x00" * (FRAME_SAMPLES * 2)) == 0.9
        assert engine.process(b"\x00" * (FRAME_SAMPLES * 2)).is_speech is True
