"""Layer 2: openWakeWord listener + activation trigger.

Runs a low-CPU sampling loop watching for the custom wake phrase.
openwakeword ships generic built-in models (alexa, hey_jarvis, ...); a custom
"hey casper" model can be dropped in via the ``wake_word.model_path`` config
key (trained offline with openwakeword's trainer). Inference is ONNX-only and
reads the ``hey jarvis`` fallback when the custom model is missing.
"""

from __future__ import annotations

import logging
from typing import Any

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, project_path

logger: logging.Logger = get_logger("casper.l2.wakeword")


class WakeWordDetector:
    """Detects the wake phrase from 16kHz int16 PCM frames."""

    def __init__(self, threshold: float | None = None, sample_rate: int | None = None) -> None:
        self.threshold = (
            threshold
            if threshold is not None
            else float(get_setting("wake_word", "threshold", default=0.5))
        )
        self.sample_rate = sample_rate or int(get_setting("audio", "sample_rate", default=16000))
        self.model_path = str(get_setting("wake_word", "model_path", default="") or "")
        self.fallback_model_path = str(
            get_setting("wake_word", "fallback_model_path", default="") or ""
        )
        self.feature_models_dir = str(
            get_setting("wake_word", "feature_models_dir", default="") or ""
        )
        self.inference_framework = str(
            get_setting("wake_word", "inference_framework", default="onnx") or "onnx"
        )
        self._detector = None

    def load_model(self) -> None:
        try:
            from openwakeword import Model
        except ImportError as exc:
            logger.warning("openwakeword not installed: %s", exc)
            return
        kwargs: dict[str, Any] = {"inference_framework": self.inference_framework}
        if self.feature_models_dir:
            feature_dir = project_path(self.feature_models_dir)
            kwargs["melspec_model_path"] = str(feature_dir / "melspectrogram.onnx")
            kwargs["embedding_model_path"] = str(feature_dir / "embedding_model.onnx")
        custom = project_path(self.model_path) if self.model_path else None
        fallback = project_path(self.fallback_model_path) if self.fallback_model_path else None
        if custom is not None and custom.is_file():
            models = [str(custom)]
        elif fallback is not None and fallback.is_file():
            models = [str(fallback)]
        else:
            logger.error("No wake-word ONNX model found; run scripts/fetch_wake_models.py")
            return
        try:
            detector = Model(wakeword_models=models, **kwargs)
        except Exception as exc:  # noqa: BLE001 — a failed load must not kill the session
            logger.warning("Wake word model failed to load from %s: %s", models[0], exc)
            return
        if not hasattr(detector, "predict"):
            logger.warning("openwakeword model lacks predict()")
            return
        self._detector = detector
        logger.info("Wake word model loaded from %s", models[0])

    @property
    def loaded(self) -> bool:
        return self._detector is not None

    def process_frame(self, pcm: bytes) -> bool:
        """Return True when the wake phrase is detected in ``pcm``."""
        if self._detector is None:
            return False
        import numpy as np

        audio = np.frombuffer(pcm, dtype=np.int16)
        predictions = self._detector.predict(audio)
        triggered = any(v > self.threshold for v in predictions.values())
        if triggered:
            logger.info("Wake word triggered")
        return triggered
