"""Layer 2: End-of-turn detector (E5).

Heuristic default: silence after sustained speech ends the turn. An optional
learned model path (e.g. SmartTurn ONNX) can be configured later; no model
is downloaded or loaded implicitly, so the runtime stays offline-safe.
"""

from __future__ import annotations

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger = get_logger("casper.l2.turn")


class TurnDetector:
    """Decides when the user has finished speaking."""

    def __init__(
        self,
        model_path: str | None = None,
        *,
        threshold: float | None = None,
        silence_ms: int | None = None,
        min_speech_frames: int = 3,
    ) -> None:
        self.model_path = (
            model_path
            if model_path is not None
            else str(get_setting("turn_detector", "model_path", default="") or "")
        )
        self.threshold = (
            threshold
            if threshold is not None
            else float(get_setting("vad", "threshold", default=0.5))
        )
        self.silence_ms = (
            silence_ms
            if silence_ms is not None
            else int(get_setting("turn_detector", "silence_ms", default=800))
        )
        self.min_speech_frames = min_speech_frames
        self._speech_frames = 0

    def end_of_turn(self, *, speech_prob: float, silence_ms: int) -> bool:
        """True when the user has stopped talking (safe heuristic default)."""
        if speech_prob > self.threshold:
            self._speech_frames += 1
            return False
        if self._speech_frames < self.min_speech_frames:
            return False
        return silence_ms >= self.silence_ms

    def reset(self) -> None:
        self._speech_frames = 0
