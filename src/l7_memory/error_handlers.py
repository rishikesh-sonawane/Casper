"""Layer 7 error handlers (MEMORY_*)."""

from __future__ import annotations

from src.shared.error_base import MemoryError
from src.shared.error_codes import ErrorCodes


class MemoryChromaError(MemoryError):
    def __init__(
        self, message: str = "ChromaDB connection error", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.MEMORY_CHROMA_001, message, trace_id=trace_id)


class MemorySQLiteError(MemoryError):
    def __init__(
        self, message: str = "Database query failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.MEMORY_SQLITE_002, message, trace_id=trace_id)
