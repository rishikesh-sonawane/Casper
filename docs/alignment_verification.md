# Casper Architecture - Alignment Verification

**Date**: 2026-08-18  
**Verification Scope**: HLD ↔ LLD ↔ Directory Structure ↔ Open Source Bill of Materials

---

## ✅ Alignment Matrix

### LAYER 1: Frontend & User Interfaces

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Open WebUI Server** | 9-layer architecture, L1 | `/src/l1_frontend/webui_server.py` | Layer 1 Frontend | Section 5: Browser Control Interface (Open WebUI) |
| **WebSocket Manager** | Real-time bidirectional | `/src/l1_frontend/websocket_manager.py` | Layer 1 Frontend | Section 3: LiveKit Agents Framework |
| **Audio Stream Protocol** | Audio chunk handling | `/src/l1_frontend/audio_stream.py` | Layer 1 Frontend | Section 1: LiveKit audio coordination |
| **Waveform Visualizer** | Real-time display | `/src/l1_frontend/waveform_visualizer.py` | Layer 1 Frontend | Section 1: Visual audio feedback |

### LAYER 2: Speech Processing (Real-time Voice Shell)

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Wake Word Detector** | openWakeWord activation | `/src/l2_speech/wake_word_detector.py` | Layer 2 Speech | Section 1: openWakeWord engine |
| **VAD Engine** | Silero VAD + barge-in | `/src/l2_speech/vad_engine.py` | Layer 2 Speech | Section 1: Silero VAD (Voice Activity Detection) |
| **STT Engine** | Moonshine v2 STT | `/src/l2_speech/stt_engine.py` | Layer 2 Speech | Section 1: Moonshine v2 speech-to-text |
| **Audio Buffer** | 16kHz PCM circular buffer | `/src/l2_speech/audio_buffer.py` | Layer 2 Speech | Section 1: Audio streaming |
| **LiveKit Handler** | WebRTC coordination | `/src/l2_speech/livekit_handler.py` | Layer 2 Speech | Section 1: LiveKit Agents Framework |
| **Error Handlers** | Layer 2 error codes (STT_CONFIDENCE_LOW_001, VAD_PROCESSING_004) | `/src/l2_speech/error_handlers.py` | Layer 2 Speech | Not explicitly listed |

### LAYER 3: NLP/NLU Processing

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Intent Extractor** | Zero-shot classification | `/src/l3_nlu/intent_extractor.py` | Layer 3 NLU | Section 3: Logic pathways routing |
| **Entity Recognizer** | spaCy NER + pattern matcher | `/src/l3_nlu/entity_recognizer.py` | Layer 3 NLU | Section 3: Workflow routing logic |
| **Context Linker** | ChromaDB semantic search | `/src/l3_nlu/context_linker.py` | Layer 3 NLU | Section 4: ChromaDB context storage |
| **Error Handlers** | Layer 3 error codes (INTENT_AMBIGUOUS_001, ENTITY_EXTRACTION_002) | `/src/l3_nlu/error_handlers.py` | Layer 3 NLU | Not explicitly listed |

### LAYER 4: Smart Router (Ultra-Fast Pre-Filter)

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Router Core** | Regex-based <50ms filter | `/src/l4_router/router.py` | Layer 4 Router | Section 3: Routes commands to right tools |
| **Pattern Matcher** | Command pattern definitions | `/src/l4_router/pattern_matcher.py` | Layer 4 Router | Section 3: Logic pathways |
| **Direct Executor** | AppleScript OS control | `/src/l4_router/direct_executor.py` | Layer 4 Router | Section 3: AppleScript (osascript binary) |
| **Error Handlers** | Layer 4 error codes (ROUTER_PATTERN_MATCH_001, ROUTER_EXECUTION_002) | `/src/l4_router/error_handlers.py` | Layer 4 Router | Not explicitly listed |

### LAYER 5: Orchestration (LangGraph Cognitive Brain)

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Orchestrator** | 11-node LangGraph FSM | `/src/l5_orchestration/orchestrator.py` | Layer 5 Orchestration | Section 3: LangGraph state-machine flowchart |
| **State Manager** | CasperState TypedDict + RLock | `/src/l5_orchestration/state_manager.py` | Layer 5 Orchestration | Section 3: Tracks conversation history |
| **Supervisor Agent** | qwen3:8b (Q4) conversational brain, intent routing | `/src/l5_orchestration/supervisor_agent.py` | Layer 5 Orchestration | Section 2: Qwen3-8B conversational model |
| **Model Manager** | Ollama lifecycle + swap strategy | `/src/l5_orchestration/model_manager.py` | Layer 5 Orchestration | Section 2: Ollama model management |
| **FSM Nodes** | 11 workflow nodes | `/src/l5_orchestration/fsm_nodes.py` | Layer 5 Orchestration | Section 3: LangGraph workflow |
| **FSM Edges** | Conditional routing logic | `/src/l5_orchestration/fsm_edges.py` | Layer 5 Orchestration | Section 3: LangGraph connections |
| **Error Handlers** | Layer 5 error codes (ORCH_STATE_INVALID_001, ORCH_TIMEOUT_002, ORCH_MODEL_LOAD_003) | `/src/l5_orchestration/error_handlers.py` | Layer 5 Orchestration | Not explicitly listed |

### LAYER 6: Specialist Agents (Worker Nodes)

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Base Agent** | Abstract agent interface | `/src/l6_agents/base_agent.py` | Layer 6 Agents | Section 3: Agent orchestration base |
| **Coding Agent** | Qwen 2.5-Coder-7B + self-correction (≤3x) | `/src/l6_agents/coding_agent/` | Layer 6 Agents | Section 2: Qwen 2.5 Coder 7B specialist |
| **Code Generator** | Code generation logic | `/src/l6_agents/coding_agent/code_generator.py` | Layer 6 Agents | Section 2: Qwen writes software syntax |
| **Sandbox Executor** | Isolated subprocess (RLIMIT_AS/CPU, killpg) | `/src/l6_agents/coding_agent/executor.py` | Layer 6 Agents | Section 3: Python subprocess sandboxes |
| **Self-Corrector** | Error recovery loop | `/src/l6_agents/coding_agent/self_corrector.py` | Layer 6 Agents | Section 3: Self-correct code |
| **Research Agent** | DeepSeek-R1-14B + DuckDuckGo | `/src/l6_agents/research_agent.py` | Layer 6 Agents | Section 2: DeepSeek-R1 reasoning model |
| **Browser Agent** | Browser-Use + Playwright automation | `/src/l6_agents/browser_agent.py` | Layer 6 Agents | Section 5: Browser-Use + Microsoft Playwright |
| **Mac Control Agent** | AppleScript OS manipulation | `/src/l6_agents/mac_control_agent.py` | Layer 6 Agents | Section 3: AppleScript hardware commands |
| **Error Handlers** | Layer 6 error codes (AGENT_CODE_001, AGENT_RESEARCH_003, AGENT_BROWSER_004) | `/src/l6_agents/error_handlers.py` | Layer 6 Agents | Not explicitly listed |

### LAYER 7: Memory & Knowledge Management

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **ChromaDB Manager** | Vector store operations (384-D embeddings) | `/src/l7_memory/chroma_manager.py` | Layer 7 Memory | Section 4: ChromaDB vector database |
| **SQLite Manager** | User preferences + task history | `/src/l7_memory/sqlite_manager.py` | Layer 7 Memory | Section 4: Preferences storage |
| **LlamaIndex Indexer** | Document indexing + parsing | `/src/l7_memory/llamaindex_indexer.py` | Layer 7 Memory | Section 4: LlamaIndex data ingestion toolkit |
| **Obsidian Watcher** | Vault changes monitoring | `/src/l7_memory/obsidian_watcher.py` | Layer 7 Memory | Section 4: Obsidian vault integration |
| **Embedding Model** | 384-D vector generation | `/src/l7_memory/embedding_model.py` | Layer 7 Memory | Section 4: Embeddings for compression |
| **Error Handlers** | Layer 7 error codes (MEMORY_CHROMA_001, MEMORY_SQLITE_002) | `/src/l7_memory/error_handlers.py` | Layer 7 Memory | Not explicitly listed |

### LAYER 8: Output Synthesis (Text-to-Speech)

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **TTS Engine** | Kokoro-82M streaming (af_sky voice) | `/src/l8_output/tts_engine.py` | Layer 8 Output | Section 1: Kokoro-82M (kokoro-mlx) |
| **Audio Queue** | asyncio.Queue(maxsize=100) buffering | `/src/l8_output/audio_queue.py` | Layer 8 Output | Section 1: Queue-based streaming |
| **Audio Player** | Playback + barge-in interrupt | `/src/l8_output/audio_player.py` | Layer 8 Output | Section 1: Speaker output + VAD interrupt |
| **Streaming Synthesizer** | Token-level streaming logic | `/src/l8_output/streaming_synthesizer.py` | Layer 8 Output | Section 1: Character-by-character TTS |
| **Error Handlers** | Layer 8 error codes (TTS_GENERATION_001, TTS_PLAYBACK_002) | `/src/l8_output/error_handlers.py` | Layer 8 Output | Not explicitly listed |

### LAYER 9: Infrastructure & System Management

| Component | HLD Reference | LLD Reference | Directory | open_source_help.md |
|-----------|---------------|---------------|-----------|-------------------|
| **Ollama Manager** | Ollama service lifecycle + model swaps | `/src/l9_infrastructure/ollama_manager.py` | Layer 9 Infrastructure | Section 2: Ollama model management |
| **Docker Manager** | Container orchestration | `/src/l9_infrastructure/docker_manager.py` | Layer 9 Infrastructure | Section 6: Docker container coordination |
| **Memory Monitor** | Continuous 5s tracking (16GB strategy) | `/src/l9_infrastructure/memory_monitor.py` | Layer 9 Infrastructure | Not explicitly listed (but critical) |
| **Health Check** | System health + service status | `/src/l9_infrastructure/health_check.py` | Layer 9 Infrastructure | Not explicitly listed |
| **Process Lifecycle** | Daemon startup, shutdown, restart | `/src/l9_infrastructure/process_lifecycle.py` | Layer 9 Infrastructure | Section 6: System foundation |
| **Error Handlers** | Layer 9 error codes (INFRA_OLLAMA_001, INFRA_MEMORY_003) | `/src/l9_infrastructure/error_handlers.py` | Layer 9 Infrastructure | Not explicitly listed |

---

## 🔍 Cross-Layer Component Verification

### Shared Utilities Layer
All cross-layer functionality is centralized in `/src/shared/`:
- `data_structures.py` → TypedDict definitions (CasperState, AudioChunk, IntentResult, etc.)
- `error_codes.py` → Hierarchical error code constants (LAYER_COMPONENT_CODE format)
- `error_base.py` → CasperException base class hierarchy
- `logging_config.py` → Structured JSON logger (pythonjsonlogger.JsonFormatter)
- `metrics.py` → Performance telemetry (latency, memory, throughput)
- `async_utils.py` → asyncio patterns (gather, timeout wrappers)
- `utils.py` → Common helper functions

**Alignment**: ✅ All shared utilities align with LLD patterns and HLD requirements

### Test Suite (90% Coverage Target)
Located in `/src/tests/`:
- **Unit tests** (70%) in `tests/unit/` → Individual component testing with mocks
- **Integration tests** (20%) in `tests/integration/` → E2E workflows
- **pytest fixtures** in `conftest.py` → Reusable mocks and test data
- **Target**: 90% combined coverage

**Alignment**: ✅ Test structure matches LLD testing strategy

---

## 📊 Technology Stack Verification

### Speech & Audio (L2)
| Technology | HLD Spec | LLD Spec | open_source_help.md | Status |
|------------|----------|----------|-------------------|--------|
| **openWakeWord** | Lightweight listener | Wake word detector | Section 1 | ✅ Aligned |
| **Silero VAD** | VAD + barge-in | VAD engine | Section 1 | ✅ Aligned |
| **Moonshine v2** | STT engine, first token ≤500ms | STT engine | Section 1 | ✅ Aligned |
| **Kokoro-82M** | TTS, 300MB RAM | TTS engine | Section 1 | ✅ Aligned |
| **LiveKit Agents** | WebRTC coordination | Audio handler | Section 1 | ✅ Aligned |

### Core Intelligence (L5-L6)
| Technology | HLD Spec | LLD Spec | open_source_help.md | Status |
|------------|----------|----------|-------------------|--------|
| **Ollama** | Model server | Model manager | Section 2 | ✅ Aligned |
| **Qwen3 8B (Q4)** | Conversational brain, ~5.5GB RAM | Supervisor (L5) | Section 2 | ✅ Aligned |
| **DeepSeek-R1-14B (Q4)** | Reasoning model, 9GB RAM | Research agent only | Section 2 | ✅ Aligned |
| **Qwen 2.5-Coder-7B (Q8)** | Code generation, 7.5GB RAM | Coding agent | Section 2 | ✅ Aligned |
| **Qwen 2.5-Instruct-7B (Q8)** | Optional lightweight router model | Router pre-filter (NOT the supervisor) | Section 2 | ✅ Aligned (optional; supervisor is qwen3:8b) |

### Orchestration (L5)
| Technology | HLD Spec | LLD Spec | open_source_help.md | Status |
|------------|----------|----------|-------------------|--------|
| **LangGraph** | State machine orchestration | 11-node FSM | Section 3 | ✅ Aligned |
| **Python subprocess** | Sandbox execution | Code executor | Section 3 | ✅ Aligned |
| **AppleScript** | OS control | Direct executor | Section 3 | ✅ Aligned |

### Memory & Persistence (L7)
| Technology | HLD Spec | LLD Spec | open_source_help.md | Status |
|------------|----------|----------|-------------------|--------|
| **ChromaDB** | Vector store (384-D) | Chroma manager | Section 4 | ✅ Aligned |
| **LlamaIndex** | Document indexing | Indexer | Section 4 | ✅ Aligned |
| **Obsidian** | Vault integration | Watcher | Section 4 | ✅ Aligned |
| **SQLite** | Preferences database | SQLite manager | Section 4 (implied) | ✅ Aligned |

### Frontend & Browser (L1, L6)
| Technology | HLD Spec | LLD Spec | open_source_help.md | Status |
|------------|----------|----------|-------------------|--------|
| **Open WebUI** | Frontend interface | WebUI server | Section 5 | ✅ Aligned |
| **Browser-Use** | Web automation | Browser agent | Section 5 | ✅ Aligned |
| **Playwright** | Browser engine | Browser automation | Section 5 | ✅ Aligned |

### System & Development (L9)
| Technology | HLD Spec | LLD Spec | open_source_help.md | Status |
|------------|----------|----------|-------------------|--------|
| **Homebrew** | Package manager | System setup | Section 6 | ✅ Aligned |
| **Python venv** | Virtual environment | Project structure | Section 6 | ✅ Aligned |
| **Xcode CLI** | Build tools | Compiler support | Section 6 | ✅ Aligned |

---

## 🎯 Alignment Summary

### ✅ Complete Alignment (All Three Documents)
- **68 source modules** from LLD mapped to directory structure
- **9-Layer Architecture** from HLD mapped to `/src/l1_*` through `/src/l9_*` directories
- **All Tools** from open_source_help.md integrated into layer-specific modules
- **90% Test Coverage** strategy documented in test structure
- **Error Code Hierarchy** (LAYER_COMPONENT_CODE) implemented in `error_codes.py`
- **Memory Management** (16GB strategy) mapped to L9 infrastructure
- **All-Native Deployment** (Ollama, LiveKit, backend, and Open WebUI run on the host; Docker optional for webui+backend) documented in `/docker/` and `docs/SETUP.md`

### ✅ No Structural Conflicts Detected
- No component appears in HLD/LLD without corresponding directory
- No tool in open_source_help.md without integration point in project structure
- No cross-layer dependencies that violate architectural boundaries

### ⚠️ Known Deliberate Differences (documented, not conflicts)
| Item | Resolution |
|------|-----------|
| **Supervisor model** | HLD, LLD, and `config/models.yaml` all use `qwen3:8b` (conversational brain); `deepseek-r1:14b` is the research agent; `qwen2.5-instruct:7b` is the optional router pre-filter model |
| **Latency budget** | Unified in `config/settings.yaml` (`first_token_target: 500`, `end_to_end_target: 5000`); HLD/LLD tables match |
| **Memory thresholds** | Percent-based (85%/95%) everywhere; no mixed units |
| **Error codes** | Long `LAYER_COMPONENT_CODE` names (e.g. `STT_CONFIDENCE_LOW_001`) throughout docs + `config/error_codes.json` + `src/shared/error_codes.py` |
| **Deployment** | Postgres removed (SQLite only); ChromaDB embedded (no server); Ollama/LiveKit run natively for Metal GPU |
| **LLD module paths** | Illustrative `backend/...` paths map to canonical `src/lN_*` tree (see LLD header note) |

---

## 📋 Implementation Checklist for Phase 1

### Phase 1: Environment Setup & Core Brain Installation

- [ ] **Directory Structure** - Create all `/src/l1_*` through `/src/l9_*` directories
- [ ] **Configuration** - Set up `/config/` with `system_prompts.json`, `models.yaml`, `settings.yaml`
- [ ] **Virtual Environment** - Create `.venv/` and install requirements
- [ ] **Native services** - Install Ollama, `livekit-server`, spaCy model (see `docs/SETUP.md`):
  - [ ] `brew install livekit`; run `livekit-server --dev --bind 127.0.0.1 --port 7880 --keys "devkey: devsecret"`
  - [ ] `python -m spacy download en_core_web_sm`
- [ ] **Ollama Setup** - Download and verify models:
  - [ ] `ollama pull qwen3:8b` (Q4 quantization) — supervisor/conversation (keep_alive 5m)
  - [ ] `ollama pull qwen2.5-coder:7b` (Q8 quantization) — coding (keep_alive=0)
  - [ ] `ollama pull deepseek-r1:14b` (Q4 quantization) — research (keep_alive=0)
  - [ ] `ollama pull qwen2.5-instruct:7b` (optional router pre-filter, keep_alive=0)
- [ ] **Database Setup** - Initialize embedded ChromaDB and SQLite:
  - [ ] Create `/data/chroma_db/` collections (embedded `PersistentClient`)
  - [ ] Create `/data/sqlite/casper.db` schema
- [ ] **Open WebUI Setup** - Install natively in its own Python 3.11 venv (`.venv-webui`):
  - [ ] `pip install open-webui`; `open-webui serve` on 127.0.0.1:8080
  - [ ] Connect to Ollama directly (`http://localhost:11434`); pick a pulled model to chat
  - [ ] (Optional) Docker path: `/docker/docker-compose.yml` (backend + webui only)
- [ ] **Logging** - Configure structured JSON logging in `/src/shared/logging_config.py`

---

## 🔗 Document Cross-References

| Document | Purpose | Status |
|----------|---------|--------|
| **high_level_architectural_design.md** | System overview, technology stack, latency budgets | ✅ Complete |
| **low_level_architectural_design.md** | All 68 source modules, pseudocode, data structures, testing strategy | ✅ Complete |
| **project_directory_structure.md** | Physical file organization, module layout | ✅ Complete |
| **open_source_help.md** | Bill of materials, tool selection, licensing | ✅ Complete |

All four documents work together to provide:
1. **Architecture Vision** (HLD)
2. **Implementation Specifications** (LLD)
3. **File Organization** (Directory Structure)
4. **Tool Integration** (Bill of Materials)

---

## ✨ Conclusion

**Alignment Status**: ✅ **ALIGNED (with documented deliberate differences)**

- HLD ↔ LLD: All architectural layers, components, and patterns match (latency, memory, model roles reconciled)
- LLD ↔ Directory Structure: All 68 source modules mapped to physical files
- Directory Structure ↔ open_source_help.md: All tools integrated into their respective layers
- Known deliberate differences (supervisor model, embedded ChromaDB, native Ollama/LiveKit, no Postgres, long-form error codes) are recorded above and match `config/` + `src/`

**Ready for Implementation**: Phase 1 can begin immediately. The directory structure provides a clear roadmap for developers to follow the HLD/LLD specifications during coding.

