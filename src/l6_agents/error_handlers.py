"""Layer 6 error handlers (AGENT_*)."""

from __future__ import annotations

from src.shared.error_base import AgentError
from src.shared.error_codes import ErrorCodes


class AgentCodeGenerationError(AgentError):
    def __init__(
        self, message: str = "Code generation failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.AGENT_CODE_001, message, trace_id=trace_id)


class AgentExecutionTimeoutError(AgentError):
    def __init__(self, message: str = "Execution timeout", *, trace_id: str | None = None) -> None:
        super().__init__(ErrorCodes.AGENT_CODE_002, message, trace_id=trace_id)


class AgentResearchError(AgentError):
    def __init__(self, message: str = "Web search failed", *, trace_id: str | None = None) -> None:
        super().__init__(ErrorCodes.AGENT_RESEARCH_003, message, trace_id=trace_id)


class AgentBrowserError(AgentError):
    def __init__(
        self, message: str = "Browser automation failed", *, trace_id: str | None = None
    ) -> None:
        super().__init__(ErrorCodes.AGENT_BROWSER_004, message, trace_id=trace_id)
