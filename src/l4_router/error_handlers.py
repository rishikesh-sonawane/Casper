"""Layer 4 error handlers (ROUTER_*)."""

from __future__ import annotations

from src.shared.error_base import RouterError
from src.shared.error_codes import ErrorCodes


class RouterPatternMatchError(RouterError):
    def __init__(
        self, message: str = "Pattern match failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.ROUTER_PATTERN_MATCH_001, message, trace_id=trace_id)


class RouterExecutionError(RouterError):
    def __init__(
        self, message: str = "Direct execution failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.ROUTER_EXECUTION_002, message, trace_id=trace_id)
