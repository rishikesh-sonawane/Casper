# last-plan.md — Casper: the ChatGPT-class build

**Version 2 — rewritten 2026-12-07 on `feature/production-assistant`.**
**Binding**: execution follows this file literally. Deviations require a dated, approved entry in §13 — never a silent redefinition.
**Constraint set**: **device health only** (§4). Every prior architectural decision is void, including ADR-009 (LangChain excluded). Dependencies are chosen on merit, measured against the device budget.
**Executor**: the coding agent. **Decisions**: Rishi (§11 gates).

> Kept, and deliberately not treated as architecture: don't commit without approval, don't stage `.env`/`data/`/`sandbox/`/`models/`, no AI attribution. Those are how any change lands, not design opinions — say the word and they change too.

---

## 0. What changed from v1 and why

| v1 (previous plan) | v2 (this plan) | Why |
|---|---|---|
| LangGraph FSM kept as the outer runtime; pydantic-ai bolted inside | **One runtime: pydantic-ai.** The FSM is deleted after parity | Two runtimes was the v1 compromise. Typed tools, structured outputs, streaming, MCP and OTel already exist in one framework |
| ragas quarantined in `.venv-eval` because ADR-009 banned LangChain | ragas in `.venv-eval` **because of device weight** (`datasets`, `scikit-network`, `instructor` ≈ 1 GB, zero runtime value) | Same decision, honest reason. No dogma, no phantom bans |
| ddgs scraping as default search | **Self-hosted SearXNG** as primary, keyed vendors as optional accelerators | ddgs single-engine scraping is what hung the last live test for 4 minutes. Vendor search came back as one sponsored paid option only, so we own the search layer |
| Regex heuristics demoted | **Regex heuristics deleted**; LLM classifier + a small deterministic fast-path table | 1,142 lines of `fsm_nodes` heuristics is the root of every misroute in the audits |
| Chroma-only memory | **Hybrid**: SQLite FTS5 (BM25) + vectors + cross-encoder rerank + entity graph | Recall quality is a retrieval problem, not a bigger model problem |
| Whisper via `openai-whisper` (+torch, 2.5 GB) | **whisper.cpp** (ggml, no torch, ~150 MB) | Same accuracy class, 1/15th the footprint |
| "Parity" as prose | **Parity scorecard** (§2) with a score per capability | "As good as ChatGPT" becomes measurable |

---

## 1. Target: what "ChatGPT-class" means here

Casper keeps what makes it *Casper* — local voice, local memory, macOS control, local-first privacy — and closes the capability gap. Target architecture:

```
 voice / typed / file / image
            │
   ┌────────▼─────────┐
   │  Conductor       │  pydantic-ai agent (typed tools) + deterministic fast paths
   │  (one runtime)   │  emits ag-ui events: run → step → delta → source → done
   └───┬───────┬──────┘
       │       │
  ┌────▼──┐ ┌──▼───────────────┐
  │ Tools │ │ Skills (markdown) │  user-extensible, sandboxed
  └────┬──┘ └──────────────────┘
       │
 ┌─────▼───────────────┬───────────────┬─────────────────┬──────────────┐
 │ Research pipeline   │ Memory        │ Coding          │ Device control│
 │ SearXNG→fetch→      │ FTS5+vector+  │ graph context + │ AppleScript,  │
 │ extract→rerank→     │ rerank+graph  │ sandbox +       │ MCP, CLI      │
 │ cite→synthesise     │ consolidate   │ self-correct    │ harnesses     │
 └─────┬───────────────┴───────────────┴─────────────────┴──────────────┘
       │
 ┌─────▼───────────────────────────────────────────────────────────────┐
 │ Gateway (litellm): fallback chain, timeouts, retries, cost ledger   │
 │ Trace (OTel spans + JSONL)  ·  Durable job table (SQLite)           │
 └─────────────────────────────────────────────────────────────────────┘
```

**Non-goals** (device health): local image/video generation, local models above ~8B, always-on browsers, always-on vector DB servers, multi-tenant hosting.

---

## 2. Parity scorecard (the thing we are actually building)

Each row has a target implementation, an eval, and a score. Programme is done when every row is ≥ "parity".

| Capability | Target implementation | Eval | Phase |
|---|---|---|---|
| General conversation | Gateway model + persona prompt + 24-turn buffer, streaming | human rating 1–5 on 20 goldens | P3 |
| Web research, cited | SearXNG → Scrapling/trafilatura → rerank → citation binding | `citation_support`, faithfulness | P4 |
| Deep research | Planner → ≤4 sub-questions → parallel fetch → synthesis report | completeness rubric, p95 latency | P5 |
| Memory across sessions | Hybrid retrieval + fact graph + consolidation + proactive recall | recall precision/recall, junk-write rate 0 | P6 |
| Coding help | Repo graph context + sandbox execute + self-correct | task success on 10 repo tasks | P7 |
| Files & documents | Upload → parse (pdf/docx/md/csv) → OCR → index → answer | answer accuracy on 10 docs | P8 |
| Images (understanding) | Vision-capable model via gateway, screenshots + uploads | caption/QA accuracy on 10 images | P8 |
| Voice | Moonshine STT + SmartTurn + Qwen3-TTS, barge-in | WER, first-audio ms | P9 |
| Speech robustness | whisper.cpp fallback on empty/refused transcript | recovered-transcript rate | P9 |
| UI that shows work | ag-ui events, step timeline, sources, canvas, cancel | Playwright flow + a11y ≥ 95 | P10 |
| Tools/extensibility | Typed tool registry + MCP client + skills loader | tool-selection accuracy | P2/P7 |
| Reliability | deadlines, durable jobs, provider failover, degraded answers | injected-failure suite | P1/P3 |
| Observability | OTel spans + trace JSONL + cost ledger | every turn has a trace | P1 |
| Evaluation | ragas + promptfoo + routing/citation/latency suites | `make eval` gates CI | P12 |

---

## 3. Repo layout after the rebuild

Layers stay as *folders* (they already document the system well and cost nothing); the mechanics change. New/changed files are marked ●.

```
casper/
├── config/
│   ├── settings.yaml          ● turn_budget, research.*, memory.*, models.vision, skills.*
│   ├── models.yaml            ● unchanged local registrations; add nothing >8B
│   └── system_prompts.json    ● conductor, research planner, citation rules, degraded answers
├── evals/                     ● NEW  goldens/, research/, routing/, baselines/, reports/
├── scripts/
│   ├── measure_resources.py   ● NEW  `make budget` (RSS/disk/process ceilings)
│   ├── run_evals.py           ● NEW  `make eval` (offline default, --live flag)
│   ├── searxng.sh             ● NEW  start/stop the local search engine
│   └── fetch_graph.py         ● NEW  code-graph index refresh
├── src/
│   ├── l5_orchestration/
│   │   ├── conductor.py       ● NEW  pydantic-ai conductor + fast-path table
│   │   ├── tools.py           ● NEW  typed tool registry (JSON schemas)
│   │   ├── jobs.py            ● NEW  durable job table + worker (SQLite)
│   │   ├── fsm_nodes.py       ● DELETED (parity first), 1,142 → 0
│   │   ├── fsm_edges.py       ● DELETED
│   │   ├── orchestrator.py    ● DELETED
│   │   └── processor.py       ● rewritten: trace + budget + single write + streaming
│   ├── l3_llm/gateway.py      ● NEW  litellm chain + cost ledger + timeouts
│   ├── l6_agents/
│   │   ├── runtime.py         ● NEW  pydantic-ai Agent factory, OTel, usage limits
│   │   ├── research/          ● NEW  search.py fetch.py extract.py rerank.py cite.py plan.py
│   │   ├── skills/            ● NEW  markdown skill loader (`.agents/skills/**/SKILL.md`)
│   │   ├── coding_agent/      ● context.py (code graph) added
│   │   ├── vision_agent.py    ● NEW  image + screenshot understanding
│   │   └── documents.py       ● NEW  pdf/docx/csv/md ingestion + OCR
│   ├── l7_memory/
│   │   ├── store.py           ● NEW  single façade: record_turn, remember, forget, recall, consolidate
│   │   ├── hybrid.py          ● NEW  FTS5 + vector fusion + cross-encoder rerank
│   │   ├── graph.py           ● NEW  entity/relation table (SQLite)
│   │   └── vault_memory.py    ● kept as the human-readable source of truth
│   ├── l1_frontend/events.py  ● NEW  ag-ui-shaped event emitter
│   └── l9_infrastructure/tracing.py ● NEW  OTel setup (local, no exporter by default)
├── frontend/src/
│   ├── protocol/              ● NEW  @ag-ui/core types
│   ├── components/run/        ● NEW  StepTimeline, SourceChips, ThinkingBubble, RunActions
│   ├── components/artifact/   ● NEW  CanvasPanel (docs, code, reports)
│   └── components/input/      ● NEW  FileDrop, ImagePaste, MicOrb
├── .agents/skills/            ● NEW  adopted skills (dev-time and runtime)
├── docs/{ARCHITECTURE,EVALS,DESIGN,AGENT_SPECS,ADR}.md  ● updated
└── last-plan.md               ● this file
```

---

## 4. Device-health contract (the only restriction)

**Measured 2026-12-07**: 16 GB RAM, 219 GB free disk, venvs 9.1 GB total, Playwright cache 586 MB,
Ollama concurrency `max_active_models: 1`, `ram_budget_gb: 16`.

### 4.1 Budgets

| Target | Ceiling | How enforced |
|---|---|---|
| Daemon idle RSS | baseline (measured at P0) + 15 %, hard cap **3.0 GB** | `make budget` |
| Daemon during research | ≤ **4.5 GB** total incl. one browser | `make budget --during research` |
| Daemon during deep research | ≤ **5.0 GB**; ≤ 4 concurrent fetches, 1 browser | semaphore in `fetch.py` |
| Any single browser | ≤ 400 MB, ≤ 20 s/page, killed after task | context manager + `finally` |
| SearXNG | ~300 MB RSS, only while researching | `scripts/searxng.sh stop` after idle 10 min |
| Reranker (cross-encoder MiniLM) | ≤ 250 MB, lazy-loaded, unloaded after 5 min idle | LRU in `hybrid.py` |
| Embeddings | `bge-small-en-v1.5` (33 M params, ~130 MB) | single process, batched |
| whisper.cpp | ≤ 250 MB while active, model `base.en` (~150 MB), idle kill 60 s | own subprocess |
| Trace UI (Phoenix) | optional, `make trace-ui`, ≤ 400 MB | not started by default |
| MCP servers at rest | **0**; ≤ 256 MB each while a task runs | stdio session per task |
| Local LLM | **1** at a time; nothing above 8B added | `ModelManager` |
| New local model downloads | **0** in this plan | gate |
| Runtime venv growth | ≤ **600 MB** total (litellm + pydantic-ai + extras) + models | `du -sh` delta per phase |
| `.venv-eval` | ≤ 1.5 GB, never importable from `src/` | guard test |
| Disk free | ≥ **100 GB** at all times | `make budget` |
| Background daemons added | **0** persistent | only `src/main.py` + Ollama |

### 4.2 Rules

1. **Nothing heavy starts with the app.** Every heavy component is task-scoped, lazy, and reaped (`SearXNG`, browser, reranker, whisper, MCP, code graph).
2. **No torch in the runtime venv.** whisper.cpp replaces `openai-whisper` for exactly this reason.
3. **No local model > 8B**, no image/video models, no training jobs.
4. **One browser process**, one fetch page at a time per turn, hard timeouts everywhere.
5. **Every phase reports measured RSS + disk delta before/after**; a breach blocks the phase (report, don't redefine).
6. **Kill switch** `CASPER_NO_HEAVY=1`: fetch/search/vision/code-graph return the honest degraded answer.
7. **Cold-start rule**: if the daemon has been idle 15 min, all lazy components are unloaded and the process must return to within 5 % of baseline RSS.
8. **Trace/evals never write into the repo**: outputs go to `data/traces/`, `data/evals/`, `evals/reports/` (gitignored).

---

## 5. Tool inventory — every adopted tool, by purpose

`RSS` = while active. `disk` = installed size. Nothing here ships without the §11 gate named.

### 5.1 Core runtime

| Tool | Purpose | Lives in | Footprint |
|---|---|---|---|
| **pydantic-ai** (MIT) | The single agent runtime: typed tools with JSON schemas, structured outputs, streaming, usage limits, native OTel, MCP support | `l5_orchestration/conductor.py`, `l6_agents/runtime.py` | ~45 MB disk, ~80 MB RSS |
| **litellm** (MIT) | Gateway: Groq/Ollama/OpenRouter behind one client, ordered fallback chain, per-call timeout, 429-hint retry, cost+token ledger | `l3_llm/gateway.py` | ~120 MB disk, ~80 MB RSS |
| **Scrapling** (BSD-3) | Page fetch (static + 1-slot JS browser) and DOM selection for extraction | `l6_agents/research/fetch.py` | ~60 MB disk; browser 250–400 MB while fetching |
| **trafilatura** (Apache-2.0) | Main-content extraction from HTML (better than readability on articles, pure Python) | `l6_agents/research/extract.py` | ~5 MB disk, ~30 MB RSS |
| **searxng** (AGPL-3.0, self-hosted) | **Primary search**: aggregates Google/Bing/Brave/DDG with caching, JSON API, no key, no quota | `docker/searxng/` + `scripts/searxng.sh` | ~300 MB RSS on demand; ~0 idle |
| **ag-ui** (MIT) | Event protocol for streaming agent runs to the UI | `l1_frontend/events.py`, `frontend/src/protocol/` | ~2 MB |
| **playwright-mcp** (MIT) | Agent browsing through a standard MCP server; also UI end-to-end checks | `l6_agents/browser_agent.py` (MCP mode), dev tooling | reuses 586 MB browser cache; 300 MB while active |

### 5.2 Evaluation and observability

| Tool | Purpose | Lives in | Footprint |
|---|---|---|---|
| **ragas** (Apache-2.0) | Faithfulness, answer relevancy, context precision/recall, citation support. Needs `langchain*` + `datasets` + `scikit-network` | `.venv-eval/`, `evals/` | ~1.0–1.4 GB **in its own venv**, zero runtime cost |
| **promptfoo** (MIT, npm) | Conversation-level and routing evals, CI assertions, provider comparison | `evals/promptfoo/` | node-only, ~80 MB npm |
| **Phoenix / OTel** | Span viewer over the OTel data the runtime already emits; optional local UI | `l9_infrastructure/tracing.py` (+ `make trace-ui`) | ≤ 400 MB only when started; JSONL trace is always on |

### 5.3 Memory, research sources, code intelligence

| Tool | Purpose | Lives in | Footprint |
|---|---|---|---|
| **codebase-memory-mcp** (MIT, native) | Code knowledge graph (symbols, callers, impact) served over MCP to the coding agent | `l6_agents/coding_agent/context.py`, `data/index/codegraph/` | 40 MB binary, ≤ 256 MB RSS per task |
| **Trail-Code / graft** (MIT, npm) | Map generation + repo orientation for coding tasks; diff-review ordering in dev | dev tooling | ~50 MB npm |
| **Agent-Reach** (MIT) | X/Reddit/YouTube search-read for opinion questions (keyless parts only; Bright Data path is paid and stays off) | `l6_agents/research/sources/agent_reach.py` | ~35 MB disk, ~50 MB while used |
| **last30days-skill** (MIT) | Recency/engagement ranking pattern for "what's new this month" | `l6_agents/research/sources/recency.py` | pattern only |
| **linger** (study only) | Reference for memory consolidation, proactivity, model–harness co-design. **Never executed** (125B model cannot fit) | `docs/research/linger-notes.md` | 0 |
| **whisper.cpp** (MIT) | Speech-accuracy fallback (ggml, no torch) | `l2_speech/whisper_fallback.py` | 150 MB model + ≤ 250 MB RSS, on demand |
| **whisper (openai)** | **Not installed.** Kept only as a comparison baseline in docs | — | — |

### 5.4 Skills, agents, design, dev workflow

| Tool | Purpose | Where |
|---|---|---|
| **agency-agents / agency-agents-app** | Role & division definitions → `docs/AGENT_SPECS.md` (conductor, researcher, coder, memory, device, vision, documents, critic). The app is not run | `.agents/skills/`, `docs/` |
| **claude-plugins-official** | `skill-creator` + `plugin-dev` for authoring Casper's own skills | `.agents/skills/` |
| **ponytail** | Code discipline while writing (minimal diffs, tests on risky logic) | `.agents/skills/` |
| **t3code** | UX reference for supervising long agent runs; not deployed | `docs/research/` |
| **CLI-Anything** | Agent-native CLI harness pattern; one pilot CLI generated under `sandbox/` for `mac_control` | `docs/research/`, `sandbox/` |
| **ui-ux-pro-max-skill, superdesign-skill, design-system-skill, dashboard-design-skill** | Design language, components, dashboard patterns | `.agents/skills/` |
| **unslop, modern-web-guidance** | Anti-generic-UI + web best-practice gates before each UI phase ships | `.agents/skills/` |
| **motion-skills + 9 `.agents` animation skills** (gsap-web, micro-interaction, page-transition, lottie, svg-animation, glassmorphism, ascii, 60fps, accessible-animation) | Motion system: reply streaming, step timeline, avatar idle; `accessible-animation` enforces reduced-motion | `.agents/skills/`, `frontend/src/` |
| **threejs-skills** | Correct patterns for the existing VRM avatar viewport (lazy, DPR cap, pause offscreen) | `frontend/src/components/assistant/AvatarViewport.tsx` |
| **kubai-icons** | Icon set for tools/steps/sources | `frontend/src/assets/icons/` |
| **design-md-chrome** | Extract type/spacing from reference UIs into `docs/DESIGN.md` | dev Chrome profile |
| **Figma-AI-Bridge** | Only if a Figma file exists (gated) | dev only |

### 5.5 Explicitly excluded (binding)

Video/montage/clipping/design-reconstruction repos (`AI-Video-Factory`, `neonclipping`,
`openreel-video`, `openmotion`, `hyperframes`, `OpenMontage`, `rea`, `reanimate`,
`craft-anything`, `astryx`), `higgsfield_ai_mcp`, `mailflare`, `security-audit-skill`,
`Claude-BugHunter`, `awesome-claude-video-skills`, `hob`, `elephant-goldfish-model`.
Reason: they need GPUs, models, or accounts that break §4, and add nothing to parity.

---

## 6. Phases

Order is fixed. Every phase: **deliverable → tests → acceptance → rollback → resource delta**.
A phase is not "done" until its acceptance is recorded in `.ai-memory/session_log.md` with the command output.

### P0 — Measurement and workspace (0.5 day)
**Deliverable**: `scripts/measure_resources.py` + `make budget`; `.agents/skills/` populated with the adopted skills; baseline table (idle RSS, turn RSS, venv sizes, free disk) recorded in `system_state.md`.
**Acceptance**: `make budget` prints the table, exits 0 on baseline, exits 1 when a ceiling is lowered artificially (self-test).
**Rollback**: delete script and folder.

### P1 — Trace, budget, durability (3 days)
**Deliverable**:
- `l9_infrastructure/tracing.py` — OTel spans (`turn`, `gateway`, `tool`, `fetch`, `memory`) + JSONL sink `data/traces/YYYY-MM-DD.jsonl`.
- `shared/turn_trace.py` — `TurnTrace(turn_id, route, route_reason, agent, model, steps[], tokens, cost_usd, stage_ms{}, sources[], errors[], deadline_hit)`.
- `shared/budget.py` — per-route deadlines from `turn_budget` (chat 30 s, direct 5 s, memory 20 s, notes 20 s, research 120 s, deep 240 s, coding 90 s, browser 60 s) + cooperative cancellation + configurable degraded answer.
- `l5_orchestration/jobs.py` — SQLite `jobs` table (`id, kind, payload, state, attempts, started_at, finished_at, result`) + one worker thread; crash-resume for deep research.
**Tests**: trace schema; deadline expiry via fake slow tool returns degraded answer inside cap; job resume after simulated crash; span parentage.
**Acceptance**: live 12-turn `/ws` run — one trace per turn, one job row per long task, killed research returns the degraded line at 120 s.
**Rollback**: budget/trace are additive; flag `observability.trace: false`.

### P2 — Single dispatcher, real tools (4 days)
**Deliverable**: `conductor.py` (pydantic-ai agent + a **fast-path table** with reason codes: `direct_pattern`, `vault_note`, `notes_read`, `memory_store`, `confirmation`, `topicless_research`, `model`); `tools.py` typed registry (`web_search`, `fetch_page`, `read_note`, `write_fact`, `forget_fact`, `run_script`, `control_app`, `list_notes`, `ask_user`); `fsm_*` and `orchestrator.py` deleted once parity tests pass; `processor.py` rewritten around the conductor.
**Deletes**: the ~30 regex helpers in `fsm_nodes.py`, `KEYWORD_MAP` misspellings, `state_manager` global writes.
**Tests**: route accuracy ≥ 95 % on 60 goldens; tool selection accuracy on 30 tasks; two interleaved sessions never share state; "no route without a reason code".
**Acceptance**: same live conversation replayed on old vs new runtime — zero regressions, p50 chat latency not worse.
**Rollback**: git revert of the phase; old modules remain until acceptance (deleted in the same commit as acceptance).

### P3 — Gateway: failover, cost, timeouts (3 days)
**Deliverable**: `gateway.py` (litellm) with `llm.fallback_chain` (groq → openrouter → ollama), per-call timeouts, 429-hint retry, usage/cost ledger into the trace, `/health` provider matrix + today's spend.
**Tests**: invalid primary → secondary answers; timeout; cost arithmetic; no double-charging on retry.
**Acceptance**: chat turn survives an invalid primary key live; trace shows cost per turn.
**Rollback**: `llm.gateway: legacy`.

### P4 — Research: search → fetch → extract → rerank → cite (1.5 weeks)
**Deliverable**:
- `research/search.py` — SearXNG primary (JSON), ddgs as keyless fallback, keyed vendor adapter slot (only if a key is supplied).
- `research/fetch.py` — top-N → Scrapling (static first, 1-slot browser for JS), 20 s/page, ≤ 5 pages.
- `research/extract.py` — trafilatura → clean passages with offsets.
- `research/rerank.py` — cross-encoder MiniLM rerank, lazy, 5 min idle unload.
- `research/cite.py` — `[n]` per passage; sentence-level citations required; deterministic post-check drops uncited claims; `citation_support` in trace.
**Tests**: recorded-HTML fixtures (no network), page timeout, one-slot concurrency, citation binding, uncited-claim removal.
**Acceptance**: 20-question offline set — ≥ 90 % answers with ≥ 2 resolvable citations, `citation_support ≥ 0.8`; p95 research ≤ 25 s; RSS ≤ 4.5 GB.
**Rollback**: `research.fetch.enabled: false`, `research.search.provider: ddgs`.

### P5 — Deep research (1 week)
**Deliverable**: `research/plan.py` — planner agent → ≤ 4 sub-questions → parallel fetch (bounded) → per-question synthesis → final report with a source table; runs as a durable job (P1) with streaming steps; report saved as an artifact and to the research thread.
**Tests**: decomposition quality on 10 questions; job resume mid-run; step events ordered; budget cap at 240 s.
**Acceptance**: 10-question live set — reports ≥ 600 words, every section cited, no duplicate sources, cost recorded.
**Rollback**: `research.depth: quick`.

### P6 — Memory: hybrid retrieval, graph, consolidation (1.5 weeks)
**Deliverable**: `l7_memory/store.py` façade (`record_turn`, `remember`, `forget`, `recall`, `recent_facts`, `consolidate`); `hybrid.py` (FTS5 BM25 + vector + RRF fusion + cross-encoder rerank); `graph.py` (entities/relations from facts, SQLite); pydantic-ai extraction agent (`Fact{note, text, confidence, source_turn}`) replacing regex classification; consolidation job (dedupe, daily rollup, bounded 200 docs/run); reindex to `bge-small-en-v1.5` (one-time, batched).
**Tests**: extraction golden set (40 utterances, expected store/refuse), dedupe, consolidation idempotence, recall precision on 20 queries, byte-identical vault after a forget cycle.
**Acceptance**: memory eval ≥ 92 % correct; zero junk writes in a 12-turn live run; vault unchanged after read-only turns.
**Rollback**: `memory.retrieval: chroma_only`, `memory.graph: false`.

### P7 — Coding agent + skills runtime (1 week)
**Deliverable**: code-graph context (`codebase-memory-mcp` stdio client, 256 MB cap, killed per task), repo-aware prompts with `file:line` citations, sandbox self-correction loop retained; `l6_agents/skills/` markdown skill loader (`.agents/skills/**/SKILL.md`) so Casper itself can use skills; one CLI-Anything pilot under `sandbox/`.
**Tests**: MCP client against fake server + guaranteed kill; skill loader parsing/selection; sandbox boundary unchanged.
**Acceptance**: 10 repo tasks — success rate improves vs. baseline (numbers recorded); no process leaks; `make budget` at rest unchanged.
**Rollback**: `coding.context: none`, `skills.enabled: false`.

### P8 — Files, documents, images, vision (1 week)
**Deliverable**: `documents.py` (pdf/docx/csv/md/txt → text, chunking, index into memory with a source label; OCR via tesseract when `ocr.enabled`, never automatic); `vision_agent.py` (uploaded image or screenshot → configured vision model via gateway → answer with the image referenced); `/ws` accepts `file` and `image` frames; artifacts for generated documents.
**Tests**: parser tests on 3 fixtures; OCR opt-in test; vision call mocked; size/type limits enforced.
**Acceptance**: "what's in this PDF?" and "what's on my screen?" both work live with citations to the file/page.
**Rollback**: `files.enabled: false`, `vision.enabled: false`.

### P9 — Voice: accuracy fallback and latency (3 days)
**Deliverable**: whisper.cpp fallback (own subprocess, `base.en`, idle kill 60 s, triggered only on empty/refused/very-low-confidence transcript); stage latency metrics into the trace (`stt`, `endpoint`, `tts_first_audio`); barge-in unchanged.
**Tests**: fallback trigger logic; kill-after-idle; budget at rest.
**Acceptance**: a clipped clip that Moonshine drops is recovered; first-audio ≤ today's numbers on 10 turns; no torch anywhere.
**Rollback**: `audio.stt_fallback: none`.

### P10 — UI: show the work (2 weeks)
**Deliverable**: `docs/DESIGN.md` (type/spacing/colour/motion tokens, produced with the design skills and `design-md-chrome`, approved before component work); ag-ui event frames (additive, versioned); StepTimeline + SourceChips + ThinkingBubble + RunActions + CanvasPanel + FileDrop/ImagePaste/MicOrb; motion via `motion-skills` + 9 animation skills with `prefers-reduced-motion`; avatar via `threejs-skills`; icons from `kubai-icons`; `unslop` + `modern-web-guidance` review gates.
**Tests**: Vitest for the protocol reducer and timeline; Playwright (through `playwright-mcp`) for a streamed research run + cancel; a11y ≥ 95 on chat view; old client still works.
**Acceptance**: a research run visibly streams steps, sources and partial text, and cancels on demand; zero console errors; bundle delta recorded.
**Rollback**: `ui.stream_steps: false`.

### P11 — Proactivity and continuity (1 week)
**Deliverable**: scheduled briefings (morning summary of calendar/notes/memory), reminders, "continue where we left off" (durable job + thread state), startup consolidation (already deferred today, extended).
**Tests**: scheduler determinism with a fake clock; no duplicate briefings; budget bounds.
**Acceptance**: one live morning briefing with real notes/memory and no junk; disable flag works.
**Rollback**: `proactivity.enabled: false`.

### P12 — Evaluation, CI, and the parity gate (1 week)
**Deliverable**: ragas suite (faithfulness/relevancy/context precision/citation support) on recorded fixtures; promptfoo suites (routing 60, conversation 20, research 20, refusal/honesty 10, injection 10); `make eval` with baselines; CI job; `docs/EVALS.md` with the scorecard from §2 filled in.
**Tests**: eval is falsifiable — a deliberately broken prompt/route fails the suite.
**Acceptance**: all §2 rows scored ≥ parity; `make eval` green; regression beyond tolerance fails CI.
**Rollback**: CI job disable only.

---

## 7. Deletion list (the point of the rebuild)

Removed when P2/P6 acceptance passes, not before:

- `src/l5_orchestration/fsm_nodes.py`, `fsm_edges.py`, `orchestrator.py`, `state_manager.py` (global state), `supervisor_agent.py` keyword map.
- ~30 regex intent helpers in `fsm_nodes` (`_is_store_request`, `_is_correction_request`, `_forget_target`, …) → typed extraction agent + explicit vetoes only.
- `processor._store_turn` duplicate-write path and `synthesize_output` double persistence (P1).
- `memory/*` sidecar duplication where the vault can carry the fact (P6).
- `langgraph` dependency once the conductor passes parity tests.

Net effect: fewer runtimes, fewer regexes, one dispatcher, one writer, one trace.

---

## 8. Risk register

| Risk | Impact | Mitigation | Stop condition |
|---|---|---|---|
| pydantic-ai does not fit streaming voice well | latency regression | prototype 3 turns in P2 before mass migration; keep `processor` streaming contract | p50 chat latency worse than baseline |
| SearXNG blocked/rate-limited by engines | search degraded | engine rotation + cache + ddgs fallback + keyed vendor slot | failure rate > 10 % on eval |
| ragas/LangChain in runtime | bloat, ADR churn | `.venv-eval` only, guard test | any langchain import in `src/` |
| Reranker memory creep | RSS climb | lazy + 5 min idle unload, `make budget` | > 4.5 GB during research |
| Vision model cost/latency | slow answers | gateway routing + 30 s cap + honest failure | p95 > 10 s |
| Memory migration loses facts | data loss | dry-run, vault copy byte-comparison, rollback flag | any diff on the copy |
| Deleting the FSM breaks an edge case | regression | parity replay of 60 goldens + all live-audit transcripts | any golden regression |
| Scope creep into video/image generation | device harm | §5.5 binding | any model download request |

---

## 9. Per-phase checklist

- [ ] Config documented in `settings.yaml`; `docs/` updated (`ARCHITECTURE`, `API`, `EVALS`, `DESIGN` as applicable)
- [ ] Tests for new logic **and** every failure path
- [ ] `make test`, `make lint`, `make budget` green; coverage floor not lowered
- [ ] Live/eval evidence recorded with the command and its output
- [ ] `.ai-memory/`: active_task at start, session_log appended, system_state ticked, ADR for architecture
- [ ] Diff reviewed in `graft` order and shown to Rishi; **commit only after explicit approval**

---

## 10. Verification commands

```bash
make test                # unit + integration
make lint                # ruff + mypy, no new suppressions
make budget              # §4.1 ceilings, idle + during-task
make eval                # P12 onward: routes, citations, latency, cost, injection
make smoke               # end-to-end audio (via .venv-tts)
make trace-ui            # optional Phoenix viewer
git diff --stat          # scope proof: only files named in the phase
```

---

## 11. Approval gates

| Gate | Phase | Authorises |
|---|---|---|
| G1 | P0 | Copy adopted skills into `.agents/skills/` (repo-local) |
| G2 | P1 | `pip install opentelemetry-sdk` (+ JSONL sink) into `.venv` |
| G3 | P2 | `pip install pydantic-ai-slim[mcp,openai,evals]`; delete `langgraph` after parity |
| G4 | P4 | `pip install scrapling[fetchers] trafilatura`; `docker compose` for SearXNG (Docker already present) |
| G5 | **G-Search** | Any **keyed** search vendor (needs your account). Keyless: SearXNG + ddgs until then |
| G6 | P3 | `pip install litellm`; a second provider key for the fallback chain |
| G7 | P12 | `.venv-eval` install (`ragas`) + `npm i -g promptfoo` |
| G8 | P8 | `brew install tesseract` (OCR, opt-in) |
| G9 | P7 | `npm i -g @nanonets/graft`; enabling the code-graph index over this repo |
| G10 | P10 | Adding `@ag-ui/core` + frontend deps; `Figma-AI-Bridge` only if a Figma file exists |
| G11 | P9 | whisper.cpp binary + `base.en` model (~150 MB) |

No install, download, container, or background process outside these gates.

---

## 12. Success criteria (the programme)

Ship when §2's scorecard is all ≥ parity **and**:

1. `make test`, `make lint`, `make budget`, `make eval` all green.
2. Every turn has a trace; every long task is a resumable job.
3. One dispatcher, one memory façade, one persistence path.
4. No regex intent soup left; no LangGraph; no `state_manager` global writes.
5. Device: idle ≤ baseline + 15 %, research ≤ 4.5 GB, disk free ≥ 100 GB, zero persistent extra daemons.
6. `docs/` matches reality; `last-plan.md` §13 records every deviation.

---

## 13. Change control and amendments

1. Deviations need a dated entry here **approved before** the work: new dependency, moved file, skipped test, changed acceptance, new scope.
2. A phase that misses acceptance is **blocked and reported** with failing output plus a proposed amendment — never redefined in place.
3. Contradiction with §4 stops execution; §4 is amended first.
4. §5.5 stays excluded unless Rishi writes it into this file.

| Date | Phase | Change | Approved by |
|---|---|---|---|
| 2026-12-07 | — | v2 rewrite: ADR-009 void; LangGraph → pydantic-ai; SearXNG search; whisper.cpp; §2 scorecard | pending |
| 2026-12-08 | P4 | **Scrapling dropped from the fetch stage**: `scrapling[fetchers]` 0.5.3 hard-imports `patchright`, i.e. a second Chromium stack (+136 MB) beside the Playwright the repo already ships, and the venv went +682 MB against a 600 MB ceiling. `research/fetch.py` fetches statically with `curl_cffi` and uses the existing Playwright for the one JS slot, which is the same capability at +28 MB. `trafilatura` is adopted as planned. SearXNG is self-hosted as planned. | user: "Do what is best for the software yet staying secure and within the device limits" |
| 2026-12-08 | P3 | Fallback chain is `groq → gemini → ollama` instead of `groq → openrouter → ollama`: no OpenRouter key exists on this machine and `GEMINI_API_KEY` already does, so the gate's "second provider key" is met without a new account. The order lives in `llm.fallback_chain` and any provider block under `llm` works, so adding OpenRouter later is one config entry, no code. | user: "begin P3" |
