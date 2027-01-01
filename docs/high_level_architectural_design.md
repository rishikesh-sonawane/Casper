# Casper: High-Level Architectural Design (HLD)

**Document Purpose**: Comprehensive implementation blueprint for the Casper local AI agent system  
**Status**: Design Phase (Pre-Implementation)  
**Target Platform**: macOS (Apple Silicon M-series, minimum 16GB RAM)  
**Last Updated**: 2026-08-18

> **Path convention**: `~/LocalAIAgent/...` paths below are the historical name
> for the project root (this repo). The canonical base is the repo root
> (`/Users/rishi/casper`), i.e. `~/LocalAIAgent/data/` ≡ `<repo>/data/`,
> `~/LocalAIAgent/logs/` ≡ `<repo>/sandbox/logs/`. Module paths map to `src/lN_*`
> per `project_directory_structure.md`.

---

## 1. Executive Summary

Casper is a **local-first, voice-activated AI agent system** designed for macOS with 16GB RAM. It combines state-of-the-art open-source models, real-time audio processing, and intelligent task orchestration to provide a Jarvis-like assistant that handles research, coding, browser automation, and OS control. Speech, memory and execution stay on-device; the conversational and specialist-agent LLM calls are configurable (free Groq cloud tier by default, or local Ollama for a fully local setup).

**Core Promise**: ≤ 500ms wake word → first STT token, with 2-5s end-to-end
voice-to-voice for typical tasks, and graceful degradation under memory
pressure. (Reconciled with `config/settings.yaml` latency_budgets_ms —
see §5.1.)

---

## 2. System Architecture Overview

### 2.1 High-Level Data Flow

```
┌─────────────────────────────────────────────────────────────────────┐
│                         CASPER SYSTEM ARCHITECTURE                   │
└─────────────────────────────────────────────────────────────────────┘

    ╔════════════════════════════════════════════════════════════╗
    ║            USER INPUT LAYER (Speech & Text)               ║
    ║  ┌──────────────────────────────────────────────────────┐ ║
    ║  │ Always-On Microphone Loop (openWakeWord, Silero VAD) │ ║
    ║  │ + Manual Text Input Interface                        │ ║
    ║  └──────────────────────────────────────────────────────┘ ║
    ╚════════════════════════════════════════════════════════════╝
                              ▼
    ╔════════════════════════════════════════════════════════════╗
    ║          SPEECH-TO-TEXT PIPELINE (Moonshine v2)            ║
    ║  Audio Buffer → Silero VAD Trim → Moonshine STT → Text    ║
    ║  ⏱️ First Token ≤ 500ms                                     ║
    ╚════════════════════════════════════════════════════════════╝
                              ▼
    ╔════════════════════════════════════════════════════════════╗
    ║       ORCHESTRATION LAYER (LangGraph Router/Conductor)    ║
    ║  ┌────────────────────────────────────────────────────┐   ║
    ║  │ • Intent Classification (Supervisor Node)          │   ║
    ║  │ • Memory Context Retrieval (ChromaDB + LlamaIndex) │   ║
    ║  │ • User Preference Lookup (Local SQLite DB)         │   ║
    ║  │ • Agent Routing Decision                           │   ║
    ║  └────────────────────────────────────────────────────┘   ║
    ║  ⏱️ Target Latency: 50-100ms                               ║
    ╚════════════════════════════════════════════════════════════╝
         │              │              │
         ▼              ▼              ▼
    ┌─────────────────────────────────────────────────────┐
    │    AGENT NODES (Specialized Workers)                │
    │                                                     │
    │  ┌──────────────┐  ┌──────────────┐  ┌──────────┐ │
    │  │  Research    │  │   Coding     │  │  Browser │ │
    │  │  Agent       │  │   Agent      │  │  Agent   │ │
    │  │              │  │              │  │          │ │
    │  │ DeepSeek-R1- │  │ Qwen 2.5-    │  │Browser-  │ │
    │  │ 14B-Distill  │  │ Coder-7B     │  │Use +     │ │
    │  │ (Q4 Quant)   │  │ (Q8 Quant)   │  │Playwright│ │
    │  │              │  │              │  │          │ │
    │  │ LLMs (RAM)   │  │ LLMs (RAM)   │  │ Headless │ │
    │  │ ~9.0GB       │  │ ~7.5GB       │  │ Chromium │ │
    │  └──────────────┘  │              │  │ ~500MB   │ │
    │                    │ + Self-      │  └──────────┘ │
    │                    │ Correction   │  + Playwright │
    │                    │ Loop         │  AppleScript  │
    │                    └──────────────┘  Integration  │
    │  ⏱️ Target: 1-5s per task                          │
    └─────────────────────────────────────────────────────┘
         │              │              │
         └──────────────┼──────────────┘
                        ▼
    ╔════════════════════════════════════════════════════════════╗
    ║       MEMORY & STATE PERSISTENCE LAYER                    ║
    ║  ┌────────────────────────────────────────────────────┐   ║
    ║  │ ChromaDB Vector Store (Session Context)            │   ║
    ║  │ Obsidian Vault Integration (Knowledge)             │   ║
    ║  │ SQLite User Preferences (Settings)                 │   ║
    ║  │ LlamaIndex Document Index (RAG)                    │   ║
    ║  └────────────────────────────────────────────────────┘   ║
    ╚════════════════════════════════════════════════════════════╝
                              ▼
    ╔════════════════════════════════════════════════════════════╗
    ║       TEXT-TO-SPEECH PIPELINE (Kokoro-MLX)                ║
    ║  Text → Streaming Token Buffer → Kokoro-MLX → Audio      ║
    ║  af_sky Voice Package | 24kHz Output | Real-time Stream  ║
    ║  ⏱️ Target Latency: 200-500ms to first audio byte         ║
    ╚════════════════════════════════════════════════════════════╝
                              ▼
    ╔════════════════════════════════════════════════════════════╗
    ║                    MAC SPEAKERS (Audio Output)             ║
    ║                  [User Hears Response]                     ║
    ╚════════════════════════════════════════════════════════════╝
```

### 2.2 System Context Layers

| Layer | Components | Purpose |
|-------|-----------|---------|
| **User Interface** | openWakeWord, Microphone Loop, Text Input | Capture user intent via voice or text |
| **Audio Processing** | LiveKit Agents (self-hosted SFU), Silero VAD, Moonshine v2 STT, Kokoro-MLX TTS | Convert speech ↔ text in real-time |
| **Orchestration** | LangGraph, Supervisor Node, Intent Router | Route requests to appropriate agents |
| **Memory & Context** | ChromaDB, LlamaIndex, Obsidian Vault, SQLite | Persist knowledge and user preferences |
| **Intelligence** | DeepSeek-R1-14B, Qwen 2.5-Coder-7B | Execute specialized tasks |
| **External Control** | Browser-Use, Playwright, AppleScript | Interact with external systems |

---

## 3. Detailed Component Architecture

### 3.1 Input Pipeline (Phase 1 & 2)

#### 3.1.1 Always-On Wake Word Engine

**Component**: `openWakeWord`  
**Library**: `openWakeWord` (Apache-2.0)  
**Version**: Latest (as of 2026)  
**Role**: Low-CPU microphone listener waiting for activation phrase

**Specifications**:
- **CPU Usage**: < 1% (runs on CPU only, never GPU)
- **Memory Footprint**: ~5-10MB
- **Custom Phrase Support**: Yes (e.g., "Hey Jarvis")
- **Latency**: 500ms detection window
- **Activation**: Hardware interrupt → wake Supervisor Node

**Configuration**:
```python
# Pseudo-code for integration point
microphone_listener = openWakeWord(
    phrase="Hey Jarvis",
    sensitivity=0.85,
    sample_rate=16000
)
# Blocks on microphone until wake phrase detected
# Then triggers next stage: Silero VAD
```

#### 3.1.2 Voice Activity Detection (VAD)

**Component**: `Silero VAD`  
**Library**: `silero-vad` (MIT License)  
**Version**: Latest with PyTorch 2.x compatibility  
**Role**: Filter background noise and detect speech boundaries

**Specifications**:
- **Memory Footprint**: < 10MB
- **Latency**: 32ms per frame (real-time processing)
- **Input Sample Rate**: 8kHz, 16kHz
- **Output**: Clean speech boundaries (trim start/end silence)
- **Threshold**: Configurable speech probability (default: 0.5)

**Integration**:
- Takes microphone PCM stream from openWakeWord
- Outputs trimmed audio buffer with silence removed
- Feeds to Moonshine v2 STT

#### 3.1.3 Speech-to-Text Engine

**Component**: `Moonshine v2`  
**Library**: `faster-whisper` (MIT) or `openai-whisper` (MIT)  
**Model Version**: `moonshine-v2` (optimized for M-series Macs)  
**Role**: Convert trimmed audio to clean text transcription

**Specifications**:
- **Memory Footprint**: ~200MB (model weights in RAM)
- **Model Size**: ~500MB on disk
- **Latency Target**: first token ≤ 500ms (5-second audio)
- **Accuracy**: > 95% for clear speech
- **Quantization**: fp16 (16-bit float) or int8 for speed
- **Language Support**: English (primary), with fallback to multilingual model
- **Confidence Scoring**: Enabled (reject low-confidence transcriptions)

**Configuration**:
```python
from faster_whisper import WhisperModel

stt_model = WhisperModel(
    "moonshine-v2",
    device="cpu",  # Apple Silicon native
    compute_type="int8",  # Quantized for speed
    cpu_threads=4
)

transcription, segments = stt_model.transcribe(
    audio_buffer,
    language="en",
    beam_size=5,
    word_level_timestamps=True
)
```

**Fallback Strategy**:
- If Moonshine confidence < 0.7, re-transcribe with Whisper base model
- If still unclear, prompt user: "Could you repeat that?"

---

### 3.2 Orchestration Layer (Phase 3)

#### 3.2.1 LangGraph State Manager

**Component**: `LangGraph Orchestrator`  
**Library**: `langgraph` (MIT)  
**Version**: Latest with StateGraph API  
**Role**: Central conductor managing agent lifecycle and state

**State Schema**:
```python
from typing import TypedDict, Annotated
from operator import add

class CasperState(TypedDict):
    """Global system state for Casper orchestration"""
    # User Input
    user_input: str  # Clean text from STT
    input_source: str  # "voice" | "text"
    
    # Context & Memory
    chat_history: list[dict]  # [{"role": "user|agent", "content": "..."}]
    user_profile: dict  # User preferences, skills, likes/dislikes
    retrieved_docs: list[str]  # RAG results from ChromaDB
    
    # Routing Decision
    intent_classification: str  # "research" | "coding" | "browser" | "os_control" | "general_qa"
    confidence_score: float  # 0.0-1.0
    
    # Agent Execution
    active_agent: str | None  # Which agent is currently executing
    agent_response: str  # Raw output from agent
    self_correction_loop_count: int  # Track correction iterations
    
    # Output
    final_response: str  # Text response for TTS
    execution_artifacts: list[dict]  # Files, browser screenshots, etc.
    
    # Observability
    execution_trace: list[dict]  # Timing and event log
    error_context: str | None  # Error message if occurred
    
    # Resource Management
    active_models_in_memory: list[str]  # Track loaded LLMs for RAM mgmt
    estimated_ram_usage_mb: int
```

#### 3.2.2 Supervisor Node (Intent Router)

**Component**: Supervisor Agent  
**Model**: Qwen3-8B (Q4) — conversational brain + routing supervisor  
**Optional router model**: Qwen 2.5-Instruct-7B (Q8), loaded only when the regex pre-filter escalates  
**Role**: Classify user intent and route to appropriate agent

> **Roles reconciled (2026-08-19)**: the Supervisor is **qwen3:8b** — a fast,
> tool-calling conversational model (native function calling, ~5.5GB) — which
> avoids DeepSeek-R1's long chain-of-thought latency on the hot path. DeepSeek
> **`deepseek-r1:14b` is the research agent** (see §3.3.1). The lightweight
> `qwen2.5-instruct:7b` is the **optional router** model, not the supervisor.
> Cheap regex pre-filtering (Layer 4 Smart Router) handles ~80% of requests
> with no model load at all.

> **Cloud default (2026-11-19)**: the supervisor and specialist agents use
> `llm.provider` (Groq `openai/gpt-oss-120b`) by default. The local models in
> this section are the `provider: ollama` fallback, not the hot path.

**Specifications**:
- **Latency Target**: first token ≤ 500ms (8B Q4 on Metal); full routing pass 0.5-2s
- **Model Size**: ~5.5GB RAM (Q4 quantization)
- **Inference Framework**: Ollama (native on host, Metal-accelerated)
- **Function Calling**: Enabled (native Qwen3 tool template)
- **Memory**: `keep_alive: 5m` — stays resident as the hot path

**Intent Classification Schema**:
```json
{
  "intent": "research|coding|browser|os_control|general_qa|preference_update",
  "confidence": 0.95,
  "agents_needed": ["research", "browser"],
  "requires_user_profile": true,
  "requires_memory_search": true,
  "urgency_level": "normal|high|low",
  "requires_self_correction": true,
  "estimated_execution_time_ms": 5000,
  "model_swap_needed": ["qwen2.5-coder"] 
}
```

**Decision Logic**:
1. Parse user input for keywords (coding, research, click, open, etc.)
2. Cross-reference with user profile (saved context)
3. Check ChromaDB for similar past tasks
4. Classify into intent buckets
5. Route to appropriate agent node
6. If ambiguous (confidence < 0.7), ask clarification: "Did you mean X or Y?"

**Example Routing**:
```
User: "Can you write a Python script to fetch data from DuckDuckGo?"
→ Intent: coding + research
→ Route to: Coding Agent + Research Agent (sequential)
→ Model Swap: Load Qwen-Coder-7B, then DeepSeek-R1-14B
→ Unload: Supervisor model after routing
```

#### 3.2.3 Memory Retrieval System

**Components**:
1. **ChromaDB** (Vector database)
   - Store: Chat history embeddings, execution logs
   - Embedding Model: `sentence-transformers/all-MiniLM-L6-v2` (~80MB)
   - Latency Target: < 50ms for similarity search
   - Retention: Last 20 conversations, rolling window

2. **LlamaIndex** (Document indexer)
   - Indexes Obsidian vault markdown files
   - Creates hierarchical index for fast retrieval
   - Latency: < 100ms for document lookup

3. **SQLite User Preferences DB**
   - Stores: Likes, dislikes, framework preferences, saved searches
   - Schema: Simple key-value store
   - Latency: < 10ms for lookup

4. **Obsidian Vault Integration**
   - Watches: `~/LocalAIAgent/data/obsidian_vault/`
   - Sync Frequency: Every 10 minutes or on manual refresh
   - Document Types: Markdown files, JSON metadata

> **As built (2026-08-20)**: L7 implements vault memory directly
> (`src/l7_memory/`) without LlamaIndex — `VaultMemory` indexes every `.md`
> note into the `vault_notes` Chroma collection; `ObsidianWatcher` (watchdog,
> 2s debounce) re-indexes on change; `MemoryService` starts/stops both and owns
> the session logger + canvases. Facts store straight to the vault
> (`VaultMemory.write_fact`); per-session summaries go to `YYYY-MM-DD.md`
> (`SessionLogger`); `CanvasManager` renders `Timeline.canvas` (daily logs
> sequential) and `Knowledge Map.canvas` (hub `Casper Memory.md` + anchors +
> semantic links). Recall is evidence-gated (`_recall_has_evidence`).

**Memory Retrieval Flow**:
```
User Input → Extract Keywords → Search ChromaDB
           ↓
      Found Similar Context? 
           ↓
    YES → Inject into Supervisor Prompt (add to context)
    NO  → Query LlamaIndex for relevant docs
         → Query User Profile from SQLite
         → Assemble full context vector
         ↓
    Pass augmented context to chosen Agent
```

---

### 3.3 Intelligence Layer (Phase 4)

#### 3.3.1 Research Agent

**Component**: Research Node  
**Model**: configurable cloud LLM (default `openai/gpt-oss-120b` via Groq); local fallback `deepseek-r1:14b`  
**Library**: OpenAI-compatible HTTP or Ollama  
**Role**: Web research and structured knowledge synthesis

**Specifications**:
- **Local footprint**: ~9.0GB (Q4) only when `provider: ollama`; not loaded in cloud mode
- **Base Model**: any configured OpenAI-compatible or Ollama model
- **Inference Backend**: `llm.agents.research` (cloud HTTP or Ollama with keep_alive: 0)
- **Latency Target**: 2-5s for typical research query

**Capabilities**:
```python
research_node_capabilities = {
    "web_search": "duckduckgo-search library",
    "snippet_extraction": "BeautifulSoup parsing",
    "reasoning": "Chain-of-thought prompting",
    "output_format": "Concise speech-friendly summary (2-4 sentences)",
    "tool_use": "Function calling for searches and refinement"
}
```

**Example Workflow**:
```
User: "What are the latest React performance tips for 2026?"
→ Research Agent activates
→ Calls duckduckgo-search("React performance 2026 tips")
→ Fetches top 5 snippets
→ the configured research LLM processes snippets + reasoning chain
→ Synthesizes a concise speech-friendly summary
→ Logs sources and execution to ChromaDB
→ Unloads model from RAM (keep_alive: 0)
→ Returns response to Supervisor for TTS
```

**Integration Libraries**:
```
pip install duckduckgo-search beautifulsoup4 requests
```

#### 3.3.2 Coding Agent

**Component**: Coding Node  
**Model**: configurable cloud LLM (default `openai/gpt-oss-120b` via Groq); local fallback `qwen2.5-coder-7b-instruct`  
**Library**: OpenAI-compatible HTTP or Ollama  
**Role**: Generate, debug, and execute Python scripts

**Specifications**:
- **Local footprint**: ~7.5GB (Q8) only when `provider: ollama`; not loaded in cloud mode
- **Language Focus**: Python 3.11+
- **Inference Backend**: `llm.agents.coding` (cloud HTTP or Ollama with GPU offload)
- **Latency Target**: 1-3s for code generation

**Self-Correction Loop**:
```
1. User Request → Generate Script → Write to src/l6_agents/coding_agent/executor.py
2. Execute Script → Check for Errors
3. If Error:
   - Capture stderr + stdout
   - Send error context back to Qwen-Coder-7B
   - Regenerate script (loop_count++)
   - Max iterations: 3
4. If Success OR Max Iterations Reached → Return script + output
```

**Capabilities**:
```python
coding_agent_capabilities = {
    "code_generation": "Function signatures, classes, patterns",
    "error_recovery": "Fix syntax, logic, runtime errors",
    "tool_use": [
        "os.system() or subprocess for execution",
        "File read/write operations",
        "Package imports (limited to pre-installed)"
    ],
    "sandboxing": "Subprocess isolation with timeout (10s)",
    "output_capture": "Redirect stdout, stderr, return code"
}
```

**Sandbox Execution Strategy**:
```python
import subprocess
import tempfile
import sys

def sandbox_exec(script_code: str, timeout_sec: int = 10):
    """Execute Python script in isolated subprocess"""
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', 
            suffix='.py', 
            delete=False
        ) as f:
            f.write(script_code)
            temp_script = f.name
        
        result = subprocess.run(
            [sys.executable, temp_script],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            cwd="/tmp"  # Restricted working directory
        )
        
        return {
            "exit_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "success": result.returncode == 0
        }
    except subprocess.TimeoutExpired:
        return {"error": "Script exceeded 10s timeout"}
    except Exception as e:
        return {"error": str(e)}
```

#### 3.3.3 Browser Control Agent

**Component**: Browser Node  
**Libraries**: `browser-use` + `playwright`  
**Role**: Automate web browsing, form filling, data extraction

**Specifications**:
- **Browser Engine**: Chromium (headless=False for visibility)
- **Driver**: Playwright (cross-platform)
- **Memory Footprint**: ~500MB
- **Latency Target**: 2-5s per action (load page, click, extract text)
- **Headless Mode**: False (show browser for user observation)

**Capabilities**:
```python
browser_agent_capabilities = {
    "navigation": "Open URLs, back, forward, reload",
    "interaction": "Click, type, scroll, submit forms",
    "extraction": "Query selectors, text content, table parsing",
    "screenshot": "Take viewport screenshots for debugging",
    "cookie_handling": "Persist session cookies",
    "error_recovery": "Retry on stale elements, timeouts"
}
```

**Integration Pattern**:
```python
from browser_use import Agent
from playwright.async_api import async_playwright

async def browser_task(task_description: str):
    """
    Example: "Go to GitHub, search for 'rust ai agents', 
    and give me the top 3 repositories"
    """
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=False)
        page = await browser.new_page()
        
        agent = Agent(
            task_description=task_description,
            llm_model="qwen2.5-coder-7b",  # Fast model for navigation
            max_actions=20
        )
        
        result = await agent.run(page)
        
        # Log execution and take screenshot for observability
        await page.screenshot(path="/tmp/browser_final.png")
        await browser.close()
        
        return result
```

#### 3.3.4 OS Control Agent

**Component**: OS Automation Node  
**Libraries**: `applescript` via subprocess, `pyobjc` (optional)  
**Role**: Control Mac OS, launch applications, system queries

**Capabilities**:
```python
os_control_capabilities = {
    "launch_app": "osascript -e 'tell application...'",
    "file_operations": "Open, move, delete files via Finder",
    "system_info": "Query CPU, memory, disk usage",
    "clipboard": "Read/write clipboard content",
    "notifications": "Send macOS notifications"
}
```

**Example Implementation**:
```python
import subprocess

def os_control_execute(applescript_code: str):
    """Execute AppleScript for OS control"""
    try:
        result = subprocess.run(
            ["osascript", "-e", applescript_code],
            capture_output=True,
            text=True,
            timeout=10
        )
        return {
            "output": result.stdout,
            "error": result.stderr,
            "success": result.returncode == 0
        }
    except Exception as e:
        return {"error": str(e)}

# Example: Open Finder to specific directory
applescript = '''
tell application "Finder"
    open POSIX file "/Users/rishi/Documents"
    activate
end tell
'''
```

---

### 3.4 Memory & Persistence Layer (Phase 3)

#### 3.4.1 ChromaDB Configuration

**Database**: ChromaDB (persistent, embedded)  
**Location**: `data/chroma_db/`  
**Purpose**: Vector store for semantic search over chat history

**Schema**:
```python
import chromadb
from chromadb.utils import embedding_functions

# Embedded client (no server). The old chroma_db_impl="duckdb+parquet"
# setting was removed in Chroma 0.4.x — do not use it.
client = chromadb.PersistentClient(
    path="data/chroma_db",
    settings=chromadb.config.Settings(anonymized_telemetry=False),
)
embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

# Collection: chat_history
# - Embedding: sentence-transformers/all-MiniLM-L6-v2
# - Vectors: 384-dimension
# - Metadata: timestamp, agent, intent, user_profile_version
# - Retention: Last 50 conversations (auto-prune older ones)
client.get_or_create_collection("chat_history", embedding_function=embed_fn)

# Collection: execution_artifacts
# - Store: Code snippets, research findings, browser screenshots
# - Metadata: artifact_type, timestamp, related_query
# - TTL: 30 days auto-cleanup
client.get_or_create_collection("execution_artifacts", embedding_function=embed_fn)
```

**Retrieval Latency Target**: < 50ms for top-5 similarity search

#### 3.4.2 LlamaIndex Integration

**Framework**: LlamaIndex (formerly GPT-Index)  
**Library**: `llama-index`  
**Index Type**: Hierarchical Node Parser + Vector Store

**Configuration**:
```python
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from llama_index.vector_stores.chroma import ChromaVectorStore
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

# Watch Obsidian vault for markdown files
obsidian_path = "~/LocalAIAgent/data/obsidian_vault"

# Load documents
documents = SimpleDirectoryReader(
    input_dir=obsidian_path,
    recursive=True,
    required_exts=[".md"]
).load_data()

# Create index with Chroma vector store
embed_model = HuggingFaceEmbedding(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

vector_store = ChromaVectorStore(
    chroma_collection=chroma_db.get_or_create_collection("obsidian_docs")
)

index = VectorStoreIndex.from_documents(
    documents,
    embed_model=embed_model,
    vector_store=vector_store
)

# Query retriever
retriever = index.as_retriever(similarity_top_k=5)
results = retriever.retrieve("kubernetes deployment strategies")
```

#### 3.4.3 SQLite User Preferences

**Database**: `<repo>/data/sqlite/casper.db` (SQLITE_DB_PATH env)  
**Purpose**: Persistent user settings and learned preferences

**Schema**:
```sql
CREATE TABLE user_profile (
    id INTEGER PRIMARY KEY,
    preference_key TEXT UNIQUE,
    preference_value TEXT,
    data_type TEXT,  -- "string" | "int" | "json"
    last_updated TIMESTAMP
);

-- Example rows:
-- ("framework_preference", "React + TypeScript", "string", ...)
-- ("search_engine", "duckduckgo", "string", ...)
-- ("voice_speed", "1.0", "float", ...)
-- ("tts_voice", "af_sky", "string", ...)
-- ("model_quantization_preference", "q8", "string", ...)

CREATE TABLE task_history (
    id INTEGER PRIMARY KEY,
    task_description TEXT,
    agent_used TEXT,
    execution_time_ms INTEGER,
    success BOOLEAN,
    timestamp TIMESTAMP
);

CREATE TABLE learned_preferences (
    id INTEGER PRIMARY KEY,
    keyword TEXT,
    context_value TEXT,
    frequency INTEGER,
    last_used TIMESTAMP
);
-- Example: keyword="React", context_value="TypeScript", frequency=5
```

---

### 3.5 Output Pipeline (Phase 2)

#### 3.5.1 Text-to-Speech Engine

**Component**: Kokoro-MLX  
**Library**: `kokoro-mlx`  
**Role**: Stream text-to-speech output with natural prosody

**Specifications**:
- **Voice Package**: `af_sky` (natural-sounding female voice)
- **Sample Rate**: 24000 Hz (48kHz may be overkill; 24kHz for speed)
- **Quantization**: int8 on Apple Silicon (GPU acceleration)
- **Memory Footprint**: ~300MB (on-chip GPU if available)
- **Latency Target**: 200-500ms to first audio byte (streaming)
- **Output Device**: Mac speakers via `sounddevice` library

**Streaming Architecture**:
```python
from kokoro import Kokoro
import sounddevice as sd
import numpy as np

def stream_tts(text: str):
    """Stream TTS output to speakers in real-time"""
    kokoro = Kokoro(model='kokoro', voice='af_sky', lang='a')
    
    # Generate audio chunks (streaming)
    audio_generator = kokoro.tts(text, stream=True)
    
    # Buffer and playback in real-time
    sample_rate = 24000
    audio_buffer = []
    chunk_size = 2048  # Send to speaker every 2048 samples
    
    for chunk in audio_generator:
        audio_buffer.extend(chunk)
        
        if len(audio_buffer) >= chunk_size:
            # Play audio chunk non-blocking
            sd.play(
                np.array(audio_buffer[:chunk_size]),
                samplerate=sample_rate,
                blocking=False
            )
            audio_buffer = audio_buffer[chunk_size:]
    
    # Play remaining samples
    if audio_buffer:
        sd.play(np.array(audio_buffer), samplerate=sample_rate)
```

**Interruption Handling**:
- If user speaks during TTS, Silero VAD detects new speech
- Immediately stop playback and process new input
- Clear TTS buffer and transition to listening mode

---

## 4. Technology Stack Specification

### 4.1 Complete Bill of Materials

| Component | Technology | Version | License | RAM/Disk | Notes |
|-----------|-----------|---------|---------|----------|-------|
| **Audio Input** | openWakeWord | Latest | Apache-2.0 | <10MB | Custom phrase training |
| | Silero VAD | Latest | MIT | <10MB | Real-time frame processing |
| **Speech-to-Text** | Moonshine v2 | Latest | MIT | 200MB (RAM) / 500MB (Disk) | M-series optimized |
| **Text-to-Speech** | Kokoro-MLX | Latest | MIT | 300MB (GPU) | Streaming synthesis |
| **Orchestration** | LangGraph | ≥0.0.50 | MIT | Negligible | State machine graph |
| | Langchain | ≥0.1.0 | MIT | Negligible | Agent utilities |
| **Conversation Engine** | Groq `openai/gpt-oss-120b` (cloud default); Qwen3-8B local fallback | n/a / Q4 | OpenAI-compatible / Apache-2.0 | ~5.5GB only in local mode | Supervisor / conversational brain |
| **Reasoning Engine** | Groq `openai/gpt-oss-120b` (cloud default); DeepSeek-R1-14B local fallback | n/a / Q4 | OpenAI-compatible / MIT | ~9.0GB only in local mode | Research agent |
| **Coding Engine** | Groq `openai/gpt-oss-120b` (cloud default); Qwen 2.5-Coder-7B local fallback | n/a / Q8 | OpenAI-compatible / Apache-2.0 | ~7.5GB only in local mode | Code generation & debugging |
| **Memory & Search** | ChromaDB | ≥0.4.0 | Apache-2.0 | Varies | Vector database |
| | LlamaIndex | ≥0.9.0 | MIT | ~100MB | Document indexing |
| | SQLite | Built-in | Public Domain | <1MB | User preferences |
| **Browser Automation** | Playwright | ≥1.40.0 | Apache-2.0 | 500MB | Chromium control |
| | Browser-Use | Latest | MIT | Included | Task execution |
| | DuckDuckGo Search | `duckduckgo-search` | MIT | Negligible | Web search API |
| **LLM Runtime** | Ollama | Latest | MIT | Negligible | Model server |
| | llama.cpp | ≥b3008 | MIT | Negligible | Alternative inference |
| **Inference Framework** | PyTorch 2.x | ≥2.0.0 | BSD | ~2GB | Base tensor library |
| | Transformers | ≥4.36 | Apache-2.0 | Negligible | Model loading |
| **Audio I/O** | sounddevice | ≥0.4.6 | MIT | <10MB | Cross-platform audio |
| | librosa | ≥0.10.0 | ISC | ~20MB | Audio feature extraction |
| **Scripting** | Python | ≥3.11 | PSF | System | Main implementation language |

### 4.2 Memory Budget Breakdown

**Total Available**: 16GB RAM  
**Allocated Distribution** (local-mode baseline — with the cloud default, Ollama is idle at ~18MB and Casper RSS is ~1.7GB with no supervisor/coder/research model resident):

```
Operating System + Background Apps:    ~4GB   (25%)   macOS idle baseline
Always-On (wake word, VAD, STT, TTS):  ~1.5GB (9%)    Moonshine + Kokoro + embeddings
Ollama Server (idle):                  ~0.5GB (3%)
─────────────────────────────────────────────────
Subtotal (Always-On):                  ~6GB   (37%)
════════════════════════════════════════════════════

Qwen3-8B (supervisor, resident):      ~5.5GB (34%)
DeepSeek-R1-14B (research, when active): ~9GB (56%)
Qwen 2.5-Coder-7B (when active):        ~7.5GB (47%)
  ⚠️ CRITICAL: never load research + coder simultaneously — 9 + 7.5 = 16.5GB > 16GB.
  ⚠️ supervisor + coder = 13GB (ok); supervisor + research = 14.5GB (tight, prefer swap).

Supervisor keep_alive: 5m (resident hot path); coder/router/research keep_alive: 0
─────────────────────────────────────────────────
Headroom for:                           ~4-5GB (25-30%)
  - Browser-Use + Chromium (~500MB)
  - ChromaDB queries (~100MB)
  - Temp buffers for audio/tokens (~400MB)
```

> **Memory thresholds are PERCENT-based** (85% warn / 95% critical) in both
> `config/settings.yaml` and the LLD MemoryManager. Do not mix units (percent
> vs used-GB vs free-GB) across components.

**Model Swap Strategy**:
```
1. User says: "Write me a React component"
   → Supervisor (qwen3:8b) already resident (~5.5GB)
   → Classify intent: coding
   → Unload Supervisor (keep_alive=0)
   → Load Qwen2.5-Coder-7B (~7.5GB) ✓ Total: ~7.5GB
   → Execute coding task
   → Unload Coder model (keep_alive=0)

2. User says: "What's the latest in AI?"
   → Supervisor (qwen3:8b, ~5.5GB) routes to research
   → Unload Supervisor (keep_alive=0)
   → Load DeepSeek-R1-14B (~9GB) ✓ Total: ~9GB
   → Research + synthesize
   → Unload DeepSeek (keep_alive=0)
```

**Ollama Configuration for RAM Management**:
```bash
# Ollama runs NATIVE on the host (Metal GPU). Keep supervisor warm:
OLLAMA_KEEP_ALIVE=5m ollama serve

# Python: Explicit unload for swap-heavy models (coder/router)
import requests
requests.post("http://localhost:11434/api/generate", json={
    "model": "qwen2.5-coder",
    "keep_alive": 0  # Unload immediately
})
```

---

## 5. Latency & Performance Targets

### 5.1 End-to-End Latency Breakdown

**Total Voice-to-Voice Latency Target: 2-5 seconds (for typical tasks)**

```
┌─────────────────────────────────────────────────────────────┐
│              LATENCY BUDGET (milliseconds)                   │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│ Wake Word Detection        [openWakeWord]      500ms (1x)    │
│                                                              │
│ VAD Processing             [Silero VAD]         32ms (1x)    │
│                                                              │
│ Speech-to-Text             [Moonshine v2]      500ms (1x)    │
│   (assuming 5s audio; first token target ≤500ms)             │
│                                                              │
│ Smart Router Pre-Filter    [regex]              20ms (1x)    │
│                                                              │
│ Memory Retrieval           [ChromaDB/LlamaIdx]  50ms (1x)    │
│                                                              │
│ ─────────────────────────────────────────────────────────────│
│ SUBTOTAL (Before Agent, pre-filter path):      ~1100ms       │
│ ─────────────────────────────────────────────────────────────│
│                                                              │
│ AGENT EXECUTION (Varies by task)             1-4s            │
│   - Supervisor first tokens (14B Q4):    1-2s               │
│   - Research Node (DeepSeek-R1):    2-4s                    │
│   - Coding Node (Qwen-Coder):       3-5s                    │
│   - Browser Node (Playwright):      2-5s                    │
│   - OS Control (AppleScript):       500ms-1s                │
│                                                              │
│ ─────────────────────────────────────────────────────────────│
│                                                              │
│ Text-to-Speech Synthesis   [Kokoro-MLX]       300ms to     │
│   (first audio byte)                          first byte    │
│   (streaming during agent response)                         │
│                                                              │
│ ─────────────────────────────────────────────────────────────│
│ TOTAL (Simple Query, no LLM):   ~1.4s (pre-filter path)     │
│ TOTAL (Complex Task):           ~5s (including agent exec)  │
│ TOTAL (Research Query):         ~5s (including web search)  │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

> First-token promise (wake → first STT token): **≤ 500ms**. End-to-end
> voice-to-voice: **2-5s typical**. These match `config/settings.yaml`
> (`first_token_target`, `end_to_end_target`) and the LLD latency table.

### 5.2 Per-Component Performance Targets

| Component | Operation | Target Latency | Acceptable Range |
|-----------|-----------|-----------------|-----------------|
| openWakeWord | Detection | 500ms | 100-500ms |
| Silero VAD | Frame processing | 32ms | 20-100ms |
| Moonshine STT | Transcribe 5s audio (first token) | 500ms | 300-1000ms |
| Smart Router | Pre-filter (regex, no model) | 20ms | 5-50ms |
| ChromaDB | Top-5 similarity search | 50ms | 30-100ms |
| Qwen3-8B | Supervisor first tokens | 500ms | 300ms-1s |
| DeepSeek-R1-14B | Reasoning + token gen (research) | 2-4s | 1-5s |
| Qwen 2.5-Coder-7B | Code generation | 3-5s | 2-8s |
| Browser-Use | Page navigation + action | 2-5s | 1-10s |
| Kokoro-MLX | TTS stream (first byte) | 300ms | 100-500ms |

### 5.3 Graceful Degradation Under Memory Pressure

**Scenario**: RAM usage exceeds 14GB (approaching swap)

**Mitigation Strategy**:
```python
def monitor_memory_pressure():
    """Continuous memory monitoring"""
    import psutil
    
    while True:
        memory = psutil.virtual_memory()
        ram_used_gb = memory.used / (1024**3)
        ram_percent = memory.percent
        
        if ram_percent > 85:  # 13.6GB used
            logger.warning("High memory pressure detected")
            
            # Immediate actions:
            # 1. Unload all inactive models (keep_alive: 0)
            unload_inactive_models()
            
            # 2. Clear ChromaDB cache
            clear_cache(min_age_minutes=5)
            
            # 3. Pause new tasks
            pause_new_tasks()
            
            # 4. Force garbage collection
            gc.collect()
            
            # 5. Notify user
            speak("System memory is full. Processing current task.")
        
        elif ram_percent > 90:  # 14.4GB used
            logger.critical("Critical memory pressure")
            
            # Emergency: Kill least-critical processes
            kill_browser_tabs()
            force_unload_all_models()
            
            # Only process urgent voice input
            emergency_mode(allow_only=["research", "coding"])
        
        sleep(5)  # Check every 5 seconds
```

---

## 6. Debugging & Observability Strategy

### 6.1 Logging Architecture

**Logging Framework**: Python `logging` module with structured JSON output

**Log Levels**:
- **DEBUG**: Token-by-token LLM output, frame-level audio processing
- **INFO**: Task starts, routing decisions, model loads/unloads
- **WARNING**: Fallback activations, performance degradation
- **ERROR**: Failures, exceptions, user-facing issues
- **CRITICAL**: Memory pressure, system shutdown events

**Log Destinations**:
```python
import logging
import json
from logging.handlers import RotatingFileHandler
from datetime import datetime

# Configure structured logging
log_config = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.jsonlogger.JsonFormatter",
            "format": "%(timestamp)s %(level)s %(name)s %(message)s"
        },
        "detailed": {
            "format": "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s"
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "detailed",
            "level": "INFO"
        },
        "file_json": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": "sandbox/logs/casper_execution.jsonl",
            "formatter": "json",
            "level": "DEBUG",
            "maxBytes": 52428800,  # 50MB rotation
            "backupCount": 5
        },
        "file_errors": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": "sandbox/logs/casper_errors.log",
            "formatter": "detailed",
            "level": "ERROR",
            "maxBytes": 10485760,  # 10MB rotation
            "backupCount": 3
        }
    },
    "root": {
        "level": "DEBUG",
        "handlers": ["console", "file_json", "file_errors"]
    }
}
```

**Log Retention Policy**:
- **Debug logs**: 7 days (rotation)
- **Error logs**: 30 days (rotation)
- **Execution traces**: 90 days (archived)

### 6.2 Execution Tracing

**Purpose**: Record every decision point, timing, and resource usage

**Trace Schema**:
```python
@dataclass
class ExecutionTrace:
    """Record of a single system operation"""
    timestamp: datetime
    trace_id: str  # UUID for correlating related operations
    operation: str  # e.g., "stt_inference", "intent_routing", "model_load"
    component: str  # e.g., "moonshine", "langraph", "ollama"
    duration_ms: float
    success: bool
    error_message: str | None
    metadata: dict  # context-specific data
    
# Example logged trace:
trace = ExecutionTrace(
    timestamp=datetime.now(),
    trace_id="uuid-12345",
    operation="stt_inference",
    component="moonshine_v2",
    duration_ms=145.2,
    success=True,
    error_message=None,
    metadata={
        "audio_duration_ms": 8500,
        "confidence": 0.98,
        "language": "en",
        "quantization": "int8"
    }
)

logger.info("STT operation completed", extra=trace.to_dict())
```

**Real-Time Trace Dashboard** (Optional):
- Stream logs to local web server (Flask)
- Display real-time execution timeline
- Show active models in memory
- Alert on performance anomalies

### 6.3 Performance Monitoring

**Metrics Tracked**:
```python
class PerformanceMetrics:
    """System-wide performance counters"""
    
    # Latency metrics (percentiles)
    stt_latency_p50: float  # Median STT latency
    stt_latency_p95: float  # 95th percentile
    stt_latency_p99: float  # 99th percentile
    
    intent_routing_latency_ms: float
    
    model_load_time_ms: dict  # {"deepseek-r1": 2500, "qwen": 1800}
    model_inference_tokens_per_sec: dict
    
    memory_usage_samples: list[tuple[datetime, float]]  # [(timestamp, gb_used)]
    memory_swap_events: int  # Count of swap page faults
    
    error_rate_percent: float  # (errors / total_operations) * 100
    fallback_activations: int  # Count of fallback code paths taken
    
    browser_page_load_ms: float  # Average page load time
    browser_action_latency_ms: float  # Click, type, etc.
    
    # Business metrics
    tasks_completed: int
    tasks_failed: int
    avg_task_duration_ms: float
```

**Monitoring Interval**: 
- Collect metrics every 10 seconds
- Aggregate into 1-minute summaries
- Daily/weekly reports auto-generated

### 6.4 Error & Exception Handling

**Exception Types & Recovery**:

| Exception | Component | Recovery Strategy |
|-----------|-----------|------------------|
| `STTConfidenceLow` | Moonshine | Re-transcribe with base model, or ask user to repeat |
| `IntentAmbiguous` | Supervisor | Ask clarifying question: "Did you mean X or Y?" |
| `ModelLoadTimeout` | Ollama | Check disk space, retry after 5s, fallback to lighter model |
| `RAMExhaustion` | Memory Manager | Emergency unload non-critical models, pause new tasks |
| `BrowserTimeout` | Playwright | Retry navigation, take screenshot for debugging |
| `CodeSandboxError` | Coding Node | Re-prompt with error context, increment correction loop |
| `DuckDuckGoAPIError` | Research Node | Fallback to cached results or summarize available context |
| `AppleScriptError` | OS Control | Gracefully inform user, suggest workaround |

**Retry Policies**:
```python
def retry_with_backoff(
    func,
    max_retries: int = 3,
    backoff_base: float = 2.0,
    exception_types: tuple = (Exception,)
):
    """
    Retry a function with exponential backoff
    Retry delays: 1s, 2s, 4s
    """
    for attempt in range(max_retries):
        try:
            return func()
        except exception_types as e:
            if attempt == max_retries - 1:
                logger.error(f"Exhausted retries for {func.__name__}")
                raise
            
            wait_time = backoff_base ** attempt
            logger.warning(
                f"Attempt {attempt+1} failed, retrying in {wait_time}s",
                exc_info=e
            )
            sleep(wait_time)
```

### 6.5 Observability Integration Points

**Checkpoints for Observability**:

1. **Wake Word Detection**
   - Log: Phrase detected, confidence score
   - Action: Emit "system_activated" event

2. **STT Pipeline**
   - Log: Transcription, confidence, alternative interpretations
   - Trace: Audio chunk processing, latency

3. **Routing Decision**
   - Log: Classified intent, confidence, selected agent(s)
   - Trace: Intent classification reasoning

4. **Model Loading**
   - Log: Model name, quantization, loaded size, time
   - Trace: Peak RAM usage during load

5. **Agent Execution**
   - Log: Agent type, task description, subtask milestones
   - Trace: Each token generated, tool calls
   - Screenshot: Browser state (if applicable)

6. **Response Streaming**
   - Log: Token count, generation speed (tokens/sec)
   - Trace: Time to first token, streaming duration

7. **TTS Playback**
   - Log: Text length, voice selected, audio duration
   - Trace: Audio chunk delivery to speakers

8. **Memory Events**
   - Log: Model unloads, cache clears, RAM usage peaks
   - Alert: Threshold crossings (85%, 90%, 95% RAM)

---

## 7. Phase-by-Phase Implementation Blueprint

### Phase 1: Environment Setup & Core Brain Installation

**Duration**: 2-3 hours  
**Deliverables**: Virtual environment, models downloaded, infrastructure ready

**Steps**:
1. Create project folder structure
2. Initialize Python virtual environment (3.11+)
3. Install base dependencies (pip packages)
4. Pull LLM models to disk via Ollama
5. Verify model integrity and quantization

**Success Criteria**:
- `python -c "import langgraph, langchain"` succeeds
- `ollama list` shows 2+ models present
- `~/.ollama/models/` contains 16GB+ of model weights

---

### Phase 2: Audio Pipeline Setup

**Duration**: 4-5 hours  
**Deliverables**: STT ↔ TTS working, real-time audio processing

**Steps**:
1. Install audio libraries (sounddevice, librosa, etc.)
2. Implement openWakeWord listener loop
3. Integrate Silero VAD frame processor
4. Connect Moonshine v2 STT engine
5. Test transcription quality on various accents/noise levels
6. Implement Kokoro-MLX TTS streaming
7. Wire TTS output to Mac speakers
8. End-to-end test: "Hello" (spoken) → "Hello" (transcribed) → TTS playback

**Success Criteria**:
- Audio input captured at 16kHz
- STT latency < 500ms (first token) for up to 5s audio
- TTS streaming begins within 300ms
- No audio dropout or glitches

---

### Phase 3: LangGraph Orchestration & Memory

**Duration**: 6-7 hours  
**Deliverables**: Router working, memory layer functional

**Steps**:
1. Define CasperState TypedDict and graph schema
2. Build Supervisor Node with intent classification
3. Implement ChromaDB vector store setup
4. Connect LlamaIndex to Obsidian vault
5. Create SQLite preferences database
6. Wire memory retrieval into Supervisor context
7. Test routing: various intents → correct agent selection
8. Verify memory persistence across sessions

**Success Criteria**:
- Intent routing accuracy > 90% on test prompts
- Memory retrieval < 50ms for top-5 results
- No data loss on system restart

---

### Phase 4: Intelligence Layer (Agents)

**Duration**: 10-12 hours  
**Deliverables**: All 4 agent nodes functional

**Research Agent** (3-4 hours):
1. Set up DeepSeek-R1-14B model loading in Ollama
2. Integrate duckduckgo-search library
3. Implement reasoning chain prompting
4. Test web search + synthesis workflow
5. Verify source attribution

**Coding Agent** (3-4 hours):
1. Load Qwen 2.5-Coder-7B model
2. Implement sandbox execution (subprocess isolation)
3. Build self-correction loop (error capture + retry)
4. Test on various coding tasks
5. Verify timeout and safety mechanisms

**Browser Agent** (2-3 hours):
1. Install Playwright and Browser-Use
2. Implement task-based navigation
3. Test on common websites (forms, tables, links)
4. Capture screenshots for debugging

**OS Control Agent** (1-2 hours):
1. Wrap AppleScript execution
2. Test Finder operations, app launches
3. Implement safety checks

**Success Criteria**:
- Each agent successfully executes assigned task types
- Self-correction loop resolves 80%+ of errors
- No unintended file deletions or system damage

---

### Phase 5: Browser & System Automation

**Duration**: 3-4 hours  
**Deliverables**: Browser headless mode control, AppleScript integration

**Steps**:
1. Configure Playwright Chromium launch (headless=false)
2. Test visual feedback during browser tasks
3. Implement cookie/session persistence
4. Wire AppleScript control wrapper
5. Test OS automation workflows

**Success Criteria**:
- Browser window appears during task execution
- Form filling and data extraction work correctly
- AppleScript commands execute reliably

---

### Phase 6: Wake-Word Integration & Deployment

**Duration**: 2-3 hours  
**Deliverables**: Always-on daemon, background activation

**Steps**:
1. Implement openWakeWord always-on listener
2. Create main.py entry point (background daemon)
3. Implement model load/unload triggers
4. Test wake-word phrase recognition
5. Verify system returns to low-CPU standby
6. Create launch agent for macOS startup
7. Document customization for custom wake phrase

**Success Criteria**:
- Wake-word detection < 1% CPU in standby mode
- System responsive within 1s of activation
- Graceful shutdown on exit

---

## 8. Risk Mitigation & Contingency Plans

### 8.1 Known Risks

| Risk | Impact | Mitigation Strategy |
|------|--------|-------------------|
| **RAM Exhaustion** | System swap, extreme slowdown | Pre-emptive model unloading, memory monitoring |
| **Model Inference Timeout** | Hung agent, no response | Per-agent timeout (10-15s), auto-recovery |
| **STT Misrecognition** | Wrong task executed | Confidence threshold + fallback questioning |
| **Chromium Crash** | Browser tasks fail | Automatic restart, retry logic |
| **Ollama Server Crash** | All LLM inference fails | Systemd auto-restart, fallback to llama.cpp |
| **Obsidian Sync Lag** | Stale memory retrieval | Manual refresh command, background sync queue |
| **Network Disruption** | Web search fails | Cached snippets fallback, local-only mode |
| **Model Quantization Issues** | Accuracy degradation | A/B test quantization levels, fallback to fp16 |

### 8.2 Fallback Strategies

**STT Confidence Too Low**:
```
→ "I didn't catch that. Could you repeat?"
→ If repeated input also low confidence:
→ Switch to manual text input mode
```

**Ollama Model Load Fails**:
```
→ Retry after 5 seconds
→ If still fails:
→ Fall back to llama.cpp backend
→ Alert user: "Using lighter model variant"
```

**Browser Automation Timeout**:
```
→ Take screenshot at timeout point
→ Log browser state and error
→ Retry up to 2 times
→ If still fails:
→ Report what went wrong to user
→ Suggest manual completion
```

**Memory Pressure Critical (>95%)**:
```
→ Emergency mode activated
→ Unload ALL non-essential models
→ Only accept voice input for critical tasks
→ Disable browser/research agents temporarily
→ Prompt user: "System needs a restart"
```

---

## 9. Configuration & Customization

### 9.1 Environment Variables

Create `.env` file in project root (template: `cp .env.example .env`):
```bash
# --- Backend ---
BACKEND_HOST=127.0.0.1
BACKEND_PORT=8000
WEBUI_PORT=8080

# --- Ollama (local model server, runs NATIVE on the host for Metal GPU) ---
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL_SUPERVISOR=qwen3:8b
OLLAMA_MODEL_CODER=qwen2.5-coder:7b
OLLAMA_MODEL_RESEARCH=deepseek-r1:14b
OLLAMA_MODEL_ROUTER=qwen2.5-instruct:7b
OLLAMA_KEEP_ALIVE=5m

# --- ChromaDB (embedded PersistentClient — no server) ---
CHROMA_PERSIST_DIR=data/chroma_db

# --- SQLite (preferences + task history) ---
SQLITE_DB_PATH=data/sqlite/casper.db

# --- Obsidian vault ---
OBSIDIAN_VAULT_PATH=data/obsidian_vault

# --- LiveKit (self-hosted SFU, Apache-2.0; brew install livekit) ---
LIVEKIT_URL=ws://127.0.0.1:7880
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=devsecret

# --- Logging ---
LOG_LEVEL=INFO
LOG_DIR=sandbox/logs
```

> Full variable list lives in `.env.example` at the repo root (single source of truth).

### 9.2 Model Customization

**Switch to Faster (Smaller) Models**:
```bash
# Use 7B models for faster inference (trade accuracy)
RESEARCH_MODEL=qwen2.5:7b
SUPERVISOR_MODEL=qwen3:4b       # lighter supervisor (optional swap; default is qwen3:8b)
ROUTER_MODEL=qwen2.5-instruct:3b       # very fast routing (optional)
CODING_MODEL=deepseek-coder:6.7b
```

**Switch to Higher Quantization (More RAM, Better Quality)**:
```bash
# Use fp16 (float16) for max accuracy
DEFAULT_QUANTIZATION=f16
# Use Q5_K_M for balanced performance
DEFAULT_QUANTIZATION=q5_k_m
```

**Custom Wake Phrase**:
```python
# Edit src/l2_speech/wake_word_detector.py (canonical location)
microphone_listener = openWakeWord(
    phrase="Hey Computer",  # Your custom phrase
    sensitivity=0.80,
    sample_rate=16000
)
```

---

## 10. Success Metrics & Acceptance Criteria

### 10.1 Functional Acceptance Criteria

- [ ] Wake word ("Hey Jarvis") triggers system activation
- [ ] STT transcription accuracy > 95% for clear speech
- [ ] Intent classification success rate > 90%
- [ ] Research agent produces cited, factual responses
- [ ] Coding agent generates executable Python scripts
- [ ] Browser agent successfully navigates and extracts data
- [ ] OS control agent executes AppleScript commands
- [ ] TTS output is clear and natural-sounding
- [ ] Memory persists across sessions
- [ ] User preferences are learned and applied

### 10.2 Performance Acceptance Criteria

- [ ] Wake-to-first-STT-token latency < 500ms
- [ ] Voice-to-response latency 2-5s (for typical tasks)
- [ ] STT latency < 500ms (first token)
- [ ] Smart Router pre-filter latency < 50ms
- [ ] TTS first-audio-byte latency < 300ms
- [ ] Memory usage stays below 15.2GB (95%) under nominal load
- [ ] No memory swap (RAM usage < 13.6GB / 85% typical)
- [ ] System responsive even under high load

### 10.3 Reliability Acceptance Criteria

- [ ] 99%+ uptime during active use sessions
- [ ] Graceful recovery from model timeout
- [ ] No data loss on unexpected shutdown
- [ ] Error logging captures all failures for debugging
- [ ] Fallback mechanisms activate correctly
- [ ] System state recoverable from crash logs

### 10.4 Observability Acceptance Criteria

- [ ] All major operations are logged (JSON format)
- [ ] Execution traces correlate related operations (trace IDs)
- [ ] Performance metrics collected and aggregated
- [ ] Errors include full stack traces
- [ ] Real-time memory monitoring active
- [ ] Latency metrics tracked and alerted

---

## 11. Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-08-18 | Rishi | Initial HLD - all 6 phases |

---

## Appendix A: Glossary

- **HLD**: High-Level Architectural Design
- **STT**: Speech-to-Text
- **TTS**: Text-to-Speech
- **VAD**: Voice Activity Detection
- **RAG**: Retrieval-Augmented Generation
- **Q4/Q8**: 4-bit and 8-bit quantization schemes (trade size for quality)
- **Ollama**: Local LLM serving tool
- **LangGraph**: State machine graph framework for orchestration
- **ChromaDB**: Vector database for semantic search
- **LlamaIndex**: Document indexing and retrieval framework
- **Playwright**: Browser automation library
- **AppleScript**: macOS scripting language for system control
- **Sandbox**: Isolated subprocess for safe code execution

---

## Appendix B: Critical Decision Log

**Decision 1: Model Selection**
- **Choice**: DeepSeek-R1-14B (Research) + Qwen 2.5-Coder-7B (Coding)
- **Rationale**: Balance of reasoning quality, code generation capability, and 16GB RAM constraint
- **Alternative Considered**: Llama 2 70B (too large), Mistral 7B (weaker reasoning)

**Decision 2: Quantization Strategy**
- **Choice**: Q4 for Research, Q8 for Coding, Q8 for Supervisor
- **Rationale**: Q4 saves ~2GB but maintains accuracy; Q8 needed for code precision
- **Trade-off**: Slightly slower inference vs. RAM savings

**Decision 3: Always-On vs. Manual Activation**
- **Choice**: Always-on listening with openWakeWord (< 1% CPU)
- **Rationale**: Conversational UX ("Hey Jarvis") better than button press
- **Risk Mitigation**: Custom phrase reduces false positives

**Decision 4: Local vs. Cloud Models**
- **Choice**: 100% local (no external API calls)
- **Rationale**: Privacy, latency, offline capability
- **Trade-off**: Higher local compute cost, model limitations vs. GPT-4

---

## Appendix C: Future Enhancements (Out of Scope)

- Multi-turn conversation with context retention across days
- Plugin system for custom agents
- Mobile client (iOS) with local sync
- Multi-user profiles with separate preferences
- Continuous learning from user feedback
- Integration with third-party services (Slack, email, etc.)
- Advanced RAG with semantic chunking
- Real-time speech-to-speech (no intermediate text)

