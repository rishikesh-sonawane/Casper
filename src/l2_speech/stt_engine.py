"""Layer 2: Moonshine v2 Speech-to-Text streaming.

Converts audio chunks into streaming text (character-by-character) with
low latency for live voice interaction. Supports both one-shot
(``transcribe``) and continuous streaming (``begin``/``add_audio``/
``end``) modes.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from src.shared.data_structures import STTResult
from src.shared.logging_config import get_logger
from src.shared.utils import get_env, get_setting

logger: logging.Logger = get_logger("casper.l2.stt")


class STTEngine:
    """Streaming STT based on Moonshine v2 (moonshine-voice)."""

    def __init__(self, sample_rate: int | None = None) -> None:
        self.sample_rate = sample_rate or int(get_setting("audio", "sample_rate", default=16000))
        self.language = get_env("STT_LANGUAGE", "en")
        self._model: Any | None = None
        self._stream: Any | None = None
        self._model_path = None
        self._model_arch = None
        # Moonshine transcription is expensive; partial updates are throttled
        # (~5 Hz) while audio keeps flowing into the stream.
        self.partial_update_interval_s = float(
            get_setting("audio", "stt_partial_interval_s", default=0.2)
        )
        self._last_update = 0.0
        self._last_transcript = ""

    def load_model(self) -> None:
        try:
            from moonshine_voice import Transcriber, get_model_for_language

            self._model_path, self._model_arch = get_model_for_language(self.language)
            self._model = Transcriber(self._model_path, self._model_arch)
            logger.info("Moonshine v2 loaded (language=%s)", self.language)
        except ImportError as exc:
            logger.warning("moonshine-voice not installed: %s", exc)

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
        """One-shot transcription of a full audio chunk (non-streaming)."""
        if self._model is None:
            return STTResult(text="", confidence=0.0, is_final=final)
        import numpy as np

        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        transcript = self._model.transcribe_without_streaming(
            audio.tolist(), sample_rate=self.sample_rate
        )
        text = " ".join(line.text for line in transcript.lines)
        return STTResult(text=text, confidence=1.0, is_final=final)

    def begin(self) -> None:
        """Start a streaming transcription session."""
        self._last_update = 0.0
        self._last_transcript = ""
        if self._stream is not None:
            # Left open by an interrupted turn or a closed page: its audio must
            # not leak into this transcript.
            self._stream.stop()
            self._stream.close()
            self._stream = None
        if self._model is not None:
            self._stream = self._model.create_stream()
            self._stream.start()

    def add_audio(self, pcm: bytes) -> str:
        """Feed a PCM chunk into the active stream; return the partial text."""
        if self._model is None or self._stream is None:
            return ""
        import numpy as np

        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        self._stream.add_audio(audio.tolist(), sample_rate=self.sample_rate)
        now = time.monotonic()
        if self._last_update > 0 and now - self._last_update < self.partial_update_interval_s:
            return self._last_transcript  # audio buffered; skip costly inference
        self._last_update = now
        try:
            transcript = self._stream.update_transcription()
        except Exception as exc:  # noqa: BLE001
            logger.warning("STT stream update failed: %s", exc)
            return self._last_transcript
        self._last_transcript = " ".join(line.text for line in transcript.lines)
        return self._last_transcript

    def end(self, *, final: bool = True) -> STTResult:
        """Stop the stream and return the final transcript."""
        text = ""
        if self._stream is not None:
            # A turn ends soon after the last word; without this much quiet
            # Moonshine drops or mangles it. Silence is added, not waited for.
            tail_s = float(get_setting("audio", "stt_tail_s", default=0.8))
            self._stream.add_audio(
                [0.0] * int(self.sample_rate * tail_s), sample_rate=self.sample_rate
            )
            self._stream.stop()
            try:
                transcript = self._stream.update_transcription()
                text = " ".join(line.text for line in transcript.lines)
            except Exception as exc:  # noqa: BLE001
                logger.warning("STT stream finalize failed: %s", exc)
            self._stream.close()
            self._stream = None
        return STTResult(text=text, confidence=1.0, is_final=final)
