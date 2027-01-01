"""Unit tests for the wake word detector (L2, openWakeWord)."""

from __future__ import annotations

import sys

import numpy as np

from src.l2_speech.wake_word_detector import WakeWordDetector


class TestWakeWordDetector:
    def test_defaults_read_from_config(self) -> None:
        detector = WakeWordDetector()
        assert detector.threshold == 0.5
        assert detector.sample_rate == 16000
        assert detector.inference_framework == "onnx"

    def test_process_frame_returns_false_without_model(self) -> None:
        detector = WakeWordDetector()
        assert detector.process_frame(b"\x00" * 3200) is False

    def test_load_model_handles_missing_openwakeword(self, monkeypatch) -> None:
        monkeypatch.setitem(sys.modules, "openwakeword", None)
        detector = WakeWordDetector()
        detector.load_model()  # should not raise
        assert detector.loaded is False

    def test_load_model_rejects_missing_predict(self, monkeypatch, tmp_path) -> None:
        class FakeModel:
            def __init__(self, **kwargs: object) -> None:
                self.kwargs = kwargs

        fake = type(sys)("openwakeword")
        fake.Model = FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "openwakeword", fake)
        detector = WakeWordDetector()
        detector.model_path = str(tmp_path / "hey_casper.onnx")
        (tmp_path / "hey_casper.onnx").write_bytes(b"onnx")
        detector.load_model()
        assert detector.loaded is False

    def test_load_model_without_any_model_file_logs_and_stays_unloaded(self, monkeypatch) -> None:
        calls: list[dict[str, object]] = []

        class FakeModel:
            def __init__(self, **kwargs: object) -> None:
                calls.append(kwargs)

            def predict(self, audio: object) -> dict[str, float]:
                return {}

        fake = type(sys)("openwakeword")
        fake.Model = FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "openwakeword", fake)
        detector = WakeWordDetector()
        detector.model_path = ""
        detector.fallback_model_path = ""
        detector.load_model()
        assert detector.loaded is False
        assert calls == []

    def test_load_model_uses_custom_onnx_path(self, monkeypatch, tmp_path) -> None:
        calls: list[dict[str, object]] = []

        class FakeModel:
            def __init__(self, **kwargs: object) -> None:
                calls.append(kwargs)

            def predict(self, audio: object) -> dict[str, float]:
                return {}

        fake = type(sys)("openwakeword")
        fake.Model = FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "openwakeword", fake)
        custom = tmp_path / "hey_casper.onnx"
        custom.write_bytes(b"onnx")
        detector = WakeWordDetector()
        detector.model_path = str(custom)
        detector.load_model()
        assert detector.loaded is True
        assert calls[0]["wakeword_models"] == [str(custom)]
        assert calls[0]["inference_framework"] == "onnx"

    def test_load_model_falls_back_when_custom_is_missing(self, monkeypatch, tmp_path) -> None:
        calls: list[dict[str, object]] = []

        class FakeModel:
            def __init__(self, **kwargs: object) -> None:
                calls.append(kwargs)

            def predict(self, audio: object) -> dict[str, float]:
                return {}

        fake = type(sys)("openwakeword")
        fake.Model = FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "openwakeword", fake)
        fallback = tmp_path / "hey_jarvis_v0.1.onnx"
        fallback.write_bytes(b"onnx")
        detector = WakeWordDetector()
        detector.model_path = str(tmp_path / "missing.onnx")
        detector.fallback_model_path = str(fallback)
        detector.load_model()
        assert detector.loaded is True
        assert calls[0]["wakeword_models"] == [str(fallback)]

    def test_load_model_passes_feature_model_paths(self, monkeypatch, tmp_path) -> None:
        calls: list[dict[str, object]] = []

        class FakeModel:
            def __init__(self, **kwargs: object) -> None:
                calls.append(kwargs)

            def predict(self, audio: object) -> dict[str, float]:
                return {}

        fake = type(sys)("openwakeword")
        fake.Model = FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "openwakeword", fake)
        model = tmp_path / "hey_casper.onnx"
        model.write_bytes(b"onnx")
        detector = WakeWordDetector()
        detector.model_path = str(model)
        detector.feature_models_dir = str(tmp_path)
        detector.load_model()
        assert calls[0]["melspec_model_path"] == str(tmp_path / "melspectrogram.onnx")
        assert calls[0]["embedding_model_path"] == str(tmp_path / "embedding_model.onnx")

    def test_load_model_failure_leaves_detector_unloaded(self, monkeypatch, tmp_path) -> None:
        class FakeModel:
            def __init__(self, **kwargs: object) -> None:
                raise ValueError("Tried to import the tflite runtime")

        fake = type(sys)("openwakeword")
        fake.Model = FakeModel  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "openwakeword", fake)
        model = tmp_path / "hey_casper.onnx"
        model.write_bytes(b"onnx")
        detector = WakeWordDetector()
        detector.model_path = str(model)
        detector.load_model()  # should not raise
        assert detector.loaded is False


class TestWakeWordWithFakeModel:
    def test_process_frame_triggers_above_threshold(self) -> None:
        detector = WakeWordDetector()

        class FakeDetector:
            def predict(self, audio: object) -> dict[str, float]:
                return {"hey_casper": 0.9}

        detector._detector = FakeDetector()  # type: ignore[assignment]
        assert detector.process_frame(b"\x00" * 3200) is True

    def test_process_frame_ignores_below_threshold(self) -> None:
        detector = WakeWordDetector()

        class FakeDetector:
            def predict(self, audio: object) -> dict[str, float]:
                return {"hey_casper": 0.1}

        detector._detector = FakeDetector()  # type: ignore[assignment]
        assert detector.process_frame(b"\x00" * 3200) is False

    def test_process_frame_passes_int16_samples(self) -> None:
        seen: list[np.ndarray] = []

        class FakeDetector:
            def predict(self, audio: np.ndarray) -> dict[str, float]:
                seen.append(audio)
                return {"hey_casper": 0.1}

        detector = WakeWordDetector()
        detector._detector = FakeDetector()  # type: ignore[assignment]
        detector.process_frame(b"\x01\x00" * 1280)
        assert len(seen) == 1
        assert seen[0].dtype == np.int16
        assert seen[0].tolist() == [1] * 1280
