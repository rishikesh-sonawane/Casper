"""Local Whisper, asked only when the main transcriber heard speech but wrote nothing."""

from __future__ import annotations

import logging
import re
from typing import Any

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l2.backup_stt")

_model: Any = None


def _load() -> Any:
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        name = str(get_setting("stt", "backup_model", default="base"))
        # Never downloads: the weights are fetched by hand.
        _model = WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True)
    return _model


def transcribe(pcm: bytes) -> str:
    """The words in 16 kHz int16 ``pcm``, or "" when off, unavailable or unsure."""
    if not get_setting("stt", "backup_model", default="base"):
        return ""
    try:
        import numpy as np

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        segments, _ = _load().transcribe(
            audio, language="en", beam_size=1, condition_on_previous_text=False, vad_filter=True
        )
        # Whisper invents words for noise ("Thank you."): keep only sure ones.
        return " ".join(
            s.text.strip() for s in segments if s.no_speech_prob < 0.5 and s.avg_logprob > -1.0
        )
    except Exception as exc:  # noqa: BLE001 — a missing backup must not end the turn
        logger.warning("Backup transcriber unavailable: %s", exc)
        return ""


def fix_spelling(text: str) -> str:
    """Apply ``stt.spellings``: the right word to the ways it gets written."""
    spellings = get_setting("stt", "spellings", default={}) or {}
    for right, wrong in spellings.items():
        spelled = "|".join(re.escape(str(w)) for w in wrong)
        pattern = rf"\b(?:{spelled})\b"
        text = re.sub(pattern, str(right), text, flags=re.IGNORECASE)
    return text
