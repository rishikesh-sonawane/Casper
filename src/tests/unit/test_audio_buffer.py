"""Unit tests for the circular audio buffer (L2)."""

from __future__ import annotations

import numpy as np

from src.l2_speech.audio_buffer import AudioBuffer


def _pcm(*samples: int) -> bytes:
    return np.array(samples, dtype=np.int16).tobytes()


class TestAudioBuffer:
    def test_push_and_drain_roundtrip(self):
        buf = AudioBuffer(maxlen=8)
        buf.push(_pcm(1, 2, 3))
        buf.push(_pcm(4, 5))
        out = buf.drain().tolist()
        assert out == [1, 2, 3, 4, 5]
        assert buf.size == 0

    def test_drain_empty_returns_empty(self):
        buf = AudioBuffer(maxlen=8)
        assert buf.drain().size == 0

    def test_evicts_oldest_when_full(self):
        buf = AudioBuffer(maxlen=8)
        buf.push(_pcm(*range(1, 9)))
        buf.push(_pcm(9, 10))
        assert buf.drain().tolist() == [3, 4, 5, 6, 7, 8, 9, 10]

    def test_wraparound_multiple_chunks(self):
        buf = AudioBuffer(maxlen=8)
        buf.push(_pcm(1, 2, 3, 4, 5, 6))  # pos=6
        buf.push(_pcm(7, 8, 9))  # wraps to pos=1, evicts 1
        out = buf.drain().tolist()
        assert out == [2, 3, 4, 5, 6, 7, 8, 9]

    def test_chunk_larger_than_buffer_keeps_tail(self):
        buf = AudioBuffer(maxlen=8)
        buf.push(_pcm(1, 2))
        buf.push(_pcm(*range(10, 20)))  # 10 samples > 8
        assert buf.drain().tolist() == [12, 13, 14, 15, 16, 17, 18, 19]

    def test_size_tracks_count(self):
        buf = AudioBuffer(maxlen=8)
        assert buf.size == 0
        buf.push(_pcm(1, 2, 3))
        assert buf.size == 3
