# Casper Setup — Phase 1 Walkthrough

**Target**: macOS M-series, 16GB RAM, Python 3.11+
**Goal**: get the environment, models, storage, and services ready so layer implementation (Phase 2+) can begin.

**All services run natively on the host** — no Docker required. Ollama, LiveKit,
the backend, and Open WebUI each run as local processes.

> Run each step in order. Every step ends with a ✅ **verify** command — if it
> fails, fix it before moving on.

**Steps**: 1 System prereqs · 2 venv · 3 deps · 4 extras · 5 config · 6 Ollama ·
7 LiveKit · 8 storage · 9 Open WebUI · 10 run · **Secrets** · How it connects

---

## Your voice (optional)

Put `wespeaker_en_voxceleb_resnet34_LM.onnx` (from the sherpa-onnx `speaker-recongition-models` release) in `models/speaker/`, then run `.venv-tts/bin/python scripts/enroll_voice.py recording.wav` with 30 s of your speech. The backup transcriber needs the `Systran/faster-whisper-base` weights in the Hugging Face cache.

## 1. System prerequisites

> **Plain English:** This installs the *basic building blocks* your Mac needs to
> run Casper. Homebrew is the Mac "app store for developer tools"; `portaudio`
> lets the Mac record sound, `ffmpeg` converts audio/video, `livekit` provides
> the voice-call server, and the Xcode tools give your Mac compilers so packages
> can build.

```bash
brew install portaudio ffmpeg livekit
xcode-select --install        # if not already installed
python3 --version             # expect 3.11+
```

> **Note**: `livekit-server` was previously missing on this machine; this step
> installs it (the binary is named `livekit-server`, not `livekit`).

✅ **Verify**
```bash
which livekit-server ffmpeg    # both resolve
livekit-server --version       # prints a version
```

## 2. Create the virtual environment

> **Plain English:** A *virtual environment* is a private, sealed-off folder
> containing its own copy of Python. Casper's libraries install here, so they
> never conflict with other programs on your Mac — and Casper's setup never
> touches the rest of your system.

```bash
cd /Users/rishi/casper
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip setuptools wheel
```

✅ **Verify**
```bash
which python                 # → .../.venv/bin/python
python --version
```

## 3. Install dependencies

> **Plain English:** This installs the *libraries* Casper's code imports —
> like buying ingredients for a recipe. `requirements.txt` = the ingredients
> for the app itself; `requirements-dev.txt` = extra tools (test runner, code
> checker) for developers.

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt   # pytest, black, mypy, ipython
```

Heavy model libs load lazily, so this step can be slow but shouldn't error.

**TTS is a separate venv** (kokoro-mlx requires Python <3.13; the main venv is
3.14). Optional for Phase 1 — skip until Phase 2 TTS:

```bash
brew install python@3.12                       # if not already present
/opt/homebrew/bin/python3.12 -m venv .venv-tts
.venv-tts/bin/pip install -r requirements-tts.txt
```

✅ **Verify**
```bash
python -c "import src.main; print('imports ok')"
pytest src/tests/ -q         # expect: 27 passed
```

## 4. Optional voice/browser extras

> **Plain English:** `spacy` with the English model helps Casper recognize
> *names and entities* in your requests (e.g. "email Rishi about..."). Chromium
> is only needed if you'll use the browser-automation agent — you can skip it.

```bash
python -m spacy download en_core_web_sm   # NER for Layer 3
playwright install chromium               # only if you'll use the browser agent
```

✅ **Verify**
```bash
python -c "import spacy; spacy.load('en_core_web_sm'); print('spacy ok')"
```

Always-on listening needs the wake-word models (about 9 MB, "hey jarvis" until a
custom phrase is trained):

```bash
.venv-tts/bin/python scripts/fetch_wake_models.py
```

Research works without it, but DuckDuckGo alone often finds nothing. Start the
local SearXNG container (needs Docker) for reliable results:

```bash
./scripts/searxng.sh start    # and `stop` when you are done
```

## 5. Configure

> **Plain English:** This is Casper's *settings file*. `.env` tells Casper which
> port each service listens on and which AI model does which job. The YAML files
> in `config/` hold deeper settings (how long models stay loaded in memory, the
> latency budget, LiveKit keys). This step just makes sure the numbers match
> what we actually started — e.g. the LiveKit keys must match the command in
> step 7.

```bash
cp .env.example .env         # already provided; edit as needed
# Then review:
cat config/settings.yaml     # latency budget, livekit keys, ports
cat config/models.yaml       # model roles + keep_alive strategy
```

Key values to confirm in `.env` / `config/settings.yaml`:
- `GROQ_API_KEY` is set in `.env` (free key at https://console.groq.com/keys — no card)
- `livekit` keys (`api_key`/`api_secret`) match what you pass to `livekit-server` below
- `ports.backend: 8000`, `ports.webui: 8080`, `ports.ollama: 11434`, `ports.livekit: 7880`

**Cloud brain (default)**: `config/settings.yaml -> llm.provider: groq` uses
`openai/gpt-oss-120b` over Groq's free OpenAI-compatible API. No local chat LLM
is loaded, which frees ~5.5GB of RAM and gives ~0.2s time-to-first-token.
The specialist agents use `llm.agents.{coding,research}` and default to the same
Groq model, so they no longer wait for a local model swap. To run fully local,
set `llm.provider: ollama` and each `llm.agents.<role>.provider: ollama`, then
pull the models in step 6. Other OpenAI-compatible vendors (OpenAI, OpenRouter,
...) are added by copying the `groq:` block under `llm:` with a different
`base_url`, `model` and `api_key_env`.

## 6. Set up Ollama models (native on host)

> **Plain English:** Ollama is only needed for local/offline mode. The default
> Groq setup serves the chat brain and both specialist agents, so you can skip
> this step entirely. If you set any `llm.agents.<role>.provider: ollama`, that
> agent uses `qwen2.5-coder` (coding) or `deepseek-r1` (research);
> `qwen3:8b` is used only when `llm.provider: ollama`.

> **Important**: run Ollama **natively** (`ollama serve` or menu-bar app). Apple
> Silicon Metal GPU is not exposed inside Docker, so a containerized Ollama is
> CPU-only and far too slow for the latency budget.

```bash
brew install ollama          # or download from ollama.com
ollama serve &               # starts the server on port 11434
ollama pull qwen3:8b              # only if llm.provider: ollama (Q4, ~5.5GB RAM)
ollama pull qwen2.5-coder:7b      # only if llm.agents.coding.provider: ollama
ollama pull deepseek-r1:14b       # only if llm.agents.research.provider: ollama
ollama pull qwen2.5-instruct:7b   # optional lightweight router (keep_alive=0)
```

Downloads are large (several GB total) — let them finish.

✅ **Verify**
```bash
curl http://localhost:11434/api/tags    # JSON list containing the pulled models
ollama list                             # same models visible
```

## 7. Initialize LiveKit (voice shell)

> **Plain English:** LiveKit is the *phone-exchange* for Casper's future voice
> calls — it routes audio between you and Casper. For now we run it in *dev*
> mode with a test key (`devkey`/`devsecret`), which is enough to verify it
> starts and to keep the keys in `.env` in sync.

```bash
livekit-server --dev --bind 127.0.0.1 --port 7880 --keys "devkey: devsecret" &
```

- `--bind` takes a **host only** (no `:port`) — `--bind 127.0.0.1:7880` fails
  with `lookup 127.0.0.1:7880: no such host`.
- `--keys` expects **`key: secret` with a space after the colon** (exactly
  `"devkey: devsecret"`) — no space fails with `could not parse keys`. This
  overrides the dev placeholder secret (`secret`) so keys match
  `config/settings.yaml -> livekit` and `.env` `LIVEKIT_*`.

✅ **Verify**
```bash
curl http://127.0.0.1:7880/             # server responds (dev server may return 404 — that's fine)
lsof -i :7880                           # listener present
```

## 8. Initialize storage (SQLite + embedded ChromaDB)

> **Plain English:** This creates Casper's *memory storage*. Two databases:
> **SQLite** is a simple file-based database for your preferences and task
> history (a tidy spreadsheet-like store); **ChromaDB** is a *vector database*
> that stores meanings as number-patterns so Casper can later "remember" past
> conversations and find the most relevant memories. **Obsidian** is your notes
> app — Casper will read/write notes there, so we create a *link* (symlink)
> from Casper's folder to your real vault.

```bash
mkdir -p data/chroma_db data/sqlite data/conversation_logs data/artifacts
# use the project venv's python (no bare `python` on this Mac)
.venv/bin/python - <<'PY'
from src.l7_memory.sqlite_manager import SQLiteManager
SQLiteManager("data/sqlite/casper.db")
print("SQLite initialized")

try:
    from src.l7_memory.chroma_manager import ChromaManager
    ChromaManager("data/chroma_db").connect()
    print("ChromaDB initialized")
except ImportError:
    print("chromadb not installed — run: .venv/bin/pip install chromadb  (then re-run this step)")
PY
```

**Obsidian vault** (knowledge base for Layer 7). The Obsidian app is installed
on this machine, but **no vault exists yet** — you must create one first:

1. Open Obsidian → "Create new vault" (e.g. `~/Documents/Notes`), or point it at
   an existing folder.
2. Then link it into Casper's data dir:

```bash
# point at your actual vault (create it in Obsidian first, if not done):
# The scaffold may leave an empty placeholder dir at data/obsidian_vault —
# remove it first or `ln -s` will fail:
rm -rf data/obsidian_vault
# quote the path if it contains spaces/apostrophes:
ln -s "/Users/rishi/Documents/Casper/Casper's Memory" data/obsidian_vault
ls data/obsidian_vault        # shows your .md files; .obsidian/ metadata
```

✅ **Verify**
```bash
sqlite3 data/sqlite/casper.db ".tables"         # preferences, task_history
ls data/chroma_db                               # chroma.sqlite3 (or similar) present
```

## 9. Start the Open WebUI frontend

> **Plain English:** Open WebUI is Casper's *chat dashboard* — the web page you
> opened at http://127.0.0.1:8080. It talks **directly to Ollama** (the AI
> brain) so you can chat with the models in a browser. It lives in its **own**
> folder (`.venv-webui`) because it needs a different Python version than the
> main Casper app — think of it as a separate app that just happens to live on
> the same Mac.

Open WebUI is the web dashboard (chat, waveform, settings). It runs natively as
a Python package in its **own venv** (Open WebUI officially supports Python
3.11, so don't install it into the 3.14 Casper venv).

```bash
brew install python@3.11                     # if not already present
/opt/homebrew/bin/python3.11 -m venv .venv-webui
.venv-webui/bin/pip install -U pip open-webui
```

Open WebUI connects to **Ollama directly** (`http://localhost:11434`) for
inference — it does **not** proxy through the Casper backend (the backend does
not expose an OpenAI-compatible `/v1` API yet).

```bash
.venv-webui/bin/open-webui serve             # listens on 127.0.0.1:8080
```

✅ **Verify**
```bash
open http://127.0.0.1:8080                    # Open WebUI loads; pick a pulled model to chat
```

## 10. Run Casper

> **Plain English:** This starts Casper's *actual brain application* — the
> program that will eventually do the orchestrating (wake word, listening,
> routing your requests, writing memories). Right now it exposes a small test
> interface (`/health` and a WebSocket `/ws` that echoes what you send) so we can
> prove the backend boots correctly.

```bash
make run          # runs .venv/bin/python -m src.main
```

`make run` starts the **Casper backend interface** (`src/l1_frontend/webui_server.py`)
— the FastAPI + WebSocket server on port 8000. This is the interface code
that Open WebUI (step 9) and future custom UIs connect to via `WS /ws`.

If a stale Casper process is already on port 8000, `make run` stops it
gracefully (SIGTERM) before starting fresh. Memory (vault index, watcher,
session logger) is started before the server and flushed cleanly on shutdown.

**Stopping Casper gracefully** — use `make stop` (or a single `Ctrl-C`). It
sends SIGTERM; the daemon flushes the current session to the daily log and
exits cleanly. No double-`Ctrl-C` needed:

```bash
make stop
```

✅ **Verify**
```bash
curl http://127.0.0.1:8000/health            # → {"status":"ok"}
# WebSocket echo test (WebSocket is on /ws):
.venv/bin/python - <<'PY'
import asyncio, json
import websockets

async def check():
    async with websockets.connect("ws://127.0.0.1:8000/ws") as ws:
        await ws.send("ping")
        reply = await ws.recv()
        assert reply == "echo: ping", reply
        print("WebSocket ok:", reply)

asyncio.run(check())
PY
```

## How everything connects

Here's the whole system as one picture (with the ports each piece listens on):

```
                ┌────────────────────────────────────────────────┐
                │                 YOUR MAC                       │
                │                                                │
  browser ────▶ │  Open WebUI (chat UI, port 8080)               │
  (you type     │     │                                          │
   & talk)      │     │ talks directly to Ollama                │
                │     ▼                                          │
                │  Ollama (the AI brain, port 11434)             │
                │     │  runs the models locally on your Mac:    │
                │     │  qwen3:8b (brain) · coder · research     │
                │                                                │
                │  Casper backend (port 8000)  ◀── future UIs    │
                │     │  /health, /ws echo                       │
                │                                                │
                │  LiveKit (voice, port 7880)  ◀── future voice  │
                │                                                │
                │  Storage:                                      │
                │  SQLite (prefs+history) · ChromaDB (memories)  │
                │  Obsidian vault (notes)                        │
                └────────────────────────────────────────────────┘
```

- **Open WebUI** (step 9) is the *front door* you see today — it chats with
  the models through **Ollama** (step 6). It is not wired to Casper yet.
- **Casper backend** (step 10) is the *engine* — the orchestrator that will
  route your requests, remember conversations, and control tools. This is
  where future phases plug in the voice pipeline, memory, and agents.
- **LiveKit** (step 7) will carry *voice* between you and Casper in a later
  phase.
- **SQLite + ChromaDB + Obsidian** (step 8) are Casper's *memory* — facts,
  preferences, embeddings, and notes.

Phase 2 connects the voice pipeline (STT + TTS) and wires Open WebUI's chat
into Casper's brain instead of talking to Ollama directly.

## Secrets — what's configured, what isn't

Casper is **local-first**: speech, memory and execution stay on your Mac. The
default chat brain is a free cloud API, so one key is required; everything else
has a safe local default:

- **`.env`** (`LIVEKIT_API_KEY=devkey`, `LIVEKIT_API_SECRET=devsecret`) — the
  LiveKit test keys. They match the `--keys "devkey: devsecret"` flag in step 7,
  so they are **already in sync**. These are local dev keys, not real security
  credentials.
- **`.webui_secret_key`** — Open WebUI **generated this itself** on first run
  (it's a random key used to encrypt your browser session cookies). Nothing to
  do; just never commit it to git (it's git-ignored).
- **Open WebUI account** — when you first opened http://127.0.0.1:8080 you
  created an admin username/password. That's stored locally in Open WebUI's own
  database.
- **Groq** — `GROQ_API_KEY` in `.env` (free at https://console.groq.com/keys,
  no credit card). Conversation text, retrieved vault snippets, and (when the
  agents use the cloud) coding/research prompts leave the Mac; Groq does not
  train on API data by default.
- **Ollama** — no key at all; it only listens on your machine. Used only when
  the chat brain or an agent is configured with `provider: ollama`.
- **Other cloud APIs** (OpenAI, OpenRouter, ...) — optional; add their key to
  `.env` and a matching block under `llm:` in `config/settings.yaml`.

**Rule of thumb**: any file named `.env`, `.webui_secret_key`, or under
`data/` is private and never committed to git (see `.gitignore`).

## Phase 1 completion checklist

- [ ] `livekit-server` / `ffmpeg` / `portaudio` installed
- [ ] `.venv/` created with prod + dev deps; `pytest` 27 passed
- [ ] (Phase 2 only) `.venv-tts/` (Python 3.12) with `requirements-tts.txt`
- [ ] `en_core_web_sm` (and chromium, if used) downloaded
- [ ] `.env` copied from `.env.example`; `config/*.yaml` reviewed
- [ ] (Local mode only) Ollama native with `qwen3:8b`, `qwen2.5-coder:7b`, `deepseek-r1:14b` pulled
- [ ] `livekit-server` running on 127.0.0.1:7880 with matching keys
- [ ] `data/sqlite/casper.db` schema + embedded ChromaDB initialized
- [ ] Obsidian vault created (Obsidian app installed, but no vault yet) + symlinked to `data/obsidian_vault`
- [ ] Open WebUI (native, own 3.11 venv) loads at http://127.0.0.1:8080 and chats via Ollama
- [ ] Casper backend interface up: `/health` returns ok and `/ws` echoes at 127.0.0.1:8000 (`make run`)

When every box is ticked, Phase 1 is done — proceed to Phase 2 (core streaming
audio stack: STT + TTS) per `system_state.md`.

## Common issues

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md) and [PERFORMANCE.md](PERFORMANCE.md).