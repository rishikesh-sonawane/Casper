# CASPER Architecture - Extracted Diagram Structure

## 📊 Overview
This document contains all extracted components, layers, and connections from the **CASPER.drawio.svg** diagram.

- **Total Components**: 65
- **Total Connections**: 17
- **Diagram Focus**: Conversational Agentic AI System (CASPER)

---

## 🏗️ Architecture Layers

### Layer 1: User Interface & Input
- **SIMPLE SOOTHING FRONTEND WITH AUDIO VISUALISER** - Frontend interface with audio visualization
- **Speak or Type** - User input method (voice or text)
- **Speak or Type A QUESTION** - User query input

### Layer 2: Speech Processing Pipeline (The Ears)
- **SPEECH BACKEND** - Central speech processing hub
  - **EARSASR - Speech to Text** → **Moonshine v2** (ASR engine)
  - **AUTOMATIC SPEECH RECOGNITION** (component)
  - **NOISE CLEANING** (background noise filtering)
  - **NATURAL LANGUAGE PROCESSING (NLP) and NLU**

### Layer 3: Core Intelligence (The Brain)
- **THE BRAIN** - LLM Engine
  - Links to: **AI Models LIKE qwen2.5-instruct:7b**
- **BRAINNLU & Reasoning**
  - **DeepSeek-R1-Distill-Qwen-14B** (for Research)
  - **Qwen 2.5 Coder 7B Instruct** (for Coding)

### Layer 4: Routing & Orchestration
- **Smart Routing (The Gatekeeper)** - Intelligent request router
  - Routes to: **Supervisor Agent**
  - Splits requests among specialized agents
- **Speak or Type** → **Smart Routing (The Gatekeeper)** → **Supervisor Agent**

### Layer 5: Agentic AI System (The Specialists)
- **THE AGENTIC PART** - Container for specialized agents
- **Research** - Deep research agent
- **Coding** - Code execution agent
- **Mac Control** - System control agent
- **Browser Control** - Web automation agent

### Layer 6: Knowledge & Memory Management
- **MEMORYContext & State Management**
  - **LangGraph + ChromaDB** (working memory + vector store)
  - **LlamaIndex + Local Python Sandbox** (document retrieval + code execution)
- **LlamaIndex** → **DeepSeek** (retrieve and analyze)

### Layer 7: Output & Synthesis (The Mouth)
- **MOUTHTTS - Text to Speech**
- **Kokoro-82M or Bark** (TTS engines)
- **NATURAL LANGUAGE GENERATION (NLG) AND TEXT-TO-SPEECH (TTS)**

### Layer 8: Infrastructure & Tools
- **DIALOG MANAGEMENT** (conversation state tracking)
- **THE MODEL ENGINE**
  - **Ollama** (local LLM runtime)
- **The Code Framework**
  - **LangChain or LlamaIndex+Anaconda or Venv**
  - **lmstudio.AI OR Open WebUI** (UI for model management)
- **Orchestration** → **LiveKit Agents Framework**

### Layer 9: Search & Data Tools
- **DuckDuckGo Python API** (web search)
- **USES A FREE LOCAL SEARCHTOOL LIKE DDG** (local search integration)

---

## 🔗 Data Flow & Connections

### User Input Flow
```
Speak or Type (User Input)
    ↓
Smart Routing (The Gatekeeper)
    ↓
Supervisor Agent (Decision Maker)
```

### Research Query Flow
```
Speak or Type A QUESTION
    ↓
DEEP RESEARCHER
    ↓
Q1, Q2, Q3 (Sub-questions)
    ↓
DuckDuckGo Python API / Local Search Tools
    ↓
LlamaIndex (Knowledge Indexing)
    ↓
DeepSeek (Analysis & Synthesis)
```

### Speech Recognition Flow
```
SIMPLE SOOTHING FRONTEND WITH AUDIO VISUALISER
    ↓
SPEECH BACKEND
    ├─→ AUTOMATIC SPEECH RECOGNITION
    ├─→ NOISE CLEANING
    └─→ NATURAL LANGUAGE PROCESSING (NLP) and NLU
```

### Brain/Model Selection Flow
```
THE BRAIN
    ↓
AI Models LIKE qwen2.5-instruct:7b
```

### Model Engine Flow
```
THE MODEL ENGINE
    ↓
Ollama (Local LLM Runtime)
```

### Framework Configuration Flow
```
The Code Framework
    ↓
LangChain or LlamaIndex+Anaconda or Venv
```

### Memory & State Flow
```
MEMORYContext & State Management
    ├─→ LangGraph + ChromaDB
    └─→ LlamaIndex + Local Python Sandbox
```

### Orchestration Flow
```
Orchestration
    ↓
LiveKit Agents Framework
```

---

## 🎯 Key Components by Function

### Speech Processing (Ears 🎙️)
- **Moonshine v2** - ASR (Speech-to-Text)
- **OpenAI Whisper** - Alternative ASR
- **Noise Cleaning** - Ambient noise filtering
- **Silero VAD** - Voice Activity Detection

### Language Understanding (Brain 🧠)
- **DeepSeek-R1-Distill-Qwen-14B** - Reasoning & Research
- **Qwen 2.5 Coder 7B Instruct** - Code Generation
- **Natural Language Processing (NLP) and NLU** - Text analysis

### State Management (Memory 💾)
- **LangGraph** - Workflow orchestration
- **ChromaDB** - Vector database for embeddings
- **LlamaIndex** - Document retrieval & indexing

### Audio Output (Mouth 🗣️)
- **Kokoro-82M** - Efficient TTS (82M parameters)
- **Bark** - Alternative TTS engine

### Specialized Agents (Workers)
- **Research Agent** - Deep research with RAG
- **Coding Agent** - Code execution in sandbox
- **Mac Control Agent** - System automation
- **Browser Control Agent** - Web automation

### Execution Environments
- **Local Python Sandbox** - Safe code execution
- **Ollama** - Local LLM runtime
- **LiveKit Agents Framework** - Agent orchestration
- **Browser-Use / Playwright** - Browser automation

### External Tools
- **DuckDuckGo Python API** - Web search
- **SearXNG** - Alternative search engine
- **Obsidian Integration** - Knowledge management
- **MCP (Model Context Protocol)** - Data source integration

---

## 📋 Component Categories

### Essential Elements
1. **EARSASR - Speech to Text** - Input conversion
2. **BRAINNLU & Reasoning** - Core intelligence
3. **MEMORYContext & State Management** - State tracking
4. **DIALOG MANAGEMENT** - Conversation flow
5. **NATURAL LANGUAGE GENERATION (NLG) AND TEXT-TO-SPEECH (TTS)** - Output synthesis

### The Conversation Part
- Speech Backend
- Natural Language Processing
- Dialog Management
- Response Generation

### The Agentic Part
- Smart Routing (The Gatekeeper)
- Supervisor Agent
- Research Agent
- Coding Agent
- Mac Control Agent
- Browser Control Agent

### Supporting Infrastructure
- THE MODEL ENGINE (Ollama)
- The Code Framework (LangChain/LlamaIndex)
- Orchestration (LiveKit)
- Knowledge Management (LlamaIndex + ChromaDB)

---

## 🔍 Connection Details

| Source | Target | Connection Type | Notes |
|--------|--------|-----------------|-------|
| SIMPLE SOOTHING FRONTEND | SPEECH BACKEND | Audio Input | Frontend feeds audio to backend |
| SPEECH BACKEND | AUTOMATIC SPEECH RECOGNITION | Processing | ASR component in pipeline |
| SPEECH BACKEND | NOISE CLEANING | Processing | Noise filter in pipeline |
| SPEECH BACKEND | NLP and NLU | Processing | Language understanding |
| EARSASR - Speech to Text | Moonshine v2 | Implementation | Uses Moonshine as ASR engine |
| THE BRAIN | AI Models (qwen2.5-instruct) | Uses | LLM selection for brain |
| THE MODEL ENGINE | Ollama | Implementation | Ollama as runtime |
| The Code Framework | LangChain/LlamaIndex | Uses | Framework for orchestration |
| MEMORYContext & State | LangGraph + ChromaDB | Uses | Memory systems |
| LlamaIndex | DeepSeek | Feeds Data | Document retrieval to analysis |
| Orchestration | LiveKit Agents | Uses | Agent framework |
| Speak or Type | Smart Routing | Routes | User input to router |
| Smart Routing | Supervisor Agent | Routes | Router to supervisor |
| Speak or Type A QUESTION | DEEP RESEARCHER | Routes | Question to research agent |
| DEEP RESEARCHER | Q1, Q2, Q3 | Breaks Down | Query decomposition |
| BRAINNLU & Reasoning | DeepSeek-R1 + Qwen Coder | Uses | Dual brain selection |

---

## 🎓 Architecture Principles

### The 5 Essential Elements (Voice AI)
1. **The Ears (ASR)** - Speech Recognition
   - Choice: OpenAI Whisper (Base/Small)
   - Implementation: Moonshine v2

2. **The Brain (NLU & Reasoning)**
   - Choice: DeepSeek-R1-Distill-Qwen-14B (Research)
   - Choice: Qwen 2.5 Coder 7B (Coding)

3. **The Memory (Context & State)**
   - LangGraph (workflow orchestration)
   - ChromaDB (vector database)

4. **The Hands (Fulfillment & Execution)**
   - LlamaIndex (document retrieval)
   - Local Python Sandbox (code execution)

5. **The Mouth (TTS)**
   - Kokoro-82M (efficient, open-source)
   - Alternative: Bark

### The 4 Missing Pillars (Production Requirements)
1. **True Full-Duplex Streaming** - Concurrent audio in/out
2. **VAD (Voice Activity Detection)** - Silero VAD for wake detection
3. **Barge-In (Interruption Handling)** - Allow user to interrupt AI
4. **Async Queue Management** - asyncio for non-blocking operations

### Design Patterns
- **Smart Routing** - Function calling for agent selection
- **RAG (Retrieval-Augmented Generation)** - Context-aware responses
- **Self-Correction Loop** - Agent feedback and improvement
- **Plug-and-Play Tools** - Extensible agent capabilities
- **Semantic Memory** - Obsidian vault integration

---

## 📝 Notes

### Technology Stack Summary
- **LLM Runtime**: Ollama
- **LLMs**: DeepSeek-R1-14B, Qwen 2.5 Coder 7B
- **Orchestration**: LangGraph
- **Memory**: ChromaDB, LlamaIndex
- **Voice In**: Whisper/Moonshine
- **Voice Out**: Kokoro-82M/Bark
- **Browser Control**: Browser-Use/Playwright
- **Search**: DuckDuckGo API/SearXNG
- **Framework**: LangChain/LlamaIndex

### Agent Capabilities
- Research (with web search & document indexing)
- Coding (with sandbox execution & self-correction)
- Mac Control (AppleScript/system commands)
- Browser Control (visual automation)
- Long-form conversation (with context management)
- Memory integration (Obsidian vault)

### Open Source Strategy
- All components are open-source (MIT, Apache 2.0, etc.)
- Local-first architecture (no external dependencies)
- Runs entirely on Mac (16GB RAM unified architecture)
- MCP integration for extended data sources

