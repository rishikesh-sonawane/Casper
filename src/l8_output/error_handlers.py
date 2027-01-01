"""Layer 8 error handlers (TTS_*)."""

from __future__ import annotations

from src.shared.error_base import OutputError
from src.shared.error_codes import ErrorCodes


class TTSGenerationError(OutputError):
    def __init__(
        self, message: str = "TTS synthesis failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.TTS_GENERATION_001, message, trace_id=trace_id)


class TTSPlaybackError(OutputError):
    def __init__(
        self, message: str = "Audio playback failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.TTS_PLAYBACK_002, message, trace_id=trace_id)
