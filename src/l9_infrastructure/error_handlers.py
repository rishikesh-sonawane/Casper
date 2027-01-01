"""Layer 9 error handlers (INFRA_*)."""

from __future__ import annotations

from src.shared.error_base import InfrastructureError
from src.shared.error_codes import ErrorCodes


class InfraOllamaError(InfrastructureError):
    def __init__(
        self, message: str = "Ollama server offline", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.INFRA_OLLAMA_001, message, trace_id=trace_id)


class InfraDiskError(InfrastructureError):
    def __init__(
        self, message: str = "Disk space insufficient", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.INFRA_DISK_002, message, trace_id=trace_id)


class InfraMemoryError(InfrastructureError):
    def __init__(self, message: str = "Insufficient RAM", *, trace_id: str | None = None) -> None:
        super().__init__(ErrorCodes.INFRA_MEMORY_003, message, trace_id=trace_id)
