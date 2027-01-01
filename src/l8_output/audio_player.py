"""Layer 8: Playback thread + barge-in interrupt handler.

Plays PCM in small chunks so an interrupt (barge-in) stops playback within
~100ms instead of waiting for the whole utterance to finish.
"""

from __future__ import annotations

import logging
import threading

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l8.player")

_CHUNK_SAMPLES = 2400  # 100ms @ 24kHz


class AudioPlayer:
    """Plays PCM chunks through the speakers; supports barge-in."""

    def __init__(self, sample_rate: int | None = None) -> None:
        self.sample_rate = sample_rate or int(
            get_setting("audio", "tts_sample_rate", default=24000)
        )
        self._stop_event = threading.Event()

    def interrupt(self) -> None:
        """Stop current playback immediately (barge-in)."""
        self._stop_event.set()
        logger.info("Playback interrupted")

    def play_blocking(self, pcm: bytes) -> None:
        self._stop_event.clear()
        try:
            import numpy as np
            import sounddevice as sd

            audio = np.frombuffer(pcm, dtype=np.int16)
            for start in range(0, audio.size, _CHUNK_SAMPLES):
                if self._stop_event.is_set():
                    logger.info("Playback stopped for barge-in")
                    return
                chunk = audio[start : start + _CHUNK_SAMPLES]
                sd.play(chunk, samplerate=self.sample_rate, blocking=True)
        except ImportError as exc:
            logger.warning("sounddevice not installed: %s", exc)
        except Exception as exc:  # noqa: BLE001
            logger.error("Playback failed: %s", exc)
