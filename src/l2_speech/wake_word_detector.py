"""Layer 2: openWakeWord listener + activation trigger.

Runs a low-CPU sampling loop watching for the custom wake phrase.
openwakeword ships generic built-in models (alexa, hey_jarvis, ...); a custom
"hey casper" model can be dropped in via the ``wake_word.model_path`` config
key (trained offline with openwakeword's trainer). Inference is ONNX-only and
reads the ``hey jarvis`` fallback when the custom model is missing.
"""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Callable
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


VAD_BYTES = 512 * 2  # what Silero takes at 16 kHz
_PRE_ROLL = 10  # frames (0.3 s) kept from before the voice starts
_END_QUIET = 12  # frames (0.4 s) of quiet that end an utterance
_MAX_FRAMES = 160  # 5 s: a wake phrase is at the start, the rest is not needed
_MIN_SPEECH = 5


class SpokenWakeDetector:
    """Hears "Hey Casper" by transcribing short utterances; needs no trained model.

    The VAD waits for a voice, so nothing is transcribed in a quiet room. Words
    that are not the wake phrase are neither logged nor kept.
    """

    def __init__(self, transcribe: Callable[[bytes], str], vad: Any | None = None) -> None:
        self.transcribe = transcribe
        self.vad = vad
        phrases = get_setting("wake_word", "phrases", default=["hey casper"])
        self._phrases = tuple(" ".join(str(p).lower().split()) for p in phrases)
        self._retry_peak = int(get_setting("wake_word", "retry_peak", default=8000))
        self._pending = bytearray()
        self._before: deque[bytes] = deque(maxlen=_PRE_ROLL)
        self._utterance: list[bytes] = []
        self._speech = self._quiet = 0
        self._skip = False
        # The audio of "Hey Casper, what time is it?" when words followed the phrase.
        self.question = b""

    def load_model(self) -> None:
        if self.vad is None:
            from src.l2_speech.vad_engine import VADEngine

            self.vad = VADEngine()
        if not self.vad.loaded:
            self.vad.load_model()

    @property
    def loaded(self) -> bool:
        return self.vad is not None and bool(self.vad.loaded)

    def process_frame(self, pcm: bytes) -> bool:
        """True once an utterance that starts with the wake phrase has ended."""
        assert self.vad is not None
        self._pending.extend(pcm)
        while len(self._pending) >= VAD_BYTES:
            frame = bytes(self._pending[:VAD_BYTES])
            del self._pending[:VAD_BYTES]
            if self._step(frame, self.vad.process_frame(frame) > self.vad.threshold):
                if self.question:
                    self.question += bytes(self._pending)
                    self._pending.clear()
                return True
        return False

    def _step(self, frame: bytes, voiced: bool) -> bool:
        self._quiet = 0 if voiced else self._quiet + 1
        if self._skip:  # the rest of a long stretch of talk
            self._skip = self._quiet < _END_QUIET
            return False
        if not self._utterance:
            if voiced:
                self._utterance = [*self._before, frame]
                self._speech = 1
            self._before.append(frame)
            return False
        self._utterance.append(frame)
        self._speech += voiced
        long = len(self._utterance) >= _MAX_FRAMES
        if self._quiet < _END_QUIET and not long:
            return False
        audio, self._utterance = b"".join(self._utterance), []
        self._before.clear()
        self._skip = long
        if self._speech < _MIN_SPEECH:
            return False
        # The same words can be misheard at one volume and caught at another.
        rest = self._after_phrase(audio)
        if rest is None:
            rest = self._after_phrase(self._levelled(audio))
        if rest is None:
            return False
        self.question = audio if rest else b""
        logger.info("Wake phrase heard")
        return True

    def _after_phrase(self, audio: bytes) -> str | None:
        """What was said after the wake phrase; None if it was not said."""
        said = " ".join(re.findall(r"[a-z']+", self.transcribe(audio).lower()))
        phrase = next((p for p in self._phrases if f"{said} ".startswith(f"{p} ")), None)
        return None if phrase is None else said[len(phrase) :].strip()

    def _levelled(self, audio: bytes) -> bytes:
        import numpy as np

        pcm = np.frombuffer(audio, dtype="<i2").astype(float)
        gain = min(self._retry_peak / max(float(np.abs(pcm).max()), 1.0), 20.0)
        return np.clip(pcm * gain, -32768, 32767).astype("<i2").tobytes()
