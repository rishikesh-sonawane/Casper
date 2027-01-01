"""Unit tests for the no-human smoke helpers (T5)."""

from __future__ import annotations

import base64

import pytest

from scripts.smoke import summarize, verify


def _audio_frame(size: int = 3200) -> dict[str, object]:
    return {
        "type": "agent_audio",
        "pcm": base64.b64encode(b"\x00" * size).decode("ascii"),
        "sample_rate": 24000,
    }


def test_summarize_extracts_final_transcript_and_audio_bytes():
    frames: list[dict[str, object]] = [
        {"type": "agent_text", "text": "Partial", "is_final": False},
        {"type": "agent_text", "text": "weather is sunny", "is_final": True},
        _audio_frame(3200),
        _audio_frame(1600),
    ]
    transcript, audio_bytes = summarize(frames)
    assert transcript == "weather is sunny"
    assert audio_bytes == 4800


def test_verify_accepts_good_run():
    verify("weather is sunny", 4800, 1200.0, 5000)


def test_verify_rejects_missing_transcript():
    with pytest.raises(AssertionError, match="transcript"):
        verify("", 4800, 1200.0, 5000)


def test_verify_rejects_too_little_audio():
    with pytest.raises(AssertionError, match="PCM bytes"):
        verify("hello", 100, 1200.0, 5000)


def test_verify_rejects_missing_or_over_budget_first_audio():
    with pytest.raises(AssertionError, match="agent_audio"):
        verify("hello", 4800, None, 5000)
    with pytest.raises(AssertionError, match="budget"):
        verify("hello", 4800, 6000.0, 5000)
