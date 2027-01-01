"""Layer 1: Real-time waveform spectrum display data.

Produces amplitude/frequency samples for the Open WebUI waveform widget
from incoming PCM buffers.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def compute_waveform(
    pcm_samples: np.ndarray, window_ms: int = 50, sample_rate: int = 16000
) -> dict[str, Any]:
    """Downsample a PCM buffer into envelope points for display."""
    window_size = max(1, int(sample_rate * window_ms / 1000))
    n_windows = max(1, len(pcm_samples) // window_size)
    envelope = [
        float(np.sqrt(np.mean(pcm_samples[i * window_size : (i + 1) * window_size] ** 2)) or 0.0)
        for i in range(n_windows)
    ]
    return {"envelope": envelope, "sample_rate": sample_rate}


def normalize_amplitude(amplitude: float) -> float:
    """Map a raw amplitude to a 0-1 normalized value."""
    return min(1.0, max(0.0, math.log10(1.0 + amplitude) / math.log10(1.0 + 32768.0)))
