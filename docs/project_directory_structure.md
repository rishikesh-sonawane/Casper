# Casper Project Directory Structure

**Last Updated**: 2026-08-18  
**Target Platform**: macOS M-series (16GB RAM)  
**Architecture**: 9-Layer Feature-Driven Microservices with Sandbox Isolation  

> **Root convention**: `~/LocalAIAgent/` below is the historical project-root
> name; the canonical root is this repo (`/Users/rishi/casper`). All paths
> are relative to that root.  

---

## 📂 Complete Directory Map

```
~/LocalAIAgent/
│
├── .venv/                              # Python virtual environment (git-ignored, hidden)
├── .venv-tts/                          # Phase 2 TTS venv (kokoro-mlx, Python 3.12)
├── .env                                # Environment variables (git-ignored, secret)
├── .env.example                        # Template for .env setup
├── .gitignore                          # Python + local-data exclusions
├── AGENTS.md                           # Session instructions for AI agents (this file's rules)
├── .ai-memory/                         # Agent memory bank (active_task, session_log, ADRs)
│
├── config/                             # 🎛️ SYSTEM CONFIGURATION LAYER
│   ├── system_prompts.json             # Supervisor + Agent personality profiles
│   ├── models.yaml                     # Model registrations (DeepSeek, Qwen, etc.)
│   ├── settings.yaml                   # Hardware config, latency budgets, context windows
│   ├── logging.yaml                    # Structured JSON logging configuration
│   └── error_codes.json                # Hierarchical error code definitions
│
├── data/                               # 💾 PERSISTENT STORAGE LAYER (git-ignored, backed up)
│   ├── chroma_db/                      # ChromaDB vector store for embeddings
│   │   ├── collections/                # Chat history, preferences, execution artifacts
│   │   └── metadata/                   # Collection schemas and metadata
│   ├── sqlite/                         # SQLite relational databases
│   │   ├── casper.db                   # User preferences, task history, learned patterns
│   │   └── backups/                    # Automated weekly backups
│   ├── obsidian_vault/                 # Symlink or copy of user's Obsidian vault
│   │   └── .obsidian/                  # Vault metadata (preserved)
│   ├── conversation_logs/              # Compressed chat archives (rotated weekly)
│   └── artifacts/                      # Generated code, research outputs, screenshots
│
├── sandbox/                            # 🔒 ISOLATED EXECUTION SANDBOX (Security Boundary)
│   │                                   # Prevents Coding Agent from modifying /src
│   ├── execution_space/                # Where Qwen 2.5-Coder writes and tests code
│   │   └── temp_scripts/               # Auto-cleaned after execution
│   ├── logs/                           # Subprocess errors, execution traces, timeouts
│   └── .gitkeep                        # Ensure directory persists
│
├── frontend/                            # Premium dark-glass UI (React 19 + Vite + Tailwind 4)
│   ├── src/
│   │   ├── main.tsx                     # React entry
│   │   ├── App.tsx                      # Layout: Sidebar + Avatar + Chat + Dock + DebugToggles
│   │   ├── index.css                    # Semantic design tokens (#0B0C10 / #EFAE42) + glass/animations
│   │   ├── hooks/
│   │   │   └── useAssistant.ts          # isListening/isAlwaysOn/isSpeaking/chatMessages + mock send (WS/LLM seam)
│   │   └── components/assistant/        # Sidebar, AvatarViewport, Ghost, ChatStream, ControlsDock, NavPanel, HistoryPage, MemoryPage, Page, Reminders, RemindersPage, Attachment, Briefing, StatusBanner, DebugToggles
│   ├── public/favicon.svg               # Amber ghost favicon (CASPER branding)
│   ├── index.html                       # Title/meta/og tags
│   └── package.json
│
├── macos/                              # Menu bar app (Swift), built by `make menubar`
│
├── src/                                # 🎯 CORE APPLICATION SOURCE CODE (9 Layers)
│   ├── __init__.py
│   ├── main.py                         # 🚀 Application entry point (daemon listener)
│   │
│   ├── l1_frontend/                    # ═══════════════════════════════════════════
│   │   │                               # LAYER 1: Frontend & User Interfaces
│   │   │                               # Responsibility: Accept user input, render UI
│   │   ├── __init__.py
│   │   ├── webui_server.py             # FastAPI backend for Open WebUI (port 8000)
│   │   ├── websocket_manager.py        # WebSocket bidirectional communication handler
│   │   ├── audio_stream.py             # Frontend-to-backend audio chunk protocol
│   │   ├── waveform_visualizer.py      # Real-time waveform spectrum display
│   │   └── types.py                    # Frontend data types (AudioChunk, MessageType)
│   │
│   ├── l2_speech/                      # ═══════════════════════════════════════════
│   │   │                               # LAYER 2: Speech Processing (Real-time Voice Shell)
│   │   │                               # Responsibility: Capture audio, detect wake word, VAD
│   │   ├── __init__.py
│   │   ├── wake_word_detector.py       # openWakeWord listener + activation trigger
│   │   ├── vad_engine.py               # Silero VAD (Voice Activity Detection)
│   │   ├── stt_engine.py               # Moonshine v2 Speech-to-Text streaming
│   │   ├── audio_buffer.py             # Circular PCM buffer (16kHz, 16-bit mono)
│   │   ├── livekit_handler.py          # LiveKit Agents framework integration
│   │   ├── types.py                    # Speech layer types (VADEvent, STTResult)
│   │   └── error_handlers.py           # Layer 2 errors (STT_CONFIDENCE_LOW_001, VAD_PROCESSING_004)
│   │
│   ├── l3_nlu/                         # ═══════════════════════════════════════════
│   │   │                               # LAYER 3: NLP/NLU Processing
│   │   │                               # Responsibility: Understand user intent + extract entities
│   │   ├── __init__.py
│   │   ├── intent_extractor.py         # Zero-shot intent classification (transformers)
│   │   ├── entity_recognizer.py        # spaCy NER + custom pattern matcher
│   │   ├── context_linker.py           # ChromaDB semantic search + preference lookup
│   │   ├── types.py                    # NLU types (IntentResult, EntityList)
│   │   └── error_handlers.py           # Layer 3 errors (INTENT_AMBIGUOUS_001, ENTITY_EXTRACTION_002)
│   │
│   ├── l4_router/                      # ═══════════════════════════════════════════
│   │   │                               # LAYER 4: Smart Router (Pre-filter, <50ms)
│   │   │                               # Responsibility: Route to DIRECT_EXEC or SUPERVISOR
│   │   ├── __init__.py
│   │   ├── router.py                   # Core routing decision engine
│   │   ├── pattern_matcher.py          # Regex-based command pattern definitions
│   │   ├── direct_executor.py          # OS control via AppleScript (direct route)
│   │   ├── types.py                    # Router types (RouterDecision, CommandRoute enum)
│   │   └── error_handlers.py           # Layer 4 errors (ROUTER_PATTERN_MATCH_001, ROUTER_EXECUTION_002)
│   │
│   ├── l5_orchestration/               # ═══════════════════════════════════════════
│   │   │                               # LAYER 5: Orchestration (LangGraph Cognitive Brain)
│   │   │                               # Responsibility: 11-node state machine, agent selection
│   │   ├── __init__.py
│   │   ├── orchestrator.py             # Main LangGraph state machine (START → END)
│   │   ├── reminders.py                # Timers, alarms and reminders (rules + SQLite)
│   │   ├── documents.py                # The file attached to a conversation
│   │   ├── briefing.py                 # Weather and calendar for the opening screen
│   │   ├── chain.py                    # Two jobs in one request; changes wait for a yes
│   │   ├── state_manager.py            # CasperState TypedDict + thread-safe RLock
│   │   ├── supervisor_agent.py         # Supervisor system prompt + tool definitions
│   │   ├── model_manager.py            # Ollama model loading/unloading strategy
│   │   ├── fsm_nodes.py                # 11 LangGraph nodes (receive_input, smart_router, etc.)
│   │   ├── fsm_edges.py                # Conditional edge functions (_router_decision_fn, etc.)
│   │   ├── types.py                    # FSM types (CasperState, ExecutionTrace)
│   │   └── error_handlers.py           # Layer 5 errors (ORCH_STATE_INVALID_001, ORCH_TIMEOUT_002)
│   │
│   ├── l6_agents/                      # ═══════════════════════════════════════════
│   │   │                               # LAYER 6: Specialist Agents (Worker Nodes)
│   │   │                               # Responsibility: Execute specific task types
│   │   ├── __init__.py
│   │   ├── base_agent.py               # Abstract base class for all agents
│   │   ├── coding_agent/               # Qwen 2.5-Coder-7B + self-correction loop (≤3x)
│   │   │   ├── __init__.py
│   │   │   ├── coding_agent.py         # CodingAgent orchestration (generate → test → fix)
│   │   │   ├── code_generator.py       # Code generation logic
│   │   │   ├── executor.py             # Isolated subprocess sandbox (memory and time limits, killpg)
│   │   │   └── self_corrector.py       # Error recovery loop
│   │   ├── research_agent.py           # DeepSeek-R1-14B + DuckDuckGo web search
│   │   ├── browser_agent.py            # Browser-Use + Playwright automation
│   │   ├── mac_control_agent.py        # AppleScript-based OS manipulation
│   │   ├── types.py                    # Agent types (CodingResult, BrowserAction)
│   │   └── error_handlers.py           # Layer 6 errors (AGENT_CODE_001, AGENT_RESEARCH_003)
│   │
│   ├── l7_memory/                      # ═══════════════════════════════════════════
│   │   │                               # LAYER 7: Memory & Knowledge Management
│   │   │                               # Responsibility: Persist state, semantic search
│   │   ├── __init__.py
│   │   ├── chroma_manager.py           # ChromaDB vector store operations
│   │   ├── sqlite_manager.py           # SQLite preferences + task history
│   │   ├── llamaindex_indexer.py       # Document indexing for Obsidian vault
│   │   ├── obsidian_watcher.py         # FileSystemEventHandler for vault changes
│   │   ├── embedding_model.py          # Embedding generation (384-D)
│   │   ├── types.py                    # Memory types (VectorSearchResult, UserProfile)
│   │   └── error_handlers.py           # Layer 7 errors (MEMORY_CHROMA_001, MEMORY_SQLITE_002)
│   │
│   ├── l8_output/                      # ═══════════════════════════════════════════
│   │   │                               # LAYER 8: Output Synthesis (Text-to-Speech)
│   │   │                               # Responsibility: Generate speech, stream audio
│   │   ├── __init__.py
│   │   ├── tts_engine.py               # Kokoro-82M streaming TTS (af_sky voice)
│   │   ├── audio_queue.py              # asyncio.Queue(maxsize=100) for buffering
│   │   ├── audio_player.py             # Playback thread + barge-in interrupt handler
│   │   ├── streaming_synthesizer.py    # Token-level streaming logic
│   │   ├── types.py                    # Output types (TTSChunk, AudioBuffer)
│   │   └── error_handlers.py           # Layer 8 errors (TTS_GENERATION_001, TTS_PLAYBACK_002)
│   │
│   ├── l9_infrastructure/              # ═══════════════════════════════════════════
│   │   │                               # LAYER 9: Infrastructure & System Management
│   │   │                               # Responsibility: Lifecycle, resource management
│   │   ├── __init__.py
│   │   ├── ollama_manager.py           # Ollama service lifecycle + model swap strategy
│   │   ├── docker_manager.py           # Docker container coordination
│   │   ├── memory_monitor.py           # Continuous 5s memory tracking (16GB budget)
│   │   ├── health_check.py             # System health status + service diagnostics
│   │   ├── process_lifecycle.py        # Daemon startup, shutdown, restart logic
│   │   ├── types.py                    # Infrastructure types (SystemHealth, ModelStatus)
│   │   └── error_handlers.py           # Layer 9 errors (INFRA_OLLAMA_001, INFRA_MEMORY_003)
│   │
│   ├── shared/                         # ═══════════════════════════════════════════
│   │   │                               # CROSS-LAYER UTILITIES & SHARED CODE
│   │   ├── __init__.py
│   │   ├── data_structures.py          # TypedDict, dataclass, Enum definitions
│   │   ├── error_codes.py              # Complete hierarchical error code constants
│   │   ├── error_base.py               # CasperException base class + hierarchy
│   │   ├── logging_config.py           # Structured JSON logger (pythonjsonlogger)
│   │   ├── metrics.py                  # Latency, memory, and performance telemetry
│   │   ├── progress.py                 # What a long reply is doing, and stopping it
│   │   ├── async_utils.py              # asyncio patterns (gather, timeout wrappers)
│   │   └── utils.py                    # Common helper functions (path resolution, etc.)
│   │
│   └── tests/                          # ═══════════════════════════════════════════
│       │                               # TEST SUITE (Target: 90% coverage)
│       ├── __init__.py
│       ├── conftest.py                 # pytest fixtures + mocks for all layers
│       ├── pytest.ini                  # pytest configuration
│       │
│       ├── unit/                       # UNIT TESTS (70% coverage)
│       │   ├── __init__.py
│       │   ├── test_intent_extractor.py
│       │   ├── test_entity_recognizer.py
│       │   ├── test_router.py
│       │   ├── test_direct_executor.py
│       │   ├── test_coding_agent.py
│       │   ├── test_research_agent.py
│       │   ├── test_tts_engine.py
│       │   └── test_*.py               # One per component
│       │
│       └── integration/                # INTEGRATION TESTS (20% coverage)
│           ├── __init__.py
│           ├── test_e2e_coding_task.py # Full orchestration flow: user → code → output
│           ├── test_e2e_research_task.py
│           ├── test_e2e_browser_task.py
│           ├── test_memory_persistence.py
│           └── test_multi_agent_handoff.py
│
├── docker/                             # 🐳 DOCKER DEPLOYMENT ARTIFACTS
│   ├── Dockerfile.backend              # Python backend service image
│   ├── Dockerfile.webui                # Open WebUI frontend image
│   ├── docker-compose.yml              # Multi-container orchestration
│   ├── docker-compose.override.yml     # Local development overrides
│   ├── .dockerignore
│   └── scripts/
│       ├── entrypoint.sh               # Container startup script
│       └── health_check.sh             # Liveness probe script
│
├── docs/                               # 📚 COMPREHENSIVE DOCUMENTATION
│   ├── high_level_architectural_design.md     # System overview (9 layers, bill of materials)
│   ├── low_level_architectural_design.md      # 68 source modules, pseudocode, data structures
│   ├── project_directory_structure.md         # This file
│   ├── ARCHITECTURE.md                        # Quick reference (ASCII diagrams)
│   ├── SETUP.md                               # Local installation step-by-step
│   ├── API.md                                 # Frontend API contract + JSON schemas
│   ├── AGENT_DEVELOPMENT.md                   # How to build new specialist agents
│   ├── TROUBLESHOOTING.md                     # Common issues + debugging strategies
│   ├── PERFORMANCE.md                         # Latency profiling + optimization tips
│   ├── ERROR_CODES.md                         # Complete error code reference
│   ├── open_source_help.md                    # Bill of materials (tools + licenses)
│   ├── alignment_verification.md              # HLD/LLD ↔ directory-structure cross-check
│   ├── CASPER_DIAGRAM_EXTRACTION.md           # Components extracted from CASPER.drawio.svg
│   ├── CASPER.drawio.svg|pdf|png              # Architecture diagram (drawio exports)
│   └── CONTRIBUTING.md                        # Development guidelines
│
├── notebooks/                          # 📓 JUPYTER NOTEBOOKS (Experimentation & Learning)
│   ├── 01_model_testing.ipynb          # Test Ollama models with various prompts
│   ├── 02_embedding_validation.ipynb   # Validate ChromaDB embeddings
│   ├── 03_latency_profiling.ipynb      # Profile end-to-end latency (component breakdown)
│   ├── 04_memory_analysis.ipynb        # Analyze RAM usage across model loads
│   └── 05_agent_evaluation.ipynb       # Test individual agents in isolation
│
├── .github/                            # GitHub configuration (if publishing to GitHub)
│   ├── workflows/
│   │   ├── tests.yml                   # CI/CD: Run tests on push
│   │   ├── docker-build.yml            # Build + publish Docker images
│   │   └── code-quality.yml            # Linting, type checking (mypy, black)
│   └── ISSUE_TEMPLATE/
│       ├── bug_report.md
│       └── feature_request.md
│
├── requirements.txt                    # 🎯 PYTHON DEPENDENCIES (Production)
├── requirements-tts.txt                # Phase 2 TTS deps (kokoro-mlx, Python 3.12)
├── requirements-dev.txt                # Development tools (pytest, black, mypy, ipython)
├── setup.cfg                           # mypy config only (build metadata lives in pyproject.toml)
├── Makefile                            # Common commands (setup, test, run, clean)
├── pyproject.toml                      # Single manifest: metadata, deps (from requirements.txt), casper entry point, tools
├── LICENSE                             # License (MIT recommended for open-source)
├── README.md                           # 📖 Project overview + quick start guide
└── CHANGELOG.md                        # Version history + release notes
```

---

## 🗂️ Key Design Principles

### 1️⃣ **Absolute Sandbox Separation** (`/sandbox`)
The Coding Agent executes code in `/sandbox/execution_space/` using Python's `subprocess.run()` with strict isolation. This prevents infinite loops or file deletions from accidentally modifying `/src/` core logic.

### 2️⃣ **Layered Architecture Mapping** (LDD → File Structure)
Each of the 9 architectural layers from the LLD maps directly to a `src/lN_*` directory:
- `l1_frontend/` → Open WebUI + WebSocket + Waveform visualization
- `l2_speech/` → LiveKit Agents + VAD + STT + Audio buffering  
- `l3_nlu/` → Intent extraction + Entity recognition + Context linking
- `l4_router/` → Smart Router pre-filter + Direct execution
- `l5_orchestration/` → LangGraph 11-node FSM + Supervisor + State management
- `l6_agents/` → Coding, Research, Browser, Mac Control specialist agents
- `l7_memory/` → ChromaDB + SQLite + LlamaIndex + Obsidian watcher
- `l8_output/` → Kokoro TTS + asyncio.Queue streaming + Audio playback
- `l9_infrastructure/` → Ollama manager + Docker coordination + Memory monitor

### 3️⃣ **Modular Plug-and-Play Agents** (`/src/l6_agents`)
Each agent (Browser, Coding, Research, OS Control) lives in its own file. Adding a new capability (e.g., Spotify control) is as simple as:
```bash
touch src/l6_agents/spotify_agent.py
# implement SpotifyAgent(BaseAgent)
# register in supervisor_agent.py tools
```

### 4️⃣ **Explicit Configuration Separation** (`/config`)
Never hardcode AI personalities or model parameters. Configuration lives in YAML/JSON:
- `system_prompts.json` → Supervisor + Agent personalities
- `models.yaml` → Model registrations (DeepSeek-R1, Qwen, etc.)
- `settings.yaml` → Latency budgets, context windows, hardware limits

### 5️⃣ **Persistent Storage with Git Isolation** (`/data`)
Never commit user data, model embeddings, or preferences to Git. The `/data` directory is git-ignored but backed up locally:
- ChromaDB vectors (embeddings of your Obsidian vault)
- SQLite preferences (learned patterns, task history)
- Obsidian vault integration
- Conversation logs (rotated weekly)

### 6️⃣ **Cross-Layer Shared Utilities** (`/src/shared`)
All components reference centralized type definitions, error codes, and logging:
- `data_structures.py` → TypedDict definitions (CasperState, IntentResult, etc.)
- `error_codes.py` → Hierarchical constants (STT_CONFIDENCE_LOW_001, AGENT_CODE_002, etc.)
- `logging_config.py` → Structured JSON logging with trace correlation IDs
- `metrics.py` → Latency and memory telemetry

### 7️⃣ **90% Test Coverage Target**
Tests are co-located with source code logic:
- **Unit tests** (70%) in `tests/unit/` — Mock all dependencies
- **Integration tests** (20%) in `tests/integration/` — E2E workflows (user input → response)
- Pytest fixtures in `conftest.py` for reusable mocks

### 8️⃣ **Optional Deployment** (`/docker`)
All services run natively on the host by default. An optional containerized
deployment exists for Open WebUI + backend (2 services):
- **backend** → Python FastAPI + LangGraph orchestrator (port 8000, 127.0.0.1)
- **webui** → Open WebUI frontend (port 8080, 127.0.0.1)

Ollama (native, Metal GPU) and LiveKit (`livekit-server`) always run on the host;
ChromaDB is embedded (`chromadb.PersistentClient`). No Postgres.

---

## 📊 File Statistics

| Directory | Purpose | Est. Files | Est. LOC |
|-----------|---------|-----------|---------|
| `src/l1_frontend/` | Frontend API + UI | 5 | 500 |
| `src/l2_speech/` | Audio pipeline | 8 | 800 |
| `src/l3_nlu/` | Intent + entities | 6 | 600 |
| `src/l4_router/` | Smart router | 5 | 500 |
| `src/l5_orchestration/` | LangGraph FSM | 12 | 1,200 |
| `src/l6_agents/` | Specialist agents | 15+ | 2,000+ |
| `src/l7_memory/` | Persistence layer | 8 | 800 |
| `src/l8_output/` | TTS synthesis | 4 | 400 |
| `src/l9_infrastructure/` | System management | 6 | 600 |
| `src/shared/` | Cross-layer utils | 8 | 400 |
| `src/tests/` | Unit + integration | 30+ | 3,000+ |
| **Total** | | ~100+ | ~10,000+ |

---

## 🚀 Quick Start: Setting Up the Directory Structure

### Step 1: Create Base Directories
```bash
mkdir -p ~/LocalAIAgent/{config,data,sandbox/execution_space,src,docker,docs,notebooks}
cd ~/LocalAIAgent
```

### Step 2: Initialize Python Environment
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Step 3: Create All Layer Directories
```bash
mkdir -p src/{l1_frontend,l2_speech,l3_nlu,l4_router,l5_orchestration,l6_agents,l7_memory,l8_output,l9_infrastructure,shared,tests/{unit,integration}}
```

### Step 4: Create `__init__.py` Files
```bash
for dir in src src/l{1..9}_* src/shared src/tests src/tests/{unit,integration}; do
  touch "$dir/__init__.py"
done
```

### Step 5: Copy Configuration Templates
```bash
# Config templates already live in config/ (settings.yaml, models.yaml,
# system_prompts.json, error_codes.json, logging.yaml) — nothing to copy there.
cp .env.example .env   # create your local environment file from the root template
```

### Step 6: Install Dependencies
```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt  # if developing
```

### Step 7: Run Initial Tests
```bash
pytest src/tests/ -v --cov=src --cov-report=html
```

---

## 🔗 Alignment with Architecture Documents

| Document | Maps To | Key Sections |
|----------|---------|--------------|
| **HLD** | `/docs/high_level_architectural_design.md` | 9 layers, tech stack, latency budgets, resource constraints |
| **LLD** | `/docs/low_level_architectural_design.md` | 68 source modules, pseudocode, data structures, error codes, testing strategy |
| **This File** | `/docs/project_directory_structure.md` | Physical file organization, module layout, 90% test coverage structure |

**How they work together:**
1. **HLD** explains **WHY** each layer exists (architecture vision)
2. **LLD** explains **WHAT** each component does (detailed specs)
3. **This file** explains **WHERE** to put the code (file layout)

---

## ✅ Implementation Checklist

- [ ] Create `/src/l1_frontend/webui_server.py` (FastAPI entry point)
- [ ] Create `/src/l2_speech/wake_word_detector.py` (openWakeWord listener)
- [ ] Create `/src/l3_nlu/intent_extractor.py` (Intent classification)
- [ ] Create `/src/l4_router/router.py` (Smart Router logic)
- [ ] Create `/src/l5_orchestration/orchestrator.py` (LangGraph FSM)
- [ ] Create `/src/l6_agents/` suite (Coding, Research, Browser, OS Control)
- [ ] Create `/src/l7_memory/` suite (ChromaDB + SQLite + Obsidian)
- [ ] Create `/src/l8_output/tts_engine.py` (Kokoro streaming)
- [ ] Create `/src/l9_infrastructure/memory_monitor.py` (16GB management)
- [ ] Create `/src/shared/data_structures.py` (TypedDict definitions)
- [ ] Create `/src/tests/` with pytest fixtures (90% coverage target)
- [ ] Create `/docker/docker-compose.yml` (optional 2-service setup)
- [ ] Update `/docs/` with API specs + troubleshooting
- [ ] Validate all imports and cross-layer dependencies

---

**Next Steps**: Follow the HLD and LLD specifications to implement code in each layer directory.
