"""Cross-layer data structures: TypedDict, dataclass, and Enum definitions.

Every layer imports its data types from this module (or a layer-local
``types.py`` that re-exports from here) to keep the 9-layer architecture
decoupled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from operator import add
from typing import Annotated, Any, TypedDict


class CommandRoute(str, Enum):
    DIRECT_EXEC = "DIRECT_EXEC"
    SUPERVISOR = "SUPERVISOR"


class RouterDecision(str, Enum):
    DIRECT = "direct"
    SUPERVISOR = "supervisor"


class AudioChunk(TypedDict):
    timestamp_ms: int
    pcm_bytes: bytes
    sample_rate: int


class MessageType(str, Enum):
    USER_TEXT = "user_text"
    USER_AUDIO = "user_audio"
    AGENT_TEXT = "agent_text"
    AGENT_AUDIO = "agent_audio"
    STATUS = "status"
    ERROR = "error"


@dataclass
class STTResult:
    text: str
    confidence: float
    is_final: bool = False


@dataclass
class VADEvent:
    is_speech: bool
    timestamp_ms: int


class IntentResult(TypedDict):
    intent: str
    confidence: float
    entities: list[str]
    raw_text: str


class RouterResult(TypedDict):
    route: RouterDecision
    pattern: str | None
    confidence: float


class CodingArtifact(TypedDict):
    name: str
    url: str
    task: str
    created_at: str
    success: bool
    output_preview: str


class ResearchSource(TypedDict):
    title: str
    url: str
    confidence: float


class CasperState(TypedDict, total=False):
    messages: Annotated[list[str], add]
    current_intent: str | None
    selected_agent: str | None
    execution_trace: list[ExecutionTrace]
    final_output: str | None
    sources: list[ResearchSource]
    artifact: CodingArtifact | None
    research_alternate: bool
    research_refinement: str | None
    error: str | None
    retrieved_context: str | None


class ExecutionTrace(TypedDict):
    layer: str
    action: str
    status: str
    latency_ms: int
    error_code: str | None


@dataclass
class UserProfile:
    name: str = ""
    preferences: dict[str, Any] = field(default_factory=dict)
    learned_patterns: list[str] = field(default_factory=list)


class VectorSearchResult(TypedDict):
    document: str
    distance: float
    metadata: dict[str, Any]
