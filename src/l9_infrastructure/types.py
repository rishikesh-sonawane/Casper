"""Layer 9: Infrastructure types."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SystemHealth:
    status: str
    services: dict[str, str]
    memory_mb: int
    cpu_percent: float


@dataclass
class ModelStatus:
    name: str
    loaded: bool
    ram_mb: int
