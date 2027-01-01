"""Latency, memory, and performance telemetry.

Provides lightweight metrics capture for the latency budgets defined in
``config/settings.yaml`` (end-to-end target 5000ms).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MetricsCollector:
    """Collects per-layer latency + memory samples."""

    samples: list[dict[str, Any]] = field(default_factory=list)

    def record(self, layer: str, action: str, latency_ms: float, memory_mb: float) -> None:
        self.samples.append(
            {"layer": layer, "action": action, "latency_ms": latency_ms, "memory_mb": memory_mb}
        )

    def summary(self) -> dict[str, float]:
        if not self.samples:
            return {}
        latencies = [s["latency_ms"] for s in self.samples]
        return {
            "count": len(self.samples),
            "min_ms": min(latencies),
            "max_ms": max(latencies),
            "avg_ms": sum(latencies) / len(latencies),
        }

    def reset(self) -> None:
        self.samples.clear()


_collector = MetricsCollector()


def get_collector() -> MetricsCollector:
    return _collector


@contextmanager
def timed(layer: str, action: str) -> Iterator[MetricsCollector]:
    """Time a block and record latency (ms) for the active collector."""
    start = time.perf_counter()
    try:
        yield _collector
    finally:
        _collector.record(layer, action, (time.perf_counter() - start) * 1000.0, 0.0)
