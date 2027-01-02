"""Per-connection streaming voice session (B2 endpointing, B3 partials).

Feeds incoming PCM to the streaming STT, exposes partial transcripts,
and detects end-of-speech. With `turn_detector.provider: smart_turn` the
pause is scored by the Smart Turn v3.2 model; otherwise the Silero VAD
silence heuristic (D4) ends the turn.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from src.l2_speech import backup_stt
from src.l2_speech.smart_turn_detector import shared_detector
from src.l2_speech.vad_engine import FRAME_SAMPLES
from src.shared.data_structures import STTResult
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger = get_logger("casper.l2.session")

FRAME_MS = FRAME_SAMPLES * 1000 // 16000
PRE_SPEECH_BYTES = 16000 * 2  # one second


def is_backchannel(text: str) -> bool:
    """True for "mm-hmm" and the like, or nothing heard: no reason to stop talking."""
    said = " ".join(re.findall(r"[a-z']+", text.lower()))
    if not said:
        return True
    known = get_setting("turn_detector", "backchannels", default=[]) or []
    phrase = "|".join(re.escape(str(p)) for p in known)
    return bool(known) and re.fullmatch(rf"(?:(?:{phrase})(?: |$))+", said) is not None


def drop_wake_phrase(text: str) -> str:
    """ "Hey Casper, what time is it?" -> "what time is it?"; the phrase alone is kept."""
    phrases = get_setting("wake_word", "phrases", default=[]) or []
    spelled = "|".join(r"\W+".join(map(re.escape, str(p).split())) for p in phrases)
    found = re.match(rf"\W*(?:{spelled})\b\W*(?=\w)", text, re.IGNORECASE) if spelled else None
    return text[found.end() :] if found else text


class VoiceSession:
    """Accumulates one spoken turn from PCM chunks."""

    def __init__(
        self,
        pipe: Any,
        *,
        silence_frames: int | None = None,
        min_speech_frames: int | None = None,
        short_utterance_words: int | None = None,
        short_utterance_silence_frames: int | None = None,
        detector: Any | None = None,
        provider: str | None = None,
        vad_stop_ms: int | None = None,
        max_wait_ms: int | None = None,
        short_utterance_max_wait_ms: int | None = None,
        max_audio_s: float | None = None,
        earlier: bytes = b"",
    ) -> None:
        self.pipe = pipe
        self.silence_frames = (
            silence_frames
            if silence_frames is not None
            else int(get_setting("vad", "silence_frames_end", default=30))
        )
        self.min_speech_frames = (
            min_speech_frames
            if min_speech_frames is not None
            else int(get_setting("vad", "min_speech_frames", default=5))
        )
        self.short_utterance_words = (
            short_utterance_words
            if short_utterance_words is not None
            else int(get_setting("vad", "short_utterance_words", default=3))
        )
        self.short_utterance_silence_frames = (
            short_utterance_silence_frames
            if short_utterance_silence_frames is not None
            else int(get_setting("vad", "short_utterance_silence_frames", default=60))
        )
        self.provider = (
            provider
            if provider is not None
            else str(get_setting("turn_detector", "provider", default="heuristic"))
        )
        self.vad_stop_ms = (
            vad_stop_ms
            if vad_stop_ms is not None
            else int(get_setting("turn_detector", "vad_stop_ms", default=250))
        )
        self.max_wait_ms = (
            max_wait_ms
            if max_wait_ms is not None
            else int(get_setting("turn_detector", "max_wait_ms", default=3000))
        )
        self.short_utterance_max_wait_ms = (
            short_utterance_max_wait_ms
            if short_utterance_max_wait_ms is not None
            else int(get_setting("turn_detector", "short_utterance_max_wait_ms", default=4000))
        )
        self.detector = detector
        if self.detector is None and self.provider == "smart_turn":
            self.detector = shared_detector()
        self._smart_turn_active: bool | None = None
        self._started = False
        self._speech_frames = 0
        self._quiet_frames = 0
        self._finalized = False
        self._pause_evaluated = False
        self._incomplete_since: float | None = None
        self._turn_audio = bytearray(earlier)
        # Everything heard this turn; starts with the first half of a question
        # the user paused in, so the whole question is transcribed in one piece.
        self.audio = bytearray(earlier)
        self._resumed = bool(earlier)
        self.max_audio_s = (
            max_audio_s
            if max_audio_s is not None
            else float(get_setting("turn_detector", "max_audio_s", default=8))
        )
        self._turn_bytes = int(self.max_audio_s * 16000 * 2)
        self.last_finalize_reason = ""
        self._last_partial = ""
        self.last_sent_partial = ""

    async def add_pcm_async(self, pcm: bytes) -> tuple[str, STTResult | None]:
        """Run :meth:`add_pcm` off the event loop (STT + ONNX inference)."""
        return await asyncio.to_thread(self.add_pcm, pcm)

    def add_pcm(self, pcm: bytes) -> tuple[str, STTResult | None]:
        """Feed a PCM chunk; return ``(partial_text, final_result_or_None)``."""
        if self._finalized:
            return "", None
        if not self._started:
            self.pipe.load_models()
            self.pipe.stt.begin()
            if self.audio:
                self._last_partial = self.pipe.stt.add_audio(bytes(self.audio))
            self._started = True
        if self._smart_turn_active is None:
            self._smart_turn_active = (
                self.provider == "smart_turn"
                and self.detector is not None
                and self.detector.load_model()
            )

        self.audio.extend(pcm)
        self._turn_audio.extend(pcm)
        if len(self._turn_audio) > self._turn_bytes:
            del self._turn_audio[: len(self._turn_audio) - self._turn_bytes]

        partial = self.pipe.stt.add_audio(pcm)
        self._last_partial = drop_wake_phrase(partial) or self._last_partial

        # VAD works on fixed 512-sample frames (32ms @ 16kHz).
        frame_bytes = FRAME_SAMPLES * 2
        threshold = float(getattr(self.pipe.vad, "threshold", 0.5))
        for offset in range(0, len(pcm) - frame_bytes + 1, frame_bytes):
            frame = pcm[offset : offset + frame_bytes]
            if self.pipe.vad.process_frame(frame) > threshold:
                self._speech_frames += 1
                self._quiet_frames = 0
                self._pause_evaluated = False
                self._incomplete_since = None
            else:
                self._quiet_frames += 1

        # An open mic in a quiet room must not pile up hours of silence.
        if self._speech_frames < self.min_speech_frames and not self._resumed:
            del self.audio[:-PRE_SPEECH_BYTES]

        if self._smart_turn_active:
            return self._last_partial, self._smart_turn_result()
        return self._last_partial, self._heuristic_result()

    def _heuristic_result(self) -> STTResult | None:
        required_silence = self.silence_frames
        if len(self._last_partial.split()) < self.short_utterance_words:
            required_silence = max(required_silence, self.short_utterance_silence_frames)
        if self._speech_frames >= self.min_speech_frames and self._quiet_frames >= required_silence:
            return self.finish("heuristic")
        return None

    def _smart_turn_result(self) -> STTResult | None:
        if self._speech_frames < self.min_speech_frames or self.detector is None:
            return None
        if self._quiet_frames * FRAME_MS < self.vad_stop_ms:
            return None

        wait_ms = self.max_wait_ms
        if len(self._last_partial.split()) < self.short_utterance_words:
            wait_ms = max(wait_ms, self.short_utterance_max_wait_ms)

        if not self._pause_evaluated:
            score = self.detector.predict(bytes(self._turn_audio))
            if score is None:
                self._smart_turn_active = False
                logger.warning("Smart Turn unavailable mid-turn; using the heuristic")
                return self._heuristic_result()
            self._pause_evaluated = True
            if score >= float(getattr(self.detector, "threshold", 0.5)):
                return self.finish("smart_turn_complete")
            self._incomplete_since = time.monotonic()
            return None

        if self._incomplete_since is None:
            return None
        waited_ms = (time.monotonic() - self._incomplete_since) * 1000
        if waited_ms >= wait_ms:
            logger.info("Smart Turn kept saying incomplete; max wait %.0f ms reached", waited_ms)
            return self.finish("max_wait")
        return None

    def finish(self, reason: str = "client") -> STTResult:
        """Force-finalize the turn (client said ``final`` or a detector ended it)."""
        if self._finalized:
            return STTResult(text="", confidence=0.0, is_final=True)
        self._finalized = True
        self.last_finalize_reason = reason
        result: STTResult = self.pipe.stt.end(final=True)
        text = result.text
        if not text.strip() and self._speech_frames >= self.min_speech_frames:
            text = backup_stt.transcribe(bytes(self.audio))
        result.text = drop_wake_phrase(backup_stt.fix_spelling(text))
        logger.info("STT finalized (%s, %d chars): %s", reason, len(result.text), result.text[:120])
        return result

    def cancel(self) -> None:
        """Discard an in-flight turn (barge-in / disconnect)."""
        self._finalized = True
        self._last_partial = ""
        self._turn_audio.clear()
        self._pause_evaluated = False
        self._incomplete_since = None
