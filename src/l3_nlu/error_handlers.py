"""Layer 3 error handlers (INTENT_*, ENTITY_*)."""

from __future__ import annotations

from src.shared.error_base import NLUError
from src.shared.error_codes import ErrorCodes


class IntentAmbiguousError(NLUError):
    def __init__(
        self, message: str = "Ambiguous intent (confidence < 0.7)", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.INTENT_AMBIGUOUS_001, message, trace_id=trace_id)


class EntityExtractionError(NLUError):
    def __init__(
        self, message: str = "Entity extraction failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.ENTITY_EXTRACTION_002, message, trace_id=trace_id)
