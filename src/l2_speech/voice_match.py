"""Is this the user's voice? Used so a TV or another person does not stop a reply."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, project_path

logger: logging.Logger = get_logger("casper.l2.voice_match")

_extractor: Any = None


def _path(key: str, default: str) -> Path:
    return project_path(str(get_setting("voice_match", key, default=default)))


def _model() -> Path:
    return _path("model", "models/speaker/wespeaker_en_voxceleb_resnet34_LM.onnx")


def profile_path() -> Path:
    return _path("profile", "data/voice_profile.npy")


def enrolled() -> bool:
    return profile_path().is_file() and _model().is_file()


def voiced(pcm: bytes) -> Any:
    """The samples of 16 kHz int16 ``pcm`` that are not quiet, as floats."""
    import numpy as np

    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    frames = audio[: len(audio) // 480 * 480].reshape(-1, 480)
    if not len(frames):
        return audio[:0]
    level = np.sqrt((frames**2).mean(axis=1))
    return frames[level > max(float(level.max()) * 0.08, 1e-4)].ravel()


def embed(audio: Any) -> Any:
    """A unit vector describing the speaker of 16 kHz float ``audio``."""
    global _extractor
    import numpy as np
    import sherpa_onnx

    if _extractor is None:
        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(_model()), num_threads=1)
        _extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
    stream = _extractor.create_stream()
    stream.accept_waveform(16000, audio)
    stream.input_finished()
    vector = np.array(_extractor.compute(stream))
    return vector / np.linalg.norm(vector)


def someone_else(pcm: bytes) -> bool | None:
    """Whether this is clearly not the enrolled voice; None when it cannot tell."""
    if not enrolled():
        return None
    try:
        import numpy as np

        audio = voiced(pcm)
        if len(audio) < 16000 * float(get_setting("voice_match", "min_speech_s", default=0.7)):
            logger.info("Voice not judged: %.1f s of speech", len(audio) / 16000)
            return None
        score = float(np.load(profile_path()) @ embed(audio))
        logger.info("Voice match %.2f over %.1f s", score, len(audio) / 16000)
        return score < float(get_setting("voice_match", "threshold", default=0.3))
    except Exception as exc:  # noqa: BLE001 — when in doubt the user may interrupt
        logger.warning("Voice match unavailable: %s", exc)
        return None
