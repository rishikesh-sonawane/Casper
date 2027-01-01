# Casper Error Codes

**Format**: `LAYER_COMPONENT_CODE` — sourced from `config/error_codes.json` and `src/shared/error_codes.py`.

## Layer 1: Frontend

| Code | Message | Severity |
|------|---------|----------|
| `FRONTEND_WEBRTC_001` | WebRTC connection failed | ERROR |
| `FRONTEND_WEBSOCKET_002` | WebSocket connection lost | ERROR |
| `FRONTEND_BAD_FRAME_003` | Malformed or unknown WebSocket frame | ERROR |
| `FRONTEND_FRAME_FAILED_004` | Server failed to process WebSocket frame | ERROR |

## Layer 2: Speech Processing

| Code | Message | Severity |
|------|---------|----------|
| `STT_CONFIDENCE_LOW_001` | STT confidence below threshold | WARNING |
| `STT_TIMEOUT_002` | STT inference timeout | ERROR |
| `STT_NO_SPEECH_003` | No speech detected | WARNING |
| `VAD_PROCESSING_004` | VAD processing error | ERROR |
| `WAKE_MODEL_MISSING_005` | No wake-word model could be loaded | ERROR |

## Layer 3: NLP/NLU

| Code | Message | Severity |
|------|---------|----------|
| `INTENT_AMBIGUOUS_001` | Ambiguous intent (confidence < 0.7) | WARNING |
| `ENTITY_EXTRACTION_002` | Entity extraction failed | ERROR |

## Layer 4: Smart Router

| Code | Message | Severity |
|------|---------|----------|
| `ROUTER_PATTERN_MATCH_001` | Pattern match failed | WARNING |
| `ROUTER_EXECUTION_002` | Direct execution failed | ERROR |

## Layer 5: Orchestration

| Code | Message | Severity |
|------|---------|----------|
| `ORCH_STATE_INVALID_001` | Invalid state transition | ERROR |
| `ORCH_TIMEOUT_002` | Orchestration timeout | ERROR |
| `ORCH_MODEL_LOAD_003` | Failed to load LLM model | ERROR |

## Layer 6: Agents

| Code | Message | Severity |
|------|---------|----------|
| `AGENT_CODE_001` | Code generation failed | ERROR |
| `AGENT_CODE_002` | Execution timeout | ERROR |
| `AGENT_RESEARCH_003` | Web search failed | ERROR |
| `AGENT_BROWSER_004` | Browser automation failed | ERROR |

## Layer 7: Memory

| Code | Message | Severity |
|------|---------|----------|
| `MEMORY_CHROMA_001` | ChromaDB connection error | ERROR |
| `MEMORY_SQLITE_002` | Database query failed | ERROR |

## Layer 8: Output

| Code | Message | Severity |
|------|---------|----------|
| `TTS_GENERATION_001` | TTS synthesis failed | ERROR |
| `TTS_PLAYBACK_002` | Audio playback failed | ERROR |

## Layer 9: Infrastructure

| Code | Message | Severity |
|------|---------|----------|
| `INFRA_OLLAMA_001` | Ollama server offline | ERROR |
| `INFRA_DISK_002` | Disk space insufficient | ERROR |
| `INFRA_MEMORY_003` | Insufficient RAM | CRITICAL |

## Adding a new error code

1. Add it to `config/error_codes.json` (single source of truth).
2. Add a constant to `src/shared/error_codes.py` (`ErrorCodes`).
3. Add an exception subclass to the relevant layer's `error_handlers.py`.
4. Add a row to this document.

The base class hierarchy (`src/shared/error_base.py`) maps every code to its
layer exception type. `CasperException` carries `code` and optional `trace_id`.