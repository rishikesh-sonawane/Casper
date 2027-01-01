# Casper

A 9-layer local-first AI agent built for macOS M-series (16GB RAM) with sandbox-isolated execution: speech, memory and execution stay on-device; the conversational and specialist-agent LLMs are configurable providers (free Groq tier by default, or local Ollama).

![Architecture](docs/CASPER.drawio.png)

## Overview

Casper is an always-on voice-and-text assistant. It listens via a wake word, transcribes and speaks locally, routes work to specialist agents (reasoning, coding, browsing, OS control), persists memory to ChromaDB + SQLite + your Obsidian vault, and answers out loud through Kokoro TTS. The chat brain and specialist agents default to a free cloud API for latency; switch `llm.provider` / `llm.agents.*.provider` to `ollama` for a fully local brain.

```
[Voice] → Wake Word → VAD → Moonshine STT → Conductor (router) → Specialist Agents → Qwen3 TTS → [Speakers]
```

## Architecture (9 Layers)

| Layer | Directory | Responsibility |
|-------|-----------|----------------|
| L1 Frontend | `src/l1_frontend/` | Open WebUI + WebSocket + waveform visualization |
| L2 Speech | `src/l2_speech/` | Wake word, VAD, STT, audio buffering |
| L3 NLU | `src/l3_nlu/` | Intent extraction, entity recognition, context linking |
| L4 Router | `src/l4_router/` | <50ms regex pre-filter, direct execution |
| L5 Orchestration | `src/l5_orchestration/` | Conductor (single dispatcher), turn budgets, jobs, model manager |
| L6 Agents | `src/l6_agents/` | Coding, research, browser, Mac control agents |
| L7 Memory | `src/l7_memory/` | ChromaDB, SQLite, LlamaIndex, Obsidian watcher |
| L8 Output | `src/l8_output/` | Qwen3 TTS streaming (Kokoro fallback), audio playback |
| L9 Infrastructure | `src/l9_infrastructure/` | Ollama/docker lifecycle, memory monitor, health checks |

## Quick Start

```bash
cp .env.example .env             # add GROQ_API_KEY (free: console.groq.com/keys)
make setup                       # create .venv, install deps
make run                         # start the daemon
```

Coding and research agents default to the same Groq provider (no local model
pull needed). For offline agents, set `llm.agents.<role>.provider: ollama` and
pull the local models:

```bash
ollama pull qwen2.5-coder:7b     # coding agent
ollama pull deepseek-r1:14b      # research agent
```

**Fully local?** Set `llm.provider: ollama` plus
`llm.agents.coding.provider` / `llm.agents.research.provider` to `ollama` in
`config/settings.yaml`, then `ollama pull qwen3:8b` (see `docs/SETUP.md` §6).
No cloud key is needed then.

## Documentation

- [`docs/HANDOFF.md`](docs/HANDOFF.md) — current status and next steps
- [`docs/high_level_architectural_design.md`](docs/high_level_architectural_design.md) — system overview
- [`docs/low_level_architectural_design.md`](docs/low_level_architectural_design.md) — 65 components, pseudocode
- [`docs/project_directory_structure.md`](docs/project_directory_structure.md) — file layout
- [`docs/SETUP.md`](docs/SETUP.md) — step-by-step installation
- [`docs/API.md`](docs/API.md) — frontend API contract

## License

MIT — see [LICENSE](LICENSE).