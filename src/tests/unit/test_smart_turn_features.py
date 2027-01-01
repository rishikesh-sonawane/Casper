"""Unit tests for the vendored Whisper log-mel features (Smart Turn v3)."""

from __future__ import annotations

import numpy as np

from src.l2_speech.smart_turn_features import compute_whisper_log_mel_features


def _sine(seconds: float, freq: float = 220.0) -> np.ndarray:
    t = np.arange(int(16000 * seconds)) / 16000.0
    return (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_output_shape_and_dtype():
    feats = compute_whisper_log_mel_features(_sine(1.0))
    assert feats.shape == (80, 800)
    assert feats.dtype == np.float32
    assert np.isfinite(feats).all()


def test_features_are_deterministic_and_bounded():
    audio = _sine(2.0)
    first = compute_whisper_log_mel_features(audio)
    second = compute_whisper_log_mel_features(audio)
    np.testing.assert_array_equal(first, second)
    # Whisper normalisation keeps values roughly in [-1, 2].
    assert first.min() >= -1.0
    assert first.max() <= 2.0


def test_silence_is_finite():
    feats = compute_whisper_log_mel_features(np.zeros(16000, dtype=np.float32))
    assert feats.shape == (80, 800)
    assert np.isfinite(feats).all()


def test_long_audio_keeps_the_leading_window():
    audio = _sine(10.0)
    feats = compute_whisper_log_mel_features(audio)
    trimmed = compute_whisper_log_mel_features(audio[: 16000 * 8])
    np.testing.assert_array_equal(feats, trimmed)


def test_rejects_multi_dimensional_input():
    import pytest

    with pytest.raises(ValueError):
        compute_whisper_log_mel_features(np.zeros((2, 1600), dtype=np.float32))
