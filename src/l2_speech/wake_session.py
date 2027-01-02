"""Always-on wake-word session (B1).

Consumes browser-streamed 16kHz PCM in 1280-sample (80ms) frames and runs
the openWakeWord detector. Uses built-in placeholder models until a custom
'hey casper' model is dropped in via ``wake_word.model_path`` (E4).
"""

from __future__ import annotations

from typing import Any

from src.shared.logging_config import get_logger

logger = get_logger("casper.l2.wake_session")

FRAME_SAMPLES = 1280  # openWakeWord expects 80ms @ 16kHz


class WakeSession:
    """One always-on listener, fed by PCM frames from the browser."""

    def __init__(self, detector: Any | None = None) -> None:
        if detector is None:
            from src.l2_speech.wake_word_detector import WakeWordDetector

            detector = WakeWordDetector()
        self.detector = detector
        self._buffer = bytearray()
        self._triggered = False
        # What was asked in the same breath as the wake phrase, if anything.
        self.question = b""

    @property
    def triggered(self) -> bool:
        return self._triggered

    def prepare(self) -> bool:
        """Load the detector if needed; False means no wake word can be heard."""
        if not getattr(self.detector, "loaded", False):
            try:
                self.detector.load_model()
            except Exception as exc:  # noqa: BLE001 — detector must not kill the loop
                logger.warning("Wake word model load failed: %s", exc)
        return bool(getattr(self.detector, "loaded", False))

    def add_pcm(self, pcm: bytes) -> bool:
        """Return True once when the wake phrase is detected (then latches)."""
        if self._triggered:
            return False
        self.prepare()
        self._buffer.extend(pcm)
        frame_bytes = FRAME_SAMPLES * 2
        triggered = False
        while len(self._buffer) >= frame_bytes:
            frame = bytes(self._buffer[:frame_bytes])
            del self._buffer[:frame_bytes]
            try:
                if self.detector.process_frame(frame):
                    triggered = True
                    break
            except Exception as exc:  # noqa: BLE001 — detector must not kill the loop
                logger.warning("Wake word inference failed: %s", exc)
        if triggered:
            self._triggered = True
            self.question = getattr(self.detector, "question", b"")
            if self.question:
                self.question += bytes(self._buffer)
            self._buffer.clear()
            logger.info("Wake word detected")
        return triggered

    def reset(self) -> None:
        """Re-arm after a successful wake (caller then starts a voice turn)."""
        self._triggered = False
        self._buffer.clear()
