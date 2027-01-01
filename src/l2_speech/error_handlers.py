"""Layer 2 error handlers (STT_*, VAD_*)."""

from __future__ import annotations

from src.shared.error_base import SpeechError
from src.shared.error_codes import ErrorCodes


class STTConfidenceLowError(SpeechError):
    def __init__(
        self, message: str = "STT confidence below threshold", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.STT_CONFIDENCE_LOW_001, message, trace_id=trace_id)


class STTTimeoutError(SpeechError):
    def __init__(
        self, message: str = "STT inference timeout", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.STT_TIMEOUT_002, message, trace_id=trace_id)


class STTNoSpeechError(SpeechError):
    def __init__(self, message: str = "No speech detected", *, trace_id: str | None = None) -> None:
        super().__init__(ErrorCodes.STT_NO_SPEECH_003, message, trace_id=trace_id)


class VADProcessingError(SpeechError):
    def __init__(
        self, message: str = "VAD processing error", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.VAD_PROCESSING_004, message, trace_id=trace_id)
