"""Layer 5 error handlers (ORCH_*)."""

from __future__ import annotations

from src.shared.error_base import OrchestrationError
from src.shared.error_codes import ErrorCodes


class OrchestrationStateError(OrchestrationError):
    def __init__(
        self, message: str = "Invalid state transition", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.ORCH_STATE_INVALID_001, message, trace_id=trace_id)


class OrchestrationTimeoutError(OrchestrationError):
    def __init__(
        self, message: str = "Orchestration timeout", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.ORCH_TIMEOUT_002, message, trace_id=trace_id)


class OrchestrationModelLoadError(OrchestrationError):
    def __init__(
        self, message: str = "Failed to load LLM model", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.ORCH_MODEL_LOAD_003, message, trace_id=trace_id)
