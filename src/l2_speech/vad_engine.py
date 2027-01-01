"""Layer 2: Silero VAD (Voice Activity Detection) + barge-in support.

Silero VAD operates on 512-sample frames (32 ms @ 16 kHz). ``process_frame``
returns the speech probability for one frame; ``process`` returns a
convenience ``VADEvent`` for callers that want the boolean gate.
"""

from __future__ import annotations

import logging

from src.shared.data_structures import VADEvent
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l2.vad")

FRAME_SAMPLES = 512


class VADEngine:
    """Silero VAD noise gate with barge-in detection."""

    def __init__(self, threshold: float | None = None, sample_rate: int | None = None) -> None:
        self.threshold = (
            threshold
            if threshold is not None
            else float(get_setting("vad", "threshold", default=0.5))
        )
        self.sample_rate = sample_rate or int(get_setting("audio", "sample_rate", default=16000))
        self._model = None

    def load_model(self) -> None:
        try:
            from silero_vad import load_silero_vad

            self._model = load_silero_vad()
            logger.info("Silero VAD loaded")
        except ImportError as exc:
            logger.warning("silero-vad not installed: %s", exc)

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def process_frame(self, pcm: bytes) -> float:
        """Return speech probability (0.0–1.0) for a 512-sample PCM frame."""
        if self._model is None:
            return 0.0
        import numpy as np
        import torch

        audio = torch.from_numpy(np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0)
        try:
            prob = self._model(audio, self.sample_rate)
            return float(prob.item())
        except Exception as exc:  # noqa: BLE001
            logger.warning("VAD inference failed: %s", exc)
            return 0.0

    def process(self, pcm: bytes) -> VADEvent:
        """Convenience gate: True when the frame is above threshold."""
        prob = self.process_frame(pcm)
        return VADEvent(is_speech=prob > self.threshold, timestamp_ms=0)
