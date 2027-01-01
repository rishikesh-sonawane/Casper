"""Layer 2: Circular PCM buffer (16kHz, 16-bit mono)."""

from __future__ import annotations

import numpy as np


class AudioBuffer:
    """A fixed-capacity circular buffer of raw PCM bytes.

    Holds a rolling window of recent audio (default 2s @ 16kHz = 32000
    samples). Used by the wake word path so a command spoken immediately
    after the wake phrase is not lost.
    """

    def __init__(self, maxlen: int = 32000) -> None:
        self._maxlen = maxlen
        self._data = np.zeros(maxlen, dtype=np.int16)
        self._pos = 0
        self._count = 0

    def push(self, pcm: bytes) -> None:
        """Append a raw PCM chunk, evicting the oldest samples."""
        samples = np.frombuffer(pcm, dtype=np.int16)
        n = samples.size
        if n >= self._maxlen:
            self._data = samples[-self._maxlen :].copy()
            self._pos = 0
            self._count = self._maxlen
            return
        end = (self._pos + n) % self._maxlen
        if end > self._pos or n == 0:
            self._data[self._pos : self._pos + n] = samples
        else:
            split = self._maxlen - self._pos
            self._data[self._pos :] = samples[:split]
            self._data[:end] = samples[split:]
        self._pos = end
        self._count = min(self._count + n, self._maxlen)

    def drain(self) -> np.ndarray:
        """Return and clear all buffered samples in chronological order."""
        if self._count == 0:
            return np.zeros(0, dtype=np.int16)
        start = (self._pos - self._count) % self._maxlen
        if start + self._count <= self._maxlen:
            out = self._data[start : start + self._count].copy()
        else:
            out = np.concatenate(
                (self._data[start:], self._data[: start + self._count - self._maxlen])
            )
        self._count = 0
        return out

    @property
    def size(self) -> int:
        return self._count
