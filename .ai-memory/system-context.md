## Current as-built context (2026-11-20) — authoritative
The historical blueprint below is retained for provenance; where it conflicts with this section, **this section and the code win**.

- **Mission**: local-first personal assistant with fast cloud reasoning and local speech/memory/execution. Speech (Moonshine STT, Kokoro TTS), memory (Obsidian + Chroma + SQLite), and sandbox execution stay on-device; LLM calls go to the configured provider (Groq `openai/gpt-oss-120b` by default, Ollama selectable).
- **Persona requirement**: concise, sharp, calm, subtly witty; no generic AI disclaimers; treat the user as a capable partner. Known name: **Rishi**; addressed as **“sir”** (`ui.address_style`, a form of address only — never stored as the name).
- **Startup greeting**: randomized, config-driven, time-aware pools in `ui.greetings` (default + morning/afternoon/late-night buckets); never the same greeting twice in a row; `ui.greeting_template` is the fallback.
- **Agents**: supervisor dispatch → coding / research / browser / mac-control / memory; specialists use `llm.agents.*` (Groq default, Ollama fallback by config). Research has source links, confidence, multi-entity decomposition, and obsidian-backed threads. Coding saves downloadable script artifacts + run history.
- **Memory**: 8-turn session buffer, trusted user facts in Obsidian, research threads in `Research Threads.md`, daily session logs rolled into weekly/monthly summaries with ranked retrieval. Old assistant turns and summaries are untrusted background; only explicit user facts are authoritative.
- **Voice**: VAD endpointing + short-utterance guard, barge-in, chunked Kokoro audio, typed text-only, spoken coding summary. Autoplay-safe greeting is spoken on first mic/always-on gesture.
- **Reliability**: uvicorn force-exits after bounded graceful shutdown; long-term rollups are deferred to startup. No local fallback / no cross-provider failover.
- **Open roadmap**: Qwen3-TTS voice upgrade, custom wake word, SmartTurn endpointing, stage latency instrumentation, browser/mac hardening.

------------------------------

## 🛠️ Official System Architecture Map (historical blueprint)
Before you write the first line of code, this is how your data flows through your Mac's hardware. Every single tool below is open-source, local, and free.
```
         [ USER VOICE INPUT ]                  [ USER TEXT INPUT ]
                 │                                    │
                 ▼                                    │
    Tier 1: openWakeWord (0% CPU)                    │
                 │                                    │
                 ▼                                    │
   Tier 2: Silero VAD (Noise Filter)                  │
                 │                                    │
                 ▼                                    │
       Moonshine v2 STT (Ears)                        │
                 │                                    │
                 └─────────────────┬──────────────────┘
                                   │ (Clean Text Command)
                                   ▼
                       LangGraph Router (Conductor) ◄──► ChromaDB & Obsidian (Memory)
                                   │
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
  [ Research Agent ]        [ Coding Agent ]         [ OS / Browser Control ]
  DeepSeek-R1 (14B)         Qwen 2.5 Coder (7B)      Browser-Use (Playwright)
  DuckDuckGo Scraping       Subprocess Execution      AppleScript Control
         │                         │                         │
         └─────────────────────────┼─────────────────────────┘
                                   │ (Token-by-Token Text Output)
                                   ▼
                       Kokoro-MLX (Mouth Stream)
                                   │
                                   ▼
                             [ MAC SPEAKERS ]
```
------------------------------
## 📦 The Master Technology Stack Selection
Here is the exact software portfolio we have chosen based on your 16GB Mac hardware profile:

| Component | Selected Technology | Licensing | Local Resource Footprint |
|---|---|---|---|
| Wake Word Engine | openWakeWord | Apache-2.0 | < 1% CPU |
| Voice Activity (VAD) | Silero VAD | MIT | < 10MB RAM |
| Speech-to-Text (STT) | Moonshine v2 | MIT | ~200MB RAM |
| Orchestration Core | LangGraph | MIT | Negligible |
| Reasoning Engine | DeepSeek-R1-Distill-Qwen-14B (Q4) | MIT | ~9.0GB RAM |
| Coding Engine | Qwen 2.5 Coder 7B Instruct (Q8) | Apache-2.0 | ~7.5GB RAM |
| File / Knowledge Index | LlamaIndex + ChromaDB | MIT | Varies on data size |
| Browser Control | Browser-Use + Playwright | MIT | ~500MB RAM |
| Text-to-Speech (TTS) | Kokoro-MLX | MIT | ~300MB RAM (On-Chip) |

------------------------------
## 🗺️ Six-Phase Complete Implementation Blueprint
Follow these phases sequentially to build your system. Each phase builds a standalone, testable brick.
## 🏗️ Phase 1: Environment Setup & Core Brain Installation
This step establishes your isolated sandbox environment and downloads the open weights models.

* Step 1.1: Open your Mac Terminal and initialize your folder structure:

mkdir -p ~/LocalAIAgent/src/tools ~/LocalAIAgent/data/obsidian_vault
cd ~/LocalAIAgent

* Step 1.2: Initialize your isolated virtual environment and activate it:

python3 -m venv ai_env
source ai_env/bin/activate

* Step 1.3: Install the base system toolkits and Python frameworks:

brew install portaudio ffmpeg
pip install --upgrade pip setuptools wheel
pip install langgraph langchain-community llama-index chromadb ollama

* Step 1.4: Launch Ollama and pull your specialized brains (conversation, coding, research):

ollama pull qwen3:8b
ollama pull qwen2.5-coder:7b
ollama pull deepseek-r1:14b


## 🎙️ Phase 2: The Core Streaming Audio Stack (STT & TTS)
This step implements your system's real-time input and output layers using Apple Silicon optimization layers.

* Step 2.1: Install the specialized streaming speech layers:

pip install kokoro-mlx sounddevice soundfile torchaudio silero-vad
pip install git+https://github.com

* Step 2.2: Create a file named src/audio_pipeline.py. Inside this script, initialize your Silero VAD listener loop inside an asynchronous worker.
* Step 2.3: Wire the output buffer of your microphone stream into the Moonshine v2 decoding engine.
* Step 2.4: Hook the text streaming thread directly into Kokoro-MLX using the af_sky voice package. Configure it to stream sound chunks out of your Mac speakers using a 24000Hz numpy array audio buffer loop.

## 🧠 Phase 3: LangGraph Router & Memory Workspace
This step constructs your master supervisor node that evaluates text commands and checks your preferences.

* Step 3.1: Create your primary state management file src/graph_orchestrator.py. Define a global system state dictionary to track your chat logs and active workflows.
* Step 3.2: Write your Supervisor Node. Program it with a system prompt that mandates your choice of persona (e.g., Jarvis). Instruct it to use function calling to evaluate incoming sentences and route them to your downstream nodes.
* Step 3.3: Point LlamaIndex to read your Markdown files from your Obsidian folder: ~/LocalAIAgent/data/obsidian_vault. Configure a background thread that auto-scans this directory every time you speak to the agent.
* Step 3.4: Set up a ChromaDB database named user_profile. Program a lightweight node that listens for statements containing your likes, dislikes, or framework selections (like "I prefer Tailwind CSS"), and saves them as permanent context vectors.

## 🛠️ Phase 4: Autonomous Coding Sandbox & Research Nodes
This step builds the specialized worker execution frameworks.

* Step 4.1: Code your Research Node. Wire it to use the free duckduckgo-search library to pull live snippets from the web when you ask for recent data. It passes these snippets to your DeepSeek-R1-14B model so it can build structured research markdown logs.
* Step 4.2: Code your Coding Node using Qwen 2.5 Coder 7B. Give this agent permission to use Python's native subprocess and os libraries.
* Step 4.3: Implement a Self-Correction Safety Loop. When the agent generates a script, force it to write it to a temporary local file (src/tools/sandbox_exec.py) and run it automatically. If the console yields an error, capture the text log, route it back to Qwen, and command it to rebuild the script until it runs perfectly.

## 🌐 Phase 5: Browser Control & System Automation
This step builds the external interfaces to allow your AI to move cursors and look at websites visually.

* Step 5.1: Install the automated browsing binaries into your environment:

pip install browser-use playwright
playwright install chromium

* Step 5.2: Create your browser automation wrapper script src/browser_agent.py. Connect it to your fast local Qwen model.
* Step 5.3: Set the browser flags to run in non-headless mode. This ensures that whenever your supervisor triggers a browsing task, a live Chromium panel drops down onto your laptop desktop, allowing you to watch the AI navigate form structures and click buttons.
* Step 5.4: Write your AppleScript Node. Use Python’s execution shell to bridge scripts that can query system-level Mac assets (e.g., commanding osascript -e "tell application \"Finder\" to open POSIX file \"/Applications/\"").

## 🔌 Phase 6: Wake-Word Integration & Always-On Deployment
This final stage locks the system into a background system engine that triggers only when called upon.

* Step 6.1: Install the low-CPU audio listener layer:

pip install openwakeword

* Step 6.2: Create your primary execution entry file main.py. This script acts as your background daemon. It keeps your microphone active in a deep-sleep sampling loop, watching for your chosen custom phrase (like "Hey Jarvis").
* Step 6.3: Write the wake trigger logic: When your wake phrase registers, it triggers a hardware interrupt. It immediately loads your heavier memory state machines into memory, spins up the voice activation gate, executes your commands, and returns your M5 processors to a cool, battery-friendly standby state when you finish chatting.

------------------------------
## 🚨 Crucial Optimization Tips for Your 16GB M5 Mac
To ensure your Mac remains smooth and cool while executing this massive system, adhere to these resource guidelines:

* Concurrently Active Models: Never run your DeepSeek-R1-14B research node and your Qwen-Coder-7B model at the exact same millisecond. Since your RAM is capped at 16GB, running both concurrently will trigger memory swapping and slow down your machine. Use your LangGraph Router to completely drop one model from your working memory before invoking the other.
* Ollama RAM Flushing: Program your Python script to issue an explicit API call to unload inactive models from your RAM after a task finishes. You can achieve this by passing a keep_alive: 0 parameter to Ollama's model loader.
* Context Compression: Instruct your memory router to run a text compression script every time your active chat logs grow beyond 4,000 tokens. This saves your memory lanes and ensures instant voice turnaround times during multi-hour hacking sessions.

