# System State — What Has Been Built

**Last updated**: 2026-12-10
Sync rule (per `.ai-memory/README`): tick a checkbox whenever a milestone flips. The repo (code + this folder) is the source of truth.

## Production rebuild (last-plan.md v2) — 2026-12-07
- [x] **P0** Device-budget gate: `make budget` / `make budget-baseline`, `src/l9_infrastructure/resources.py`, ceilings in `config/settings.yaml`; baseline idle 0.07 GB, 216 GB free, 8.6 GB across 4 venvs, 585 MB Playwright cache, 0 heavy processes. Gate proven to fail.
- [x] **P0** 33 agent skills vendored in `.agents/skills/` (origin + license in its README).
- [x] **P1** Turn trace: one JSONL line per turn in `data/traces/`, OTel spans, route reason codes.
- [x] **P1** Per-route deadlines (`turn_budget.*`) with a configured degraded answer; live-proven.
- [x] **P1** Durable job rows for research (SQLite `jobs` table, `resumable()`, `JobRunner`).
- [x] **P1** Single persistence path (graph no longer double-writes).
- [x] **P2** Conductor + typed tools; FSM and LangGraph deleted after 60 route goldens passed (2026-12-08). Committed `0f13f6b`.
- [x] **P3** Model gateway: litellm fallback chain (`groq → gemini → ollama`), per-call deadlines, hint-based 429 retry, `llm_usage` cost ledger, cost in every trace, `/health` provider matrix + today's spend (2026-12-08). Live-proven with an invalid primary key. Committed `2f3c1cc`.
- [x] **P4** Research pipeline `src/l6_agents/research/` — search (SearXNG container + ddgs fallback + vendor slot) → fetch (`curl_cffi` static, one-slot Playwright for JS shells) → extract (trafilatura passages with offsets) → rerank (lazy cross-encoder MiniLM, 5-min idle unload) → cite (`[n]` binding, uncited sentences dropped, `citation_support` in the trace) (2026-12-08). Scrapling dropped by §13 amendment; live-proven on "health benefits of green tea" (4 pages, `citation_support 1.0`). 35 offline tests; 882 total at 85.7 % coverage; `make budget` green (+310 MB venv growth).
- [x] **P5** Deep research `src/l6_agents/research/plan.py` — planner (≤4 sub-questions, JSON/bullets/numbered, fallback to the question) → bounded parallel gather (2 workers, 3 pages each) → per-question cited sections (global numbering, one source table, one strict retry) → report artifact + step timings in the trace (2026-12-08). Live-proven on one question (4 sections, 634 words, `support 1.0`, 9 sources, 33.6 s). The 10-question acceptance set then passed (all 10 final reports >=600 words, every section cited, no duplicate sources; four borderline questions re-run once) and `research.depth` flipped to `deep` (2026-12-09). D12.2 has since been fixed (refinements go through the cited pipeline; see ADR-040). After the flip, 2 P1 job-kind tests were updated (job kind follows `research_depth()`); full suite 902 passed / 86.01% coverage; lint clean; ADR-039 added.
- [x] **D12.2** Refinements now go through the cited pipeline: `_cited_passages` extracted from `_cited_research`; new `_refine_cited` merges the base (thread) query's passages (context) with the refinement's new angle passages (search → fetch → extract → rerank → cite), one cited answer over the merged set (`[n]` markers, `citation_support` measured, `last_sources` inherits base + new sources); a refinement turn no longer takes the deep route. New offline tests in `src/tests/unit/test_research_refinement_cited.py`. ADR-040. Design note: thread passages come from the base task's pipeline run (no `ResearchThread` schema change); snippet fallback when the base pipeline yields nothing. Live-verified 2026-12-09 over `/ws` (refinement routed via `research_refinement`, answer carried `[n]` markers, `citation_support 1.0`, frame `sources` attached; offline repro showed `last_sources` inheriting base + new sources). D12.1/D12.3 have since been fixed (browser URL parsing + memory separator); see the D12 section in `docs/DEFERRED_ISSUES.md`.
- [x] **D12.1 + D12.3** Route fires on "open <domain>" (new fast path, reason `browser_target`; `extract_web_target` parses a bare domain as a goto to `https://<domain>`; non-http(s) schemes stay rejected) and the recent-facts recall returns the deterministic fact list (facts joined on `"; "`, terminal full stop; `_fact_omitted` and the dead `recent_facts_prompt` removed). Live re-audit (daemon restarted, SearXNG up, frames in `/tmp/live_ws_frames3.jsonl`): memory turn listed the 5 stored facts in one deterministic reply; both browser turns ("open the browser to example.com …", "open example.com …") navigated `https://example.com` and extracted the page; other routes unchanged. 909 tests, lint clean; committed `b3eaf9c`.
- [x] Browser parser + routing fixes (2026-12-10): `parse_task` drops a leading article from unquoted click targets and unquoted `into`/`with` fill targets, stops action targets at a comma/"and"/"then", accepts multiword unquoted targets; the `BROWSER_TARGET` fast path also fires for click/fill utterances without a web target and moved to the front of the fast-path table. 917 tests / 86.06 % coverage; live /ws re-run confirmed corrected targets and browser routing for "click the login button", "type hello into the search box", "fill search box with hello".
- [x] Browser real-element live audit (2026-12-10): daemon running the committed code, local http.server on 127.0.0.1:8082 serving /tmp/browser_audit_page.html (button `login`, input `#searchBox`); frames in /tmp/browser_audit_frames.jsonl. "open <page> and click login" -> click `login` succeeded; "fill #searchBox with hello" and "type hello into #searchBox" -> fill `#searchBox` succeeded; "open <page>, click login and then screenshot" -> click `login` + screenshot. Natural-language multiword targets parse to `search box` but the executor cannot resolve them (fill: waiting for locator("search box"); click: waiting for get_by_text("search box")) — open question.

## Current as-built status (2026-11-20) — authoritative
Older phase lists below are historical; this section wins where they conflict.

- [x] Configurable cloud brain via `llm.provider` (Groq `openai/gpt-oss-120b` default; Ollama selectable). `5f95350`
- [x] Voice UX: UTF-8 SSE, one bubble per reply, typed text-only, mic diagnostics, short-utterance endpointing, chunked Kokoro audio. `5f95350`
- [x] Cloud specialist agents (`llm.agents.*`) + routing badge + date/time + code-block preservation. `5569dce`
- [x] Research citations, confidence, multi-entity decomposition, “other sources” continuation, typo normalization, config-driven templates. `be10081`, `ee460cd`
- [x] Obsidian-backed research threads (topic switching / return). `9c69b58`
- [x] Long-term rolling memory (daily → weekly/monthly rollups + ranked retrieval). `dde1876`
- [x] Coding artifacts (saved scripts, downloads, run history) + reliable shutdown. `c25f0e2`
- [x] Spoken coding summary + startup greeting spoken on first mic gesture. `d7f15de`, `bc777d7`
- [x] Jarvis-style “sir” address + randomized/time-aware greetings. `864b31d`
- [x] Conversation audit fixes, phases 1–3 (`docs/plans/06-conversation-audit-fixes.md`): deterministic store confirmation, Wikipedia title resolution, spoken stream failures, research follow-up cues, city-timezone clock, natural recall phrasing, 24-turn verbatim context, notes secret redaction, synchronous fact indexing + lexical fact lookup. 466 tests, ruff + mypy clean; live-verified over `/ws` 2026-11-29. Committed `41ebacd`. ADR-024/ADR-025.
- [x] Recall routing from the long run (2026-11-30): `memory.recall_markers` extended + `memory.recall_patterns` regexes, shared `_is_recall_request`; "when is my …", "when does my …", "which … my" now reach `memory_access` instead of chat. 475 tests, ruff + mypy clean; live-verified over `/ws`. Committed `41ebacd`.
- [x] Memory write policy (2026-11-30): extract → reconcile → add/update/no-op. Corrections overwrite the superseded bullet in place (`memory_corrected`), `NOTE: NEW` requires a user cue, named notes resolve to existing titles, exact repeats answer "already saved", and the fact index records what was stored (so "what did I ask you to remember?" is accurate). Recall questions can never be stored, and deterministic routing cuts one LLM call per memory turn. 513 tests, ruff + mypy clean; live-verified over `/ws` (30 turns). Committed `5997284`. ADR-026.
- [x] Memory polish (2026-12-01): forgetting a stored fact (`VaultMemory.remove_fact`, `memory.forget_*`, `memory_forget_*` replies) and vault-note reads by title (`is_vault_note_request` ahead of Apple Notes). 525 tests, ruff + mypy clean; live-verified over `/ws`. Committed `7e688cc`. ADR-027.
- [x] SmartTurn v3.2 learned endpointing (2026-12-04, plan 03 §17, ADR-031): 8 s turn buffer scored after 250 ms of silence, re-scored after resumed speech, `max_wait_ms` 3 s / 4 s short, VAD heuristic as automatic fallback; `turn_detector.provider` selects `smart_turn` | `heuristic`; model fetched by `scripts/fetch_smart_turn_model.py` (8.68 MB, checksum-pinned, `models/` git-ignored); `/health.services.turn_detector`; vendored Pipecat log-mel features (`docs/THIRD_PARTY.md`). Measured over `/ws`: complete 922 → 377 ms, "Hey Casper" 1942 → 318 ms, trailing-off kept open to 3364 ms. 564 tests, ruff + mypy clean. Committed `42179e7` on `main`.
- [x] Audit debt sweep (2026-12-06): D2 packaging (one `pyproject.toml` manifest, `setup.py` deleted, dynamic deps from `requirements.txt`, `casper = src.main:main`, verified by an editable install + wheel build), D3 coverage (`--cov=src` in CI, measured 80% of production statements, `fail_under = 80` pinned), D4 frontend story (LLD §1 rewritten against the real React app, Open WebUI service + `Dockerfile.webui` deleted, image builds the UI in a node stage, root `.dockerignore`), D9 RAM rule (`ModelManager.prepare()` wired into every Ollama call, 7 new tests), D10 recall (`_answer_is_grounded` refuses an answer that carries no fact from the retrieved note, 2 new tests). 586 tests, ruff + mypy clean (162 files); each item followed by a live `/ws` conversation run (12/9/12/10/12 turns, 0 empty replies, 0 turns without audio, 0 error frames). ADR-034. Not committed yet.
- [x] Spoken research chunks end at a sentence boundary, and bare acknowledgments ("ok"/"yes"/"sure") no longer re-run the previous research (2026-12-07, uncommitted): `_split_spoken` cuts at the last sentence end within `research.max_spoken_chars`; the `immediate` refinement path excludes `_is_confirmation` utterances.
- [ ] **Next**: CI has never run against this code — nothing is pushed, and push protection blocks `41ebacd` on a redaction-fixture literal. `tests.yml` coverage path is fixed; what remains there is `code-quality.yml` failing on `black --check` (120 files) and no workflow running on feature branches.
- [x] L1/L4/L5 (2026-12-06): per-connection sessions (`session.py`, `ContextVar`), 320-char spoken research cap with "tell me more" continuations, note target persisted to `data/state/notes.json`. 577 tests, ruff + mypy clean; live-verified over `/ws`. Committed `eab8de9`. ADR-033.
- [x] L8 (2026-12-06): 5.6 GiB of stale Hugging Face `.incomplete` blobs deleted (abandoned OmniVoice + interrupted Qwen3 downloads); cache 9.1 GB → 3.5 GB, no snapshot link broken. The audit-notes half is by design. Committed `7b4e10b`.
- [ ] L7/G5: Qwen3-TTS is installed, wired and merged; the only step left is the listening verdict before `audio.tts_provider` flips from `kokoro` to `qwen3` (fallback already configured). Parked 2026-12-06.
- [x] L9: SmartTurn threshold calibrated 2026-12-11 — 0.5 -> 0.7 on 41 recorded turns + 243 internal-pause clips (13/243 pause cut-offs -> 5/243, 39/41 -> 37/41 first-pause finalizes). Committed `e3cff1c` and the daemon was restarted on that tree; the following route audit drove text frames only, so the 0.7 behavior is still not exercised with mic audio. Re-check after a mic/room change.
- [x] Wake-word Phases 0–1 (2026-12-12 / 2026-12-25): ONNX inference fixed in `42b794a`; trainer repaired (`config/wake_training.yaml`, ONNX-only port stopping after export, asset validation, 8 unit tests). Phases 2–4 (data downloads, recordings, smoke/full training, eval, activation) remain parked pending G7–G9.
- [ ] Parked: custom wake word training/eval, stage latency instrumentation, VRM avatar, full manual pass.

## Quality upgrade batch (in progress, 2026-11-17) — strict TDD vs `docs/QUALITY_UPGRADE_RESEARCH.md` §10

- [x] **A5 direct-command fix + WS always-reply**: pattern-based `direct_execute` (volume/screenshot/sleep/open/quit), node never raises, `sanitize_app_name` anti-injection, `quit_application`/`take_screenshot`/`sleep_mac`; `_handle_frame` catches all exceptions → `error` frame (client never hangs). Tests: `test_direct_execute_node.py`, `test_webui_frames.py`. ADR-014.
- [x] **C1 unified sentence splitter**: shared core `src/shared/text_utils.py::split_chunks` + adapters `split_complete_sentences` (L3 streaming) / `split_speech_sentences` (L8 full-reply); guards for abbreviations/decimals/list numbers/ellipsis; `;`/`:` no longer boundaries. Tests: `test_sentence_splitter.py` (20). ADR-013.
- [x] C2 speaking-speed jitter (roll once per reply) — `_reply_speed` cache + `_set_emotion()` invalidation
- [x] C3 speech text cleanup (URLs→spoken host, list markers, dotted acronyms, code spans)
- [x] A4 typed replies stream `agent_audio` + C10 no sync TTS on the event loop (batch 2)
- [x] A7 API contract: `text` canonical (`content` legacy alias), `status` frames, error `{type,text,code}`, API.md rewritten (batch 2)
- [x] A6 dead NLU call removed (nlu_parse no-op, module flagged; no model download)
- [x] T1 frontend runner (Vitest) + T2 Playwright E2E (system Chrome) + A1 React UI ↔ real `/ws` (text+audio streamed; mic still mock)
- [x] A2 research search fix — DDGS package + keyless Wikipedia/DDG-Instant fallback, live-verified (no install needed; `ddgs` optional)
- [x] Test suite grew 163 → **218 passed**; `ruff` + `mypy` clean (121 files)
- [x] Batch 1 committed: `3a1e3ba` (code) + `3cf8e92` (memory)
- [x] Batch 2 committed: `f7a7e22` (code) + `2aaedb0` (memory)
- [x] Batch 3 committed: `938f48b` (code) + `914f14f` (memory)
- [x] Batch 4 committed: `a824fa1` (code) + `ddc1550` (memory)
- [x] T3 audio fixtures + T4 first-audio metric + T5 `make smoke` (227 tests)
- [x] Batch 5 committed: `ff10bf9` (code) + `79b9452` (memory)
- [x] T6 CI jobs (frontend unit + E2E, Python 3.12) + E1 single React frontend served by FastAPI (228 tests)
- [x] Batch 6 committed: `adb1154` (code) + `0da55b4` (memory)
- [x] A3 real Playwright browser agent (async graph node, 8 tests + live Chrome smoke)
- [x] Batch 7 committed: `786fac3` (code) + `67420fa` (memory)
- [x] Theme 1: mic uplink + B2/B3/B6/C4/D4/D6 (242 tests, 5 E2E)
- [x] Theme 1 turn-taking batch committed: `f11ed62` (code) + `7517ef5` (memory)
- [x] B1 always-on wake word (247 tests, 6 E2E); theme 1 COMPLETE
- [x] Theme 1 wake-word batch committed: `b895d32` (code) + `859fa5a` (memory)
- [x] E4 groundwork committed: `a1b97ce` (code) + `1cd0f47` (memory)
- [x] Theme 2 complete: B4/B5/D1/D2/D3/E2/E3 (260 tests, 6 Vitest, 6 E2E)
- [x] Theme 2 committed: `92109ac` (code) + `dbbc0f5` (memory)
- [x] Theme 3 complete: D7–D10/B8–B12/E7/E11/E12 (261 tests, 15 Vitest, 6 E2E)
- [x] Theme 3 committed: `4da1ac1` (code) + `5177460` (memory)
- [x] Theme 4 sub-batch A: E5/E9/E10/E13/E14 (269 tests, 17 Vitest, 6 E2E)
- [x] Theme 4 sub-batch A committed: `22013d5` (code) + `8aeaa59` (memory)
- [x] E6 optional VRM avatar (270 tests, 17 Vitest, 6 E2E) — theme 4 COMPLETE
- [x] E6 commit — committed as `2de312b` (historical)

## Project Status

- **Project**: Casper — 9-layer local AI agent (macOS M-series, 16GB RAM)
- **Architecture docs**: HLD, LLD, directory structure, alignment verification — reconciled 2026-08-18 (latency, models, memory, deployment); alignment doc documents deliberate differences
- **Deployment**: ALL-NATIVE — Ollama and LiveKit are host processes, and the backend serves the built React UI (`frontend/dist`) plus `/ws` on port 8000. Docker is optional for the backend only (one container, no second UI service, no `/v1` OpenAI shim; the image builds the UI itself). Supersedes the 2026-08-18 Open WebUI plan — see D4.
- **Current phase**: Phase 0 (Scaffold) — complete; Phase 1 (Env + Core Brain) — complete; Phase 2 (Voice pipeline) — complete & runnable; **Phase 3 (LangGraph router + memory) — orchestrator wired + smart dispatch + conversation memory + Obsidian vault + SQLite + daily logs/anchors/Canvas done (2026-08-20)**

## Phase 0: Repository Scaffold — ✅ COMPLETE

### Directory structure (per `docs/project_directory_structure.md`)
- [x] Root files: `.gitignore`, `.env`, `.env.example`, `LICENSE`, `README.md`, `CHANGELOG.md`
- [x] Build config: `requirements.txt`, `requirements-dev.txt`, `setup.py`, `setup.cfg`, `pyproject.toml`, `Makefile`
- [x] Virtual environment: `.venv/` created (Python 3.14)

### Config layer (`config/`)
- [x] `system_prompts.json` — Supervisor + agent personalities
- [x] `models.yaml` — Qwen3-8B (Q4, supervisor), Qwen 2.5-Coder-7B (Q8), DeepSeek-R1-14B (Q4, research), Qwen 2.5-Instruct-7B (router)
- [x] `settings.yaml` — hardware, latency budgets, context windows, ports
- [x] `logging.yaml` — structured JSON logging
- [x] `error_codes.json` — 24 hierarchical error codes across 9 layers

### Source code (`src/`) — functional, importable stubs
- [x] `src/main.py` — daemon entry point
- [x] `src/l1_frontend/` — FastAPI + WebSocket + audio stream + waveform (5 modules)
- [x] `src/l2_speech/` — wake word, VAD, STT, audio buffer, LiveKit (7 modules)
- [x] `src/l3_nlu/` — intent, entities, context linker (4 modules)
- [x] `src/l4_router/` — smart router, pattern matcher, direct executor (4 modules)
- [x] `src/l5_orchestration/` — orchestrator, 11-node FSM, supervisor, model manager (8 modules)
- [x] `src/l6_agents/` — base, coding_agent package (gen/exec/self-correct), research, browser, mac (9 modules)
- [x] `src/l7_memory/` — ChromaDB, SQLite, LlamaIndex, Obsidian watcher, embeddings (6 modules)
- [x] `src/l8_output/` — TTS, audio queue, player, streaming synthesizer (5 modules)
- [x] `src/l9_infrastructure/` — ollama, docker, memory monitor, health, lifecycle (6 modules)
- [x] `src/shared/` — data structures, error codes/base, logging, metrics, async utils (7 modules)

### Test suite (`src/tests/`)
- [x] `conftest.py` fixtures + `pytest.ini` (rootdir anchored in `src/tests`)
- [x] 7 unit test files (70% target)
- [x] 5 integration test files (E2E workflows)
- [x] **27 tests passing** · `ruff` clean · `mypy` 0 errors · all 95 modules import (mypy re-cleaned 2026-08-19: 12 lazy-import `None`-then-assign errors fixed in 8 files)

### Storage & sandbox (`data/`, `sandbox/`)
- [x] `data/chroma_db/`, `data/sqlite/casper.db`, `data/obsidian_vault/`, `data/conversation_logs/`, `data/artifacts/`
- [x] `sandbox/execution_space/temp_scripts/`, `sandbox/logs/` (git-ignored)

### Deployment & docs
- [x] `docker/` — backend + webui Dockerfiles, 2-service compose (+override), scripts
- [x] `docs/` — added ARCHITECTURE, SETUP, API, AGENT_DEVELOPMENT, TROUBLESHOOTING, PERFORMANCE, ERROR_CODES, CONTRIBUTING
- [x] `notebooks/` — 5 experimentation notebooks (model testing, embeddings, latency, memory, agents)
- [x] `.github/` — tests, docker-build, code-quality workflows + issue templates

## Gap-Analysis Fixes — ✅ COMPLETE (2026-08-18)
- [x] Latency budget unified (`config/settings.yaml`: first_token 500 / end_to_end 5000); HLD+LLD tables reconciled
- [x] Model roles (2026-08-19): supervisor=qwen3:8b (conversational brain, ~5.5GB), coder=qwen2.5-coder:7b, research=deepseek-r1:14b, router=qwen2.5-instruct:7b (optional); concurrency guard
- [x] Memory thresholds percent-based (85/95); budget rebuilt (always-on ~6GB, one heavy, headroom ~1.5-2GB)
- [x] ChromaDB embedded `PersistentClient`; removed obsolete `duckdb+parquet` API + Chroma server
- [x] Ollama + LiveKit run natively on host; Postgres removed; ports bound to 127.0.0.1
- [x] Sandbox executor hardened (python -I, RLIMIT_*, killpg, minimal env)
- [x] Error codes → canonical long names throughout docs + code
- [x] `alignment_verification.md` refreshed; stale paths fixed; path-convention notes added
- [x] `moonshine` pinned @v0.1.3; spaCy model step in SETUP
- [x] Tooling: `setup.cfg` mypy section fixed (`[tool:mypy]`→`[mypy]`), strict typing green, tests 27/27

## Phase 1: Environment Setup & Core Brain — ✅ COMPLETE (2026-08-19)
- [x] Install production + dev dependencies (`make setup`)
- [x] Pull Ollama models: `qwen3:8b`, `qwen2.5-coder:7b`, `deepseek-r1:14b` (+ optional `qwen2.5-instruct:7b` router)
- [x] Install system tools: `brew install portaudio ffmpeg livekit`
- [x] Run `livekit-server --dev --bind 127.0.0.1 --port 7880 --keys "devkey: devsecret"`; `python -m spacy download en_core_web_sm`
- [x] Initialize embedded ChromaDB collections + SQLite schema validation
- [ ] Validate Docker hybrid deployment (backend + webui only) — optional, not run

## Phase 2: Voice pipeline (STT + TTS) — ✅ COMPLETE & RUNNABLE (2026-08-19)
- [x] **D1 fixed**: `settings()`/`get_setting()` in `src/shared/utils.py`; speech modules read `config/settings.yaml`
- [x] STT (Moonshine): streaming `begin`/`add_audio`/`end` + one-shot; `STT_LANGUAGE` env
- [x] VAD (Silero) frame-level `process_frame`; wake word with optional custom model path
- [x] TTS (Kokoro): `KokoroTTS.from_pretrained`; per-sentence streaming synthesis; **live-verified**
- [x] Audio buffer vectorized; player 100ms-chunk playback with ~100ms barge-in
- [x] **Complete voice loop in `/ws`**: audio in → STT → reply → TTS → audio out; **live-verified** (heard "Hello Casper, how are you today?", replied 129KB real speech)
- [x] **Web UI**: mic-button page at http://localhost:8000 — the run-and-test experience
- [x] **App on Python 3.12** (`.venv-tts`) — one runtime for STT+TTS; Makefile + `make setup` updated; `.venv` (3.14) now legacy
- [x] Tests 27 → **88 passed**; `make lint` clean (106 files)
- [ ] **Remaining (Phase 3 start)**: real STT weights cached (downloaded during live test); browser mic test left for user to confirm

## Phase 3 (in progress) — Smart voice loop: LLM wired (2026-08-19)
- [x] `LLMProcessor` (`src/l3_llm/llm_processor.py`): Ollama qwen3:8b supervisor, config-driven, thread-pooled, graceful fallback
- [x] Wired into daemon: `VoicePipeline.processor` = real LLM — Casper answers instead of echoing (live-verified)
- [x] Fixed WS 1011: TTS synthesis moved to thread (`synthesize_async`)
- [x] **Snappy replies**: streamed LLM + per-sentence TTS → warm first-audio 1.1s; qwen3 thinking disabled (`llm.think: false`); concise-answer prompt; frontend queues audio chunks
- [x] Emoji never spoken (`sanitize_for_speech`); streamed replies logged

## Phase 3 — LangGraph orchestrator + smart dispatch + conversation memory (2026-08-20)
- [x] `LLMProcessor.generate()` (sync) + `context` injection everywhere (`stream`/`__call__`/`_messages`)
- [x] `ChromaManager.store_chat()`/`retrieve_chat()` on the `chat_history` collection
- [x] `SupervisorAgent.dispatch()`: Ollama tool-call dispatch (qwen3:8b) → LangGraph node; keyword fallback; `AGENT_NODES`/`TOOL_TO_NODE`/`KEYWORD_MAP` centralized in `supervisor_agent.py`
- [x] `fsm_nodes.py` rewritten: fixed messages-wipe bug; added `chat` node; memory retrieval in `receive_input`; turn persistence in `synthesize_output`; pre-seeded-agent preservation
- [x] `fsm_edges.py`: `_dispatch_decision_fn` routes `selected_agent` → node (keyword fallback); `chat` edge
- [x] `state_manager.new_state(user_input, selected_agent=None)`; `Orchestrator.run(user_input, selected_agent=None)`; `StateGraph(CasperState)` typed schema
- [x] New `src/l5_orchestration/processor.py` — `OrchestratorProcessor` (async `__call__` + `stream`) + `make_orchestrator_processor()`; wired into `webui_server.get_pipeline()`
- [x] Tests: new `test_orchestrator_processor.py` (10 tests) → **128 passed**; `make lint` clean (110 files)
- [x] **Obsidian vault wired (2026-08-20)**: `VaultMemory` (index/search `vault_notes` collection, stable ids, stale purge) + `ObsidianWatcher` (watchdog, debounced re-index) + `MemoryService` started in `main.py`; retrieval merges chat history + vault + SQLite; `VaultMemory` live-verified (answers from real vault notes)
- [x] **SQLite wired (2026-08-20)**: every turn → `task_history`; facts → `fact_*` preferences; recall reads recent tasks + preferences; unit tests mock real stores (no DB pollution)
- [x] Tests → **138 passed**; `make lint` clean (113 files); daemon boots clean (vault indexed + watcher started)
- [x] **Memory configuration: daily logs + anchors + Obsidian Canvas (2026-08-20)**: `CanvasManager` (Timeline.canvas sequential daily logs; Knowledge Map.canvas hub `Casper Memory.md` + anchors + semantic related links; stable sha1 ids → idempotent), `SessionLogger` (turn buffer → ONE LLM summary → `YYYY-MM-DD.md` on idle/cap/shutdown), `VaultMemory.append_session_summary/list_notes/related_notes` (related = Chroma distance ≤ threshold, no forced weak links), `MemoryService.refresh_canvases/log_turn`, store path confirms exact note + related connections; new `storage`/`session_logger` settings. **158 passed**; ruff + mypy clean (117 files); live-verified with Ollama on temp vault
- [x] **Live test + commit (2026-08-20)**: user tested on real vault — all 4 store targets work, recalls correct, daily log + Timeline flush on single Ctrl-C. Found 2 issues → fixed next (session-logger resilience under 2nd Ctrl-C; recall hallucination). Committed `1b94c88` (28 files).
- [x] **Fixes batch (2026-08-20)**: (1) `SessionLogger._flush_locked` catches `BaseException` + `_fallback_summary` raw-transcript fallback (no session loss on 2nd Ctrl-C / LLM outage); (2) recall evidence gate `_recall_has_evidence` + quote-or-refuse prompt (no hallucinated "classical music"); (3) graceful stop — SIGTERM/SIGINT handler + `stop_event` in `main.py`, `start_server(stop_event)`, new `make stop` target. **162 passed**; ruff + mypy clean (117 files); `make stop` live-verified (clean exit, port 8000 released).
- [x] **Docs synced for fixes (2026-08-20)**: SETUP.md (`make stop`), TROUBLESHOOTING.md (memory/recall), ARCHITECTURE.md (L7 as-built), DEFERRED_ISSUES.md (D10 mitigated, D11 fixed), CHANGELOG.md (Fixed), ADR-012.
- [x] **Retest fixes (2026-08-20)**: `make run`/`make stop` now use `-sTCP:LISTEN` + per-PID loop (macOS `ps` fix; no more false "unrelated process"); recall is **vault-only** (chat-history self-poisoning eliminated). **163 passed**; lint clean. Verified: `make stop` stops daemon PID 49849, port freed.
- [x] **User retest PASSED (2026-08-20)**: recall answers "jazz" (vault-only), evidence gate refuses genuine unknowns, `make stop` clean + session flushed to daily log.
- [x] **Commit fixes batch (2026-08-20)**: `26f3f1f` + memory sync `0870c21`.
- [x] **Premium dark-glass UI scaffold (2026-08-20, branch `feature/premium-ui`)**: `frontend/` React 19 + Vite + Tailwind 4, mock-only. Tokens (`#0B0C10`/`#EFAE42`), `useAssistant` hook (WS/LLM seam), Sidebar/AvatarViewport/ChatStream/ControlsDock/DebugToggles. `npm run build` passes, dev on :5173. Committed `1459ac3`.
- [x] **UI polish + branding (2026-08-20)**: avatar hover+nod+in-flow-above-chat, full-height glow, hidden chat scrollbar, no scroll jolt, Always-On wake-word button (mock), matching round Send/Mic/Always-On buttons, "CASPER THE FRIENDLY GHOST" sidebar, amber ghost favicon. All three input modes push visible chat (mock).
- [ ] Wire real WebSocket/LLM into `useAssistant` (UI hook TODO markers)
- [ ] Real Three.js avatar layer + wake-word backend integration
- [ ] User live-test of orchestrator routing + memory + vault (pending user confirmation)
- [ ] Real agent implementations (research/coding/browser/mac_control are stubs)
- [ ] Phase 4: Autonomous coding sandbox + research nodes
- [ ] Phase 5: Browser control + system automation
- [ ] Phase 6: Wake-word integration + always-on deployment
## Conversation reliability (2026-11-18)

- [x] Trust boundary + continuity + user facts + poison purge + prompt tuning (277 tests) — committed `1cbd77b`/`46e4259`

## Mic + latency fixes (2026-11-18)

- [x] Mic buffering/teardown/finalization + STT throttle + keyword routing + shared Chroma (280 tests, 8 E2E) — committed `3e186ec`/`060a33b`

## Voice/latency upgrade research — PARKED (2026-11-18)

- [x] Full research + device compatibility check (M5/16GB; swap 10GB; safe stack = 4B LLM + Qwen3-TTS 0.6B)
- [x] Memory + master-doc + ADR-015 persistence
- [ ] User decision: qwen3:4b pull vs already-installed gemma3:4b
- [ ] Approvals: ollama pull / pip install mlx-audio / SmartTurn ONNX download
- [ ] Phase 1 timing metrics → Phase 2 4B LLM → Phase 3 SmartTurn → Phase 4 WS chunk streaming → Phase 5 Qwen3-TTS 0.6B


## Cloud brain + specialist agents (2026-11-19)

- [x] Configurable cloud chat brain (Groq `openai/gpt-oss-120b`) via `OpenAICompatibleClient`; local Ollama selectable — committed `5f95350`
- [x] Voice UX batch: UTF-8 SSE, one bubble per reply, typed text-only, mic diagnostics, short-utterance endpointing, chunked TTS — committed `5f95350`
- [x] Cloud specialist agents via `AgentLLM` + `llm.agents.{coding,research}`; local fallback preserved — 309 tests, live coding 0.68s / research 3.44s (uncommitted)
- [ ] User live-test of cloud coding/research through the daemon + commit approval

## Planning — next five features (2026-11-20)

- [x] Wrote `docs/plans/00-roadmap.md` (order, dependencies, gates G1–G12, shared DoD)
- [x] Wrote `docs/plans/01-apple-notes.md`
- [x] Wrote `docs/plans/02-qwen3-tts.md`
- [x] Wrote `docs/plans/03-smartturn-endpointing.md`
- [x] Wrote `docs/plans/04-hey-casper-wake-word.md`
- [x] Wrote `docs/plans/05-restricted-terminal.md`
- [x] Recorded verified gaps: openWakeWord trainer/detector bugs, SmartTurn vendored-feature path, terminal security design
- [x] Answered planning questions; updated plans with user decisions
- [x] 01 Apple Notes implemented (G1/G2 approved): JXA argv/JSON, read/search/create/append, delete refused, routing/tests/docs
- [x] 387 tests passed; ruff + mypy clean; live Notes read/create/append verified
- [x] Notes robustness pass (2026-11-28): case-insensitive/unique-partial title lookup, append-vs-create parsing, same-note appends, cleaner read/search/summary output, parser-driven routing
- [x] 405 tests passed; ruff + mypy clean (153 files); live create/append/read/search/summary verified with cleanup
- [x] User review + commit approval for 01 Notes — committed `4ae7347` (`feat: apple notes integration and robust parsing`)
- [x] 01 Apple Notes re-review (2026-12-10): plan vs code spot-check (JXA argv/JSON bridge, secret redaction, config gates), test_notes_agent.py 51 passed, live /ws turns (read note groceries -> not found; list notes accounts -> Google, iCloud; search groceries -> none). No code changes.
- [x] Multiword browser target resolution (2026-12-10): `_execute` fill now falls back to `get_by_text(target, exact=False)` when `locator(target)` matches nothing; new `TestFillTargetFallback`; `make test` 918 passed / 85.76% coverage; `make lint` clean; live-verified (type hello into the search box -> Filled search box, element text became hello). Open question resolved.
- [x] Next feature: 02 Qwen3-TTS — implemented, merged to `main` (2026-12-04); G5 listening verdict still open
- [x] Qwen3-TTS Phases 1–3 (2026-11-29, `feature/qwen3-tts`): `_KokoroBackend` + `_Qwen3Backend` behind the `TTSEngine` facade, `audio.tts_provider`/`tts_fallback_provider`/`audio.qwen3.*`, provider-aware `/voices` + `/health`; 82 targeted tests pass, ruff + mypy clean (153 files)
- [x] Qwen3-TTS Phase 0 (2026-11-29): G3 `mlx-audio 0.6.8` + `mlx 0.32.5` in `.venv-tts` (Kokoro still works); G4 6-bit model downloaded; live Qwen3 load/synth/stream verified — Qwen3 RTF 0.76 with 0.2 s first audio, ~1.0 GB RSS
- [x] Date/time direct command handles natural voice phrasing (2026-11-29): greetings/politeness prefixes, "date and time", "what day is it"; now-query tail prevents false positives; 421 tests, ruff + mypy clean
- [x] Optional `audio.qwen3.instruct` style knob (2026-11-29, empty by default)
- [x] JARVIS voice direction applied (2026-11-29): `audio.tts_voice: bm_george` (Kokoro British male); daemon restarted, `/health` reports `tts_voice: bm_george`
- [ ] Qwen3-TTS Phase 4/G5: listening comparison + approval to switch `audio.tts_provider` to `qwen3` (candidates under `/tmp/jarvis-*.wav`)

## Conversation audit fixes (2026-11-29)

Live 23-turn audit plan: `docs/plans/06-conversation-audit-fixes.md`; decision record ADR-024.

- [x] Plan written, roadmap entry (`00-roadmap.md` §6b), severity table P0/P1/P2
- [x] P0 store confirmation is deterministic and cannot deny a successful write; failed writes answer `memory_store_failed`
- [x] P0 Wikipedia article titles resolved through `list=search` (green tea → Green tea, not the colour Green); disambiguation judged from the article intro only
- [x] P0 stream failures yield `chat.stream_error_message` once instead of silence; streaming worker is thread-safe (`call_soon_threadsafe`)
- [x] P1 `what about …` / `how about …` follow-up refines the thread just researched (`ui.research_followup.followup_starts`)
- [x] 456 tests passed; ruff + mypy clean (155 files)
- [x] Phase 2: timezone-aware clock requests, natural recall phrasing (2026-11-29, live-verified)
- [x] Phase 3: long-conversation context (`ConversationMemory.MAX_TURNS`), notes read-back secret redaction (2026-11-29, live-verified)
- [x] Long-run follow-up, plan §10 item 1: recall phrasings (`when is my …`, `what are my …`, `which … my`) route to `memory_access` instead of chat (2026-11-30; 475 tests, live-verified)
- [x] Long-run follow-up, plan §10 items 4–5 (2026-11-30): sanitised `chat.error_message` + one 429 retry with backoff (`llm.retry`), and research relevance gate + `NO_RELEVANT_INFO` broader-query retry before refusing. 486 tests, live-verified over `/ws`. Committed `75bc12d`.
- [x] Long manual conversations after the fixes (2026-11-30): greeting-after-research re-ran the previous research (greetings added to `ui.research_followup.greetings`); specialist turns were missing from session memory (`_answer_and_store` on every route). Both live-verified. 488 tests.
- [x] Research + memory upgrades (2026-11-30): `ddgs` 9.16.1 replaces the deprecated `duckduckgo-search` (requirements updated), web search is asked first with the natural query and retried once on an empty answer; `recent_facts` covers named fact notes via a sidecar index. 496 tests, live-verified. Committed `41ebacd`.
- [x] Long-run limitations fixed (2026-11-30): recent-facts fallback for "what did I ask you to remember?", `memory.small_talk_starts` stops the `I'm …` misroute, first-person fact normalisation, and a curated step-count alias (Pedometer) so the 10,000-steps research answers. 494 tests, live-verified.
- [x] Live run 4 phantom memory writes (2026-12-01): complaint veto + `FACT: NONE` + `_looks_like_fact` stop clarifications and turns about Casper's saving from being written; persona no longer repeats a reply or invents an unnamed company; research retries a fresh search before refusing. 530 tests, live-verified. Committed `8e111c7`.
- [x] Long-run follow-up, plan §10 items 2–3: store-target `NOTE: NEW` guard, correction phrasing (committed `24b9b1c`)
