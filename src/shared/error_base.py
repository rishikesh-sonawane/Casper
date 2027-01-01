"""CasperException base class + hierarchy.

Every layer's ``error_handlers.py`` defines subclasses of these bases so that
catch blocks can key off the hierarchical error codes.
"""

from __future__ import annotations


class CasperException(Exception):
    """Base class for all Casper errors."""

    layer: str = "UNKNOWN"

    def __init__(self, code: str, message: str, *, trace_id: str | None = None) -> None:
        self.code = code
        self.trace_id = trace_id
        super().__init__(f"[{code}] {message}")


class SpeechError(CasperException):
    layer = "L2_SPEECH"


class NLUError(CasperException):
    layer = "L3_NLU"


class RouterError(CasperException):
    layer = "L4_ROUTER"


class OrchestrationError(CasperException):
    layer = "L5_ORCHESTRATION"


class AgentError(CasperException):
    layer = "L6_AGENTS"


class MemoryError(CasperException):
    layer = "L7_MEMORY"


class OutputError(CasperException):
    layer = "L8_OUTPUT"


class InfrastructureError(CasperException):
    layer = "L9_INFRASTRUCTURE"
