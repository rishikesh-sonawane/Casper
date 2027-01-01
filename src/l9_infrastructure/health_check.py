"""Layer 9: System health status + service diagnostics."""

from __future__ import annotations

import logging

from src.l9_infrastructure.types import SystemHealth
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l9.health")


def check_health() -> SystemHealth:
    """Report status for each backend service."""
    from src.l9_infrastructure.memory_monitor import MemoryMonitor
    from src.l9_infrastructure.ollama_manager import OllamaManager

    ollama = OllamaManager()
    memory = MemoryMonitor().sample()
    return SystemHealth(
        status="healthy",
        services={
            "ollama": "up" if ollama.is_running() else "down",
            "chroma": "up" if _tcp_check("localhost", 8001) else "down",
            "backend": "up" if _tcp_check("localhost", 8000) else "down",
        },
        memory_mb=int(memory["available_mb"]),
        cpu_percent=0.0,
    )


def _tcp_check(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0
