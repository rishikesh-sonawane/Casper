"""Layer 2: Smart Turn v3.2 learned end-of-turn detector (E5).

Scores the last 8 s of the user's turn with the `smart-turn-v3.2-cpu` ONNX
model and returns the probability that the thought is complete. The model is
local and offline; the file is fetched explicitly by
`scripts/fetch_smart_turn_model.py`, never at runtime.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from src.l2_speech import smart_turn_features
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, project_path

logger = get_logger("casper.l2.smart_turn")

SAMPLE_RATE = 16000
_INPUT_NAME = "input_features"


_shared_detector: SmartTurnDetector | None = None


def shared_detector() -> SmartTurnDetector:
    """Process-wide detector, so the ONNX session loads once, not per turn."""
    global _shared_detector
    if _shared_detector is None:
        _shared_detector = SmartTurnDetector()
    return _shared_detector


def _pad_left(audio: np.ndarray, samples: int) -> np.ndarray:
    """Keep the last ``samples`` samples, zero-padding at the start."""
    if audio.size >= samples:
        return audio[-samples:]
    return np.pad(audio, (samples - audio.size, 0), mode="constant")


class SmartTurnDetector:
    """End-of-turn probability from the Smart Turn v3.2 ONNX model."""

    def __init__(
        self,
        model_path: str | None = None,
        *,
        threshold: float | None = None,
        sample_rate: int = SAMPLE_RATE,
        max_audio_s: float | None = None,
        num_threads: int = 1,
    ) -> None:
        self.model_path = str(
            model_path
            if model_path is not None
            else get_setting("turn_detector", "model_path", default="") or ""
        )
        self.threshold = (
            threshold
            if threshold is not None
            else float(get_setting("turn_detector", "threshold", default=0.5))
        )
        self.max_audio_s = (
            max_audio_s
            if max_audio_s is not None
            else float(get_setting("turn_detector", "max_audio_s", default=8))
        )
        self.sample_rate = sample_rate
        self.num_threads = num_threads
        self._session: Any = None
        self._load_failed = False
        self.failed = False
        self.last_score: float | None = None
        self.last_inference_ms = 0.0

    @property
    def loaded(self) -> bool:
        return self._session is not None

    def load_model(self) -> bool:
        """Load the ONNX session; missing file or bad runtime is not fatal."""
        if self._session is not None:
            return True
        if self._load_failed:
            return False
        if not self.model_path:
            logger.warning("Smart Turn provider selected but turn_detector.model_path is empty")
            self._load_failed = True
            return False
        path = project_path(self.model_path)
        if not path.is_file():
            logger.warning("Smart Turn model missing at %s; using the heuristic", path)
            self._load_failed = True
            return False
        try:
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = self.num_threads
            options.inter_op_num_threads = 1
            options.log_severity_level = 3
            self._session = ort.InferenceSession(
                str(path), sess_options=options, providers=["CPUExecutionProvider"]
            )
        except Exception as exc:  # noqa: BLE001 — optional model must never break voice
            logger.warning("Smart Turn model failed to load (%s); using the heuristic", exc)
            self._load_failed = True
            return False
        logger.info("Smart Turn v3.2 loaded from %s", path)
        return True

    def predict(self, pcm: bytes) -> float | None:
        """End-of-turn probability for one turn of 16 kHz mono PCM16."""
        if not self.load_model():
            return None
        if len(pcm) % 2:
            pcm = pcm[:-1]
        if not pcm:
            return None
        try:
            audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            window = _pad_left(audio, int(self.max_audio_s * self.sample_rate))
            features = smart_turn_features.compute_whisper_log_mel_features(window)[None, ...]
            started = time.perf_counter()
            outputs = self._session.run(None, {_INPUT_NAME: features})
            self.last_inference_ms = (time.perf_counter() - started) * 1000
            score = float(np.asarray(outputs[0]).ravel()[0])
        except Exception as exc:  # noqa: BLE001 — fall back to the heuristic
            logger.warning("Smart Turn inference failed (%s); falling back", exc)
            self.failed = True
            return None
        self.last_score = score
        logger.debug(
            "Smart Turn score %.4f (%.1f ms, %.1f s audio)",
            score,
            self.last_inference_ms,
            len(pcm) / (self.sample_rate * 2),
        )
        return score
