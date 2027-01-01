# LEARNING.md — How to Build & Extend Casper

Living knowledge file for future AI sessions. Read this **plus** `AGENTS.md` and
the rest of `.ai-memory/` before touching the repo. Kept current by the assistant
as the project evolves — update it whenever a convention, requirement, or gotcha
changes.

**Source of truth rule (repo-wide):** the code wins. If this file (or any memory
file) conflicts with the actual repo, fix the memory file.

---

## 1. What this tool is

Casper is a **9-layer, local-only AI assistant** for a single Mac (Apple
Silicon, 16GB RAM). Voice-in (wake word → VAD → STT) → orchestration (LangGraph
FSM + local LLMs) → specialist agents (research / coding / browser / macOS) →
voice-out (streaming Kokoro TTS). Everything runs on-device and free.

**Non-negotiable constraints (do not violate):**
- **16GB RAM budget** — one heavy model at a time on the hot path. See §5.
- **Latency budgets** in `config/settings.yaml` — wake→first-STT-token 500ms,
  voice-to-voice end-to-end 5000ms. Every change must respect these.
- **Everything local + free** — Ollama models, ChromaDB (embedded), SQLite.
- **All-native deployment (ADR-008)** — Ollama, `livekit-server`, backend, and
  Open WebUI run on the host. Docker is optional and only for webui + backend.

## 2. Repo map (who reads/writes what)

| Path | Role |
|---|---|
| `AGENTS.md` | Process rules: ask-first, commit approval, verify discipline |
| `.ai-memory/` | Persistent state: `system_state.md` (what's built), `active_task.md` (current), `session_log.md` (append-only journal), `architectural_decisions.md` (why), `system-context.md` (mission/stack anchor) |
| `config/` | **All** tunables: `models.yaml` (model roles), `settings.yaml` (hardware + latency + ports), `system_prompts.json` (prompts), `logging.yaml`, `error_codes.json` |
| `src/l1_* … src/l9_*` | The 9 layers + `src/shared/` (cross-cutting) |
| `src/tests/` | `pytest.ini` anchored here; `pythonpath = ../..`; 27 tests (7 unit + integration files) |
| `docs/` | HLD, LLD, SETUP, alignment_verification, DEFERRED_ISSUES, etc. |
| `data/`, `sandbox/` | Runtime data + execution sandbox (git-ignored) |

## 3. Model roles (ADR-010, current)

| Role | Model | Quant | RAM | keep_alive | Notes |
|---|---|---|---|---|---|
| **supervisor** | `qwen3:8b` | Q4 | ~5.5GB | 5m (resident) | Conversational brain + routing; native function calling; hybrid thinking (reasoning OFF for chat) |
| **coder** | `qwen2.5-coder:7b` | Q8 | ~7.5GB | 0 | Code gen + self-correction |
| **research** | `deepseek-r1:14b` | Q4 | ~9GB | 0 | Deep reasoning agent; its CoT is useful here only |
| **router** (optional) | `qwen2.5-instruct:7b` | Q8 | ~7.0GB | 0 | Rule-based router today; LLM router not wired |

- RAM pairing rules: supervisor+coder = 13GB (ok); supervisor+research = 14.5GB
  (tight, prefer swap); **research+coder NEVER concurrent** (16.5GB > 16GB).
- `config/models.yaml` is the canonical registry; `.env(.example)` has the same
  vars (`OLLAMA_MODEL_SUPERVISOR`, `_CODER`, `_RESEARCH`, `_ROUTER`). Note: the
  agent classes currently use **hardcoded model defaults** (e.g.
  `research_agent.py` → `deepseek-r1:14b`) — env/config wiring is deferred (D1).
- Model pulls: `ollama pull qwen3:8b`, `ollama pull qwen2.5-coder:7b`,
  `ollama pull deepseek-r1:14b`.

## 4. Conventions & expectations

- **Config stays in `config/`** — no hardcoded prompts, model names, or magic
  numbers in `src/`. Prompts load via `src/shared/utils.py::get_system_prompt()`.
- **Lazy heavy imports** — torch/transformers/spacy/chromadb/watchdog/duckduckgo
  are imported inside functions, guarded by `importlib.util.find_spec` or
  try/except. This is what lets the scaffold run + tests pass without the full
  stack installed.
- **mypy strict (`setup.cfg`)** — the lazy-import pattern MUST use the typed
  convention: `self._x: RealType | None = None` (TYPE_CHECKING import for the
  type), or `Any | None` for untyped libs, or `# type: ignore[code]` on the
  fallback `= None`. A bare `spacy = None` reassignment will fail `make lint`.
- **Error codes** — canonical long `LAYER_COMPONENT_CODE` names (see
  `config/error_codes.json` + `src/shared/error_codes.py`).
- **Minimal diffs, no unrequested comments.** Follow the surrounding style.
- **Sandbox rule** — generated code runs only under `sandbox/execution_space/`;
  never let generated code modify `src/`.
- **Tests** — `pytest` rooted at `src/tests` (see `pytest.ini`). New code
  expects a unit or integration test in the matching file.

## 5. Budgets that must never regress

Latency (ms) — `config/settings.yaml`:
wake_word 500 · vad 32 · stt_first_byte 500 · router_prefilter 50 ·
tts_first_byte 300 · first_token_target 500 · end_to_end_target 5000.
Supervisor (qwen3:8b) keeps `first_token ≤ 500ms`; DeepSeek (9GB) only on the
research path, then unloads (`keep_alive=0`).

## 6. Verification discipline

Run before finishing any change:
```bash
make test    # 27 tests under src/tests/
make lint    # ruff + mypy (strict) — must be 0 errors
```
Update `docs/` + `CHANGELOG.md` when behavior/structure changes. Update memory
files per step. **Never commit without asking the user first** (AGENTS.md §3).

## 7. Known gotchas & traps

- `spacy = None` / `DDGS = None` fallbacks → mypy `[assignment]`/`[misc]`; use
  the typed convention in §4 (fixed 2026-08-19).
- Audio uses **`sounddevice`** (PortAudio wrapper), NOT PyAudio. `brew install
  portaudio` installs the native C lib.
- **STT is `moonshine-voice==0.1.3`** (pinned; prebuilt arm64 wheel). Real API:
  `Transcriber` + `get_model_for_language` + `transcribe_without_streaming`. The
  old `from moonshine import MoonshineModel` never existed — don't reintroduce it.
- **Kokoro-MLX** lives in a **separate Python 3.12 venv** (`.venv-tts`) with
  `requirements-tts.txt` (`kokoro-mlx==0.1.2`). Python 3.14 project venv can't
  host it. Open WebUI needs its own Python 3.11 venv (`.venv-webui`).
- The LiveKit binary is **`livekit-server`** (brew formula `livekit`), never
  `livekit`. Run with `--dev --bind 127.0.0.1 --port 7880 --keys "devkey: devsecret"`
  — `--bind` takes a **host only** (no `:port`; `--bind 127.0.0.1:7880` fails
  with `lookup ... no such host`), and `--keys` expects **`key: secret` with a
  space after the colon** (no space → `could not parse keys`). Overriding the
  dev placeholder secret (`secret`) keeps keys in sync with
  `config/settings.yaml` + `.env` (`devsecret`).
- Running `ollama serve` again while the menu-bar app is running → "address
  already in use" is expected; Ollama is already serving on 11434.
- `rg` across `docs/` with broad patterns can dump base64 blobs from
  `CASPER.drawio.svg` — scope searches with file globs.
- The `.venv` is Python **3.14**; project code targets ≥3.11 but keeps 3.14
  compatibility (e.g. don't use 3.12-only stdlib if avoidable — verify first).
- **No bare `python` on this Mac** — only `python3`. Always use `.venv/bin/python`
  (or `source .venv/bin/activate` first); `make` targets already use `.venv/bin/*`.
- **zsh has no interactive `#` comments** (unless `setopt interactivecomments`).
  Never put a comment on the same line as a heredoc marker (`<<'PY'`) — it garbles
  the delimiter and the shell hangs at `quote> `. Put comments on their own line.
- The scaffold creates an empty `data/obsidian_vault/` placeholder — remove it
  (`rm -rf data/obsidian_vault`) before symlinking the real Obsidian vault, or
  `ln -s` fails. Real vault on this machine:
  `~/Documents/Casper/Casper's Memory` (quote paths with spaces/apostrophes).
- Known benign warnings: coverage "Module ../../src never imported" and
  `pythonjsonlogger` deprecation. Not errors.

## 8. Decision pointers (don't re-litigate)

- ADR-001 sandbox isolation · ADR-002 config in files · ADR-003 9-layer layout ·
  ADR-004 lazy-import stubs · ADR-005 coding_agent package · ADR-006 pytest
  anchor · ADR-007 hybrid deploy + role reconciliation · ADR-008 all-native ·
  ADR-009 LangChain excluded (LangGraph stays) · ADR-010 Qwen3-8B supervisor.
- **Deferred issues** (`docs/DEFERRED_ISSUES.md`) — read before building:
  D1 config loading (Phase 2 trigger) · D2 packaging · D3 coverage · D4
  frontend/UI · D7 FSM node names · D8 LangChain · D9 RAM concurrency
  enforcement (Phase 3).
- Do not reintroduce removed deps (langchain-community, langchain-core,
  soundfile, torchaudio in the main venv, etc.) without a concrete need.

## 9. How to extend Casper (checklist)

1. Read `AGENTS.md`, this file, and the relevant `docs/` + `system_state.md`.
2. Check `docs/DEFERRED_ISSUES.md` — if the work matches a D-item trigger,
   handle it there, don't work around it.
3. Follow conventions (§4), respect budgets (§5), keep config in `config/`.
4. Add/adjust a test in `src/tests/`; run `make test` + `make lint`.
5. Update `docs/`, `CHANGELOG.md`, `system_state.md`, this file, and append to
   `session_log.md`; write an ADR for significant decisions.

---

Keep this file current: every session that changes a convention, requirement,
or gotcha must update it. The next model depends on it.