"""Fixture integrity tests — audio must be valid, deterministic and self-contained."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

FIXTURES = Path(__file__).parent.parent / "fixtures" / "audio"


def _read(name: str) -> tuple[int, int, float, list[int]]:
    with wave.open(str(FIXTURES / name), "rb") as wav:
        rate, channels, frames = wav.getframerate(), wav.getnchannels(), wav.getnframes()
        data = wav.readframes(frames)
    samples = struct.unpack(f"<{len(data) // 2}h", data)
    return rate, channels, frames / rate, list(samples)


def test_voice_fixtures_are_16k_mono_and_non_silent():
    for name in ("speech.wav", "mm_hmm.wav", "wake_phrase.wav", "wait_no.wav"):
        rate, channels, duration, samples = _read(name)
        assert rate == 16000
        assert channels == 1
        assert 0.3 < duration < 4.0
        rms = math.sqrt(sum(s * s for s in samples) / len(samples))
        assert rms > 100, f"{name} is silent"


def test_silence_fixture_is_truly_silent():
    rate, channels, _, samples = _read("silence.wav")
    assert (rate, channels) == (16000, 1)
    assert all(sample == 0 for sample in samples)


def test_tone_fixture_is_48k_for_resampler_checks():
    rate, channels, duration, samples = _read("tone_48k.wav")
    assert (rate, channels) == (48000, 1)
    assert 0.4 < duration < 0.6
    assert any(abs(s) > 1000 for s in samples)
