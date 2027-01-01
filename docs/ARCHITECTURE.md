# Casper Architecture — Quick Reference

**Last Updated**: 2026-08-18

The Casper system is a 9-layer feature-driven architecture running entirely on a macOS M-series Mac with 16GB RAM. Detailed specs live in [high_level_architectural_design.md](high_level_architectural_design.md) (WHY) and [low_level_architectural_design.md](low_level_architectural_design.md) (WHAT). This file is the WHERE/quick-glance reference.

## System Overview (ASCII)

```
┌────────────┐    ┌─────────────┐    ┌──────────────┐
│ openWakeWord│──▶│  Silero VAD │──▶│ Moonshine STT │
└────────────┘    └─────────────┘    └──────┬───────┘
                                            │ text
                                            ▼
                                   ┌──────────────────┐   ┌──────────────┐
                                   │ L4 Smart Router  │──▶│ L5 Supervisor │
                                   │  (<50ms regex)   │   │  DeepSeek-R1  │
                                   └────────┬─────────┘   └──────┬───────┘
                                  DIRECT_EXEC │          ┌───────┴────────┐
                                            ▼          ▼                ▼
                                   ┌────────────┐ ┌─────────┐    ┌───────────────┐
                                   │ AppleScript │ │ Coding  │    │ Research/Other│
                                   └────────────┘ │  Agent  │    └───────────────┘
                                                  └────┬────┘
                                                       ▼
                                            ┌────────────────────┐
                                            │  L7 Memory (Chroma)│
                                            └────────────────────┘
                                                       ▼
                                            ┌────────────────────┐
                                            │  Qwen3-TTS 0.6B    │──▶ Speakers
                                            └────────────────────┘
```

## The 9 Layers

| # | Layer | Dir | Key modules |
|---|-------|-----|-------------|
| 1 | Frontend | `src/l1_frontend/` | `webui_server.py`, `websocket_manager.py`, `audio_stream.py` |
| 2 | Speech | `src/l2_speech/` | `wake_word_detector.py`, `vad_engine.py`, `stt_engine.py`, `audio_buffer.py` |
| 3 | NLU | `src/l3_nlu/` | `intent_extractor.py`, `entity_recognizer.py`, `context_linker.py` |
| 4 | Router | `src/l4_router/` | `router.py`, `pattern_matcher.py`, `direct_executor.py` |
| 5 | Orchestration | `src/l5_orchestration/` | `conductor.py`, `tools.py`, `intent.py`, `processor.py`, `session.py`, `jobs.py` |
| 6 | Agents | `src/l6_agents/` | `coding_agent/`, `research_agent.py`, `browser_agent.py`, `mac_control_agent.py` |
| 7 | Memory | `src/l7_memory/` | `chroma_manager.py`, `sqlite_manager.py`, `obsidian_watcher.py`, `vault_memory.py`, `canvas_manager.py`, `session_logger.py`, `memory_service.py` |
| 8 | Output | `src/l8_output/` | `tts_engine.py`, `audio_queue.py`, `streaming_synthesizer.py` |
| 9 | Infrastructure | `src/l9_infrastructure/` | `ollama_manager.py`, `memory_monitor.py`, `health_check.py` |

## Ports & Services

| Service | Port | Purpose |
|---------|------|---------|
| Backend (FastAPI) | 8000 | REST + WebSocket API, and the built React UI (`frontend/dist`) |
| Ollama | 11434 | Model serving (native on host) |
| LiveKit | 7880 | WebRTC SFU (native on host) |

> ChromaDB runs **embedded** (`chromadb.PersistentClient`, no server port);
> PostgreSQL is not used (SQLite only).

## Latency Budgets

| Stage | Budget |
|-------|--------|
| Wake word | 500ms |
| STT first token | 500ms |
| Router pre-filter | <50ms |
| TTS first byte | 300ms |
| End-to-end (typical task) | ~5s |
| First token target | 500ms |

## Dispatch

One dispatcher decides every turn, and it always records why.

- **Fast paths** (`Conductor.fast_paths()` in `src/l5_orchestration/conductor.py`): an ordered
table of deterministic checks — more detail, research follow-up, research refinement, vault read,
Apple Notes, memory store/recall/forget, direct command, topicless research, bare confirmation.
The first match wins and carries a `ReasonCode` (`vault_note`, `memory_recall`, `direct_pattern`, …).
- **Everything else** goes to one pydantic-ai agent with a typed `RouteChoice` output;
`routing.llm_dispatch` is off by default, so the keyword map decides instead and routing costs no
extra model call. A provider failure falls back to the same keyword map.
- **Execution** (`Conductor.run`) invokes the route: the typed tool registry in `tools.py`
(`web_search`, `fetch_page`, `read_note`, `write_fact`, `forget_fact`, `run_script`, `control_app`,
`list_notes`, `ask_user`), the specialist agents, or `intent.py` for direct commands and memory.
The LangGraph FSM, `state_manager` and the supervisor keyword map are gone; the routing goldens in
`src/tests/unit/test_conductor_routes.py` are the parity gate.

## Model Gateway

Every model call goes through one gateway (`src/l3_llm/gateway.py`), and the call is billed once.

- **Fallback chain** (`llm.provider` first, then `llm.fallback_chain`, default `groq → gemini →
  ollama`): each entry is one litellm model string plus its key. A failing primary is not the end
  of the turn — an expired key, a 5xx or a timeout moves to the next provider, and `ollama` is the
  offline floor. `gateway_status()` backs both `/health` and the caller, so the advertised order is
  the order actually tried.
- **Per-call deadlines**: every attempt carries `llm.gateway_timeout_s` (or the agent's own
  `timeout_s`), so one stalled provider cannot eat the turn's whole budget before the next is tried.
- **429 is retried, other errors are not**: the provider states how long its window needs ("try
  again in 5.7s"); the gateway waits hint + `llm.retry.hint_buffer_s` when that fits under
  `llm.retry.max_wait_s`, and fails over immediately when it does not. A retried call is billed
  once, because only the response that answered is recorded.
- **Cost ledger** (`llm_usage` table in the existing SQLite database): one row per answered call
  with provider, model, tokens, USD, a `priced` flag and the `turn_id`. Prices come from
  `llm.pricing` (per 1M tokens) and then litellm's own model table; a call with no known price is
  recorded as unpriced, never as free. The turn's total (chat + research + coding) is copied into
  its trace as `tokens_in`/`tokens_out`/`cost_usd`.
- **Streaming** falls over only *before* the first token: once the user has heard the start of an
  answer, restarting on another provider would repeat it.
- **`llm.gateway: legacy`** restores the previous single-provider client for one-line rollback.

## Research: search → fetch → extract → rerank → cite

A research turn reads pages and has to prove what it read (`src/l6_agents/research/`, plan P4).
The stages are separate modules, each one only passing dataclasses to the next:

| Stage | Module | What it does |
|-------|--------|--------------|
| search | `research/search.py` | SearXNG first (`docker/searxng/`, started by `scripts/searxng.sh`), `ddgs` second, a keyed vendor adapter when `research.search.vendor.enabled` and its key exist. URLs are normalised (no fragment/tracking) and identical pages deduped; a provider that fails or finds nothing hands over to the next. |
| fetch | `research/fetch.py` | Static TLS-impersonating HTTP (`curl_cffi`) for every URL, up to `research.fetch.max_pages` (5), `timeout_s` per page. The browser runs only when the static HTML is an empty shell, under a process-wide one-slot semaphore, and closes itself. |
| extract | `research/extract.py` | trafilatura main-content extraction, then passages of 120–1200 characters with `start`/`end` offsets into that page text, so a citation points at a span. |
| rerank | `research/rerank.py` | Cross-encoder `ms-marco-MiniLM-L-6-v2` (already-installed `sentence-transformers`), lazy-loaded, top `research.rerank.top_k`, unloaded after `idle_unload_s` (300). Scores of 0 mean "unavailable" and keep search order. |
| cite | `research/cite.py` | Numbered `[n]` context; after the answer, every sentence whose markers do not resolve is **dropped**, and `citation_support` (cited ÷ sentences, measured before pruning) goes into the trace. |

- **Rollback**: `research.pipeline: false` returns to the snippet path (DDG + Wikipedia heuristics);
  `research.fetch.enabled: false` keeps citations but reranks search snippets instead of pages;
  `research.search.provider` order is config-only.
- **Device cost**: SearXNG is a Docker container bound to `127.0.0.1:8081` and is meant to be stopped
  when idle — `make budget` counts `searxng` as a heavy process. Scrapling was **not** adopted
  (plan §13, 2026-12-08): it hard-depends on `patchright`, a second browser stack (+136 MB) beside
  the Playwright Casper already ships.

### Refinements (D12.2)

A refinement (a short follow-up to the thread, e.g. "what about the downsides") now runs through the
cited pipeline too: the base query's passages are the context, the refinement's new angle is searched
(leading the query, per comparison entity), the merged passage set is deduplicated and one cited
answer is written over it — the answer carries `[n]` markers, `citation_support` is measured, and
`last_sources` inherits the base and new sources. If the base query's pipeline yields nothing, the
refinement falls back to the snippet path. A refinement turn no longer takes the deep route.

### Deep research (P5)

`research/plan.py` turns one question into a report when `research.depth: deep`:

1. **plan** — one model call returns up to `research.deep.max_questions` (4) sub-questions; a
   planner failure falls back to the question as asked, and every reply shape (JSON array, numbered
   list, bullets) is parsed.
2. **gather** — each sub-question runs the P4 pipeline in a pool of `research.deep.concurrency` (2)
   workers with `max_pages_per_question` (3). A sub-question that fails is recorded as an error step
   and does not fail the run; a full-sentence query that finds no hits is retried with its search
   terms (`search_query`).
3. **synthesize** — one section per sub-question, written from that section's own passages. Passages
   are numbered once for the whole report, so a marker points at one row of the single source table,
   and the same URL keeps one row even when two sub-questions found it. A section whose sentences do
   not resolve is rewritten once with a stricter prompt and then, if still uncited, replaced with
   `section_no_evidence` and listed in `Report.unsourced`.
4. **assemble** — Markdown report (heading per sub-question + `## Sources`), saved under
   `storage.artifacts_dir/research/`, with ordered step timings in the trace.

- **Budget**: `research.deep.budget_s` (240, matching `turn_budget.routes.deep_research`) stops the
  run between sections; what is finished is still assembled and `truncated` is set.
- **Route**: a deep run uses the `deep_research` deadline and job kind, so it is not cut at the
  120 s research limit.
- **Rollback**: `research.depth: quick` — research then answers in one pass as in P4. (The 10-question acceptance set passed on 2026-12-09, so the default is now `deep`.)

## Turn Deadlines, Traces and Jobs

Every turn has a deadline, a trace and (for long work) a durable row.

| Route | Deadline |
|-------|----------|
| `direct` | 5s |
| `memory_access`, `notes` | 20s |
| `chat` | 30s |
| `browser` | 60s |
| `coding` | 90s |
| `research` | 120s |
| `deep_research` | 240s |

- **Deadline** (`src/shared/budget.py`, config `turn_budget.*`): the chosen route is awaited
under its limit (`_run_route`). When it expires the turn answers with
`turn_budget.degraded_answer` and the trace records `deadline_hit`; the abandoned worker thread
is not killed.
- **Trace** (`src/shared/turn_trace.py`, `src/l9_infrastructure/tracing.py`): one JSONL line per
turn in `data/traces/YYYY-MM-DD.jsonl` with route, reason code, stage timings, sources and
`deadline_hit`, plus OTel spans (`turn`, `turn.stream`) when `observability.trace` is on. No
network exporter is configured. A streamed turn opens its span without attaching it to the
context: an async generator can be resumed by a different task, and a context-attached span cannot
be detached there.
- **Jobs** (`src/l5_orchestration/jobs.py`): research passes write a row to the `jobs` table in
the existing SQLite database; `JobStore.resumable()` returns rows a restart should pick up and
`JobRunner` runs one job at a time on a single thread.
- **One write per turn**: `synthesize_output` only emits the final text; persistence happens in
`OrchestratorProcessor` (`_store_turn`), so chat history, task history and the session log are
written once.

## Device Budget

`make budget` (`src/l9_infrastructure/resources.py`, config `budget.*`) enforces the 16GB
contract: idle RSS within 15% of the recorded baseline (hard cap 3.0GB), task RSS ≤ 4.5GB,
deep research ≤ 5.0GB, free disk ≥ 100GB, runtime venv growth ≤ 600MB from baseline, Playwright
cache ≤ 900MB, and **zero** heavy processes resident at idle (`searxng`, `whisper-cli`,
`ms-playwright`, …). Record a baseline with `make budget-baseline` while the daemon is running.
Exit code 1 means a ceiling was crossed.

## Key Design Rules

1. **Sandbox separation** — the Coding Agent only writes/executes under `sandbox/execution_space/`.
2. **One heavy model at a time** — 16GB budget means DeepSeek-R1 and Qwen-Coder never run concurrently; unload via `keep_alive=0`.
3. **Configuration never hardcoded** — all prompts/models in `config/`.
4. **Persistent data is git-ignored** — `data/` holds ChromaDB, SQLite, Obsidian, logs, traces.
5. **No turn runs without a deadline or a trace** — see *Turn Deadlines, Traces and Jobs*.
6. **Heavy components are task-scoped** — `make budget` fails when one is resident at idle.
7. **One gateway, one chain, one bill** — every model call goes through `LLMGateway`, so failover,
   timeouts and cost apply to chat, research and coding alike.
8. **90% test coverage target, 85% enforced floor** — unit (70%) + integration (20%) under `src/tests/`; measured at 85.1% of production statements on 2026-12-07, and `make test` fails below 85% (`pyproject.toml` `fail_under`).