# Deferred Implementation Issues (Known Debt)

**Purpose**: Track findings from the 2026-08-19 inconsistency audit that were
**deliberately deferred** (not fixed) because they don't block Phase 1. This
file is the single source of truth for when each item becomes relevant — when
we reach that point, fix it then.

**Rule**: When work starts on any of the trigger phases below, revisit the
corresponding item **before** writing new code that depends on it.

Behavioural limits that are deliberately still open (session state, STT name
accuracy, no provider failover, research length, TTS default) live in
`docs/LIMITATIONS.md`, not here.

---

## D1 — Config loading is dead (audit finding #1) — RESOLVED

**Status**: Resolved 2026-12-06 · **Trigger**: was Phase 2 (STT/TTS), long past.

**What**: At audit time no source file read `config/settings.yaml`,
`models.yaml`, `system_prompts.json`, `error_codes.json`, or any env var. Only
`config/logging.yaml` was consumed (`src/shared/logging_config.py:50`), and the
`load_yaml` / `load_json` / `get_env` helpers in `src/shared/utils.py` were
never called, so constructor defaults could drift from the config "single
source of truth".

**Resolved by**: the minimal wiring the fix asked for, done one feature at a
time rather than through a DI framework. `src/shared/utils.py` now caches and
exposes `settings()`, `get_setting()`, `system_prompts()` and
`get_system_prompt()`, and 42 modules and tests call them;
`config/models.yaml` is read by `src/l3_llm/agent_llm.py` (line 142); `.env` is
loaded through `get_env()`. Only `config/error_codes.json` is still a mirror
(`src/shared/error_codes.py` holds the same codes in Python) rather than read at
runtime — deliberate, since the codes are typed constants used in `except`
paths.

---

## D2 — Packaging broken: `pip install -e .` (audit finding #2) — RESOLVED

**Status**: Resolved 2026-12-06 · **Trigger**: was "when anyone needs to
`pip install` Casper as a package, or wants the `casper` CLI".

**What**: `pyproject.toml [project]` (9 deps) conflicts with `setup.cfg
[metadata]` (duplicate); `setup.py` has a 3rd copy of metadata + a lost
console script; `find_packages("src")` installs top-level modules (`l1_frontend`
etc.) while all code imports `src.l1_frontend` — so the `casper=main:main`
entry point can never resolve. Phase 1 runs via `.venv/bin/python -m src.main`
(`make run`), which sidesteps packaging entirely.

**Resolved by**: one manifest. `setup.py` is deleted; `setup.cfg` keeps only
the `[mypy]` sections mypy reads ahead of `pyproject.toml`; all build metadata
and the console script live in `pyproject.toml`. Discovery is
`where = ["."]` / `include = ["src*"]` / `exclude = ["src.tests*"]`, because
the code imports `src.l1_frontend` — the old `where = ["src"]` installed the
layers as top-level modules and made the entry point unresolvable. The
console script is `casper = "src.main:main"`. Dependencies are no longer a
fourth copy: `[tool.setuptools.dynamic] dependencies = { file =
["requirements.txt"] }`, which also drops the phantom `langchain-community`
dependency (ADR-009 excludes LangChain) and picks up llama-index,
sentence-transformers, watchdog and the rest that pyproject had missed.
Verified in a throwaway venv: `pip install -e . --no-deps` succeeds, the
`casper` entry point is registered, `import src`/**`src.l5_orchestration`**
resolve from the install, and a wheel build contains 110 files under `src/`
only (no tests, no second top-level package). `make test` stays green.

---

## D3 — Coverage: `--cov` path bug + real 34% ≠ claimed 90% (audit finding #3) — RESOLVED

**Status**: Resolved 2026-12-06 · **Trigger**: was "next time tests are touched
at all (it's a 1-line fix)".

**What**: `make test` runs `--cov=../../src`, which resolves to `/src` (doesn't
exist) → 0% collected. With the correct `--cov=src` real coverage is **34%**
(1596 stmt, 1047 missed), not the "90%" claimed in docs. CI uploads
`htmlcov/` that `make test` never generates.

**Resolved by**: `.github/workflows/tests.yml` now runs `--cov=src
--cov-report=html --cov-report=term`, so the uploaded `htmlcov/` is the report
the run actually produced. The "real 34%" in this entry was itself stale (it
was measured 2026-08-19 in a much smaller suite): measured on 2026-12-06 the
suite covers **80%** of 6191 production statements (88% if `src/tests` is
counted, which only means the tests import each other). Rather than claim 90%,
the floor is pinned where reality is: `[tool.coverage.run] omit =
["src/tests/*"]` and `[tool.coverage.report] fail_under = 80` in
`pyproject.toml`, so `make test` and CI fail on a regression
("Required test coverage of 80.0% reached. Total coverage: 80.23%"); verified
the gate fails the run when it is set above the real figure. `docs/CONTRIBUTING.md`
and `docs/ARCHITECTURE.md` now state the enforced floor next to the 90% target.
Test gaps remain real (l1_frontend, l2_speech, l9_infrastructure have no
unit tests; chroma/obsidian/embedding/orchestrator are thin) — the gate stops
them growing, adding tests is still work.

---

## D4 — Frontend UI story: LLD §1 describes TypeScript that was never built
(audit finding #4) — RESOLVED

**Status**: Resolved 2026-12-06 · **Trigger**: was "only if/when we build a
custom UI instead of Open WebUI".

**What**: LLD §1 specifies in-repo TS (`frontend/app.tsx`,
`waveform_visualizer.ts`, `websocket_manager.ts`) — zero `.ts/.tsx` files exist.
The default path is external **Open WebUI** (pip in `.venv-webui`) + the
existing `src/l1_frontend/*.py` WebSocket server. Related dead wiring:
`docker/docker-compose.yml` `webui` sets
`OPENAI_API_BASE_URL=http://backend:8000/v1` but the backend exposes no `/v1`
(only `GET /health`, `WS /ws`) — irrelevant on the all-native path, wrong if
Docker is ever used.

**Resolved by**: the TS *was* built in the meantime — `frontend/` is a real
React 19 + Vite + Tailwind app (27 `.ts`/`.tsx` files, Vitest, Playwright),
served from `frontend/dist` by `webui_server` on the backend port. So the
stale half was the document and the Docker path:
- LLD §1 rewritten against the code: the real module map (`main.tsx`,
  `App.tsx`, `hooks/useAssistant.ts`, `components/assistant/*`,
  `audio/earcons.ts`, `avatar/vrmLayer.ts`, `history/sessions.ts`), the HTTP
  endpoints the UI uses, the AudioWorklet mic path with the energy-driven
  mic meter, and the full `/ws` frame tables (client: `user_text`,
  `user_audio`, `always_on`, `interrupt`; server: `status`, `agent_text`
  with `route`/`sources`/`artifact`, `agent_audio`, `wake`, `error`).
- The `webui` compose service is gone, with `docker/Dockerfile.webui`: it
  pointed Open WebUI at `http://backend:8000/v1`, which does not exist
  (`GET /v1/models` → 404; only `GET /health`, `/voices`, `/`, assets, `/ws`).
  `docker/docker-compose.yml` is a single backend container that serves the
  UI and `/ws` on 8000, and `Dockerfile.backend` gained a `node:22-slim`
  stage that builds the UI (it cannot copy `frontend/dist` — that path is
  git-ignored and absent from a clean checkout, which is what CI builds).
- A repo-root `.dockerignore` replaces `docker/.dockerignore`, which never
  applied because the build context is the repo root (`context: ".."` in
  compose, `context: .` in CI).
- `docs/ARCHITECTURE.md`'s port table no longer lists a 8080 web dashboard,
  and the unused `ports.webui` setting is removed.
Historical research docs (`docs/open_source_help.md`,
`docs/CASPER_DIAGRAM_EXTRACTION.md`) still mention Open WebUI as a candidate;
they are research notes, not architecture.

---

## D7 — FSM node names: LLD ≠ actual `fsm_nodes.py` (audit finding #7)

**Status**: Resolved 2026-08-20 · **Trigger**: Phase 3 (LangGraph router/orchestrator work) — now built.

**What**: LLD claims 11 FSM nodes with names like `supervisor_agent`,
`rag_retrieval`, `prompt_user`; actual `src/l5_orchestration/fsm_nodes.py` has
`receive_input, nlu_parse, smart_router, direct_execute, supervisor_dispatch,
research, coding, browser, mac_control, memory_access, chat, synthesize_output` (12 nodes — `chat` added 2026-08-20).
LLD node table still uses the old design names; reconcile LLD to code (code wins).
Docs describe a design that doesn't match the scaffolded code.

**Fix when needed**: Reconcile the LLD node table to the actual graph (code
wins per AGENTS.md), or deliberately evolve the graph and update both together.
Also `src/l5_orchestration/fsm_edges.py` keyword map is routing logic that may
belong in config — revisit with D1.

---

## D8 — LangChain adoption is an open decision (ADR-009)

**Status**: Deferred by decision (ADR-009) · **Triggers**: a concrete need appears —
structured output parsing for the direct-Ollama callers (`code_generator`,
`self_corrector`, `research_agent`, `supervisor_agent`), agent/tool formalization,
or prompt management beyond `utils.get_system_prompt()`.

**What**: LangChain is **excluded for now** — zero imports in `src/`, not in
`requirements.txt`. LangGraph stays (it IS the orchestrator). Casper calls Ollama
directly by design (lean stack, 16GB budget). Evaluate LangChain vs the
lightweight option at each trigger; do not pre-install.

---

## D9 — Enforce the "never run two heavy models concurrently" RAM rule
(must be wired when L5 orchestration is built out) — ENFORCED

**Status**: **Enforced 2026-12-06** · **Trigger**: Phase 3 — reached.
The rule is code now, not a comment: `ModelManager` reads the `models` and
`concurrency` blocks of `config/models.yaml`, `prepare(model)` unloads the
previously resident model (`keep_alive=0`) whenever `max_active_models` is 1,
warns when a model declares more than `ram_budget_gb`, and a process-wide
`get_model_manager()` is called before every Ollama call — the supervisor chat
(`llm_processor` generate + stream), the supervisor's tool-call dispatch, and
the specialist agents' local path (`agent_llm`). `src/tests/unit/test_model_manager.py`
covers the swap, the disabled rule, the budget warning and the agent call site.
Live against the real Ollama server the unload requests are accepted with
`done_reason: "unload"`.
**Known limit**: enforcement is per Casper process. Another app sharing the
same Ollama server can reload a model right after the unload (observed here
with a second project's app holding `qwen3:8b` warm), and Ollama has no global
cap — so the rule holds for Casper's own swaps only.

**What it was**: The RAM rules — *"never run research + coder together
(9.0 + 7.5 = 16.5GB > 16GB); supervisor + coder = 13GB (ok); supervisor +
research = 14.5GB (tight, prefer swap)"* — were only a **comment** in
`config/models.yaml` plus a dormant `concurrency:` block
(`max_active_models: 1`, `ram_budget_gb: 16`, `unload_strategy: keep_alive_zero`).
`ModelManager` implemented the mechanism but nothing instantiated it and
nothing read the `concurrency` config, so enforcement was not live.

---

## D10 — Recall can hallucinate facts that were never stored (2026-08-20 live test) — GUARDED

**Status**: Mitigated twice 2026-08-20, verified answer-level guard 2026-12-06 ·
**Trigger**: user's live test showed the recall
LLM answered "classical music… and Japan next year" when the vault only contains
jazz and a trip planned for next month. A retest then showed a second failure
mode: "Indian songs with a lo-fi vibe" even though the vault says "jazz".

**What**: The recall path (`memory_access` in `fsm_nodes.py`) retrieved
chat-history + vault notes, then asked the LLM to answer from context. The
supervisor model (qwen3:8b) sometimes over-extrapolates from a *similar* note and
fabricates facts that were never stored. Two mitigations landed:
1. A cheap token-overlap gate (`_recall_has_evidence`) refuses to answer when no
   retrieved doc shares a meaningful word with the question, and the prompt was
   tightened to quote the exact fact or say "nothing stored".
2. The deeper failure was **self-poisoning**: a prior session's hallucinated
   answer ("Indian songs with a lo-fi vibe") was stored in ChromaDB chat history,
   and recall trusted that stale chat entry as evidence — so the wrong answer
   replicated itself. Fix: recall now retrieves **vault notes only** (the vault
   is the single source of truth); chat history is excluded from the recall
   prompt entirely. Regression test: `test_recall_ignores_poisoned_chat_history`.

**Third mitigation 2026-12-06 — the answer is checked against the note**:
the two gates above vet the *question* and the *retrieved docs*; neither looks
at what the model actually says. `_answer_is_grounded` now requires the reply
to carry a distinctive word from the retrieved text that the question did not
contain — that word is the fact (jazz, Rajani, darjeeling). A fabrication
("classical music … and Japan next year" against a jazz note) shares no such
word and is replaced by `system_messages.no_stored_fact` instead of spoken.
Paraphrase around the fact still passes ("You like jazz, sir."), and an honest
refusal is exempt: `_is_no_fact_refusal` recognises the configured
"nothing stored" answer and passes it through, so the model is never punished
for saying it has nothing. No extra LLM call, so no added latency — the whole
check is set arithmetic on the tokens already in hand.

**Still not a guarantee**: a note that *is* about the asked entity but holds a
stale value ("my airline is X" remembered twice) will still be quoted, because
the answer is grounded in what is stored. Fixing that needs reconciliation at
write time (D-side correction flow already narrows it) or an embedding
threshold on the specific entity.

**Fix when needed**: an embedding-similarity threshold on the entity asked
about, or a second LLM pass that verifies the answer against the retrieved text
when the lexical grounding check is borderline.

---

## D11 — Session summary can be lost on a hard interrupt (2026-08-20 live test)

**Status**: Fixed 2026-08-20 · **Trigger**: user's live test stopped the daemon
with a second `Ctrl-C` during the shutdown flush, dropping the buffered session.

**What**: `SessionLogger._flush_locked` wrapped the LLM summarize in
`except Exception`, but a second `Ctrl-C` raises `KeyboardInterrupt` (a
`BaseException`), which escaped the handler and discarded the buffered turns
before they could be written to the daily log. Now the handler catches
`BaseException`, falls back to a raw "user → reply" transcript summary
(`_fallback_summary`), and the daemon installs SIGTERM/SIGINT handlers so a
single `make stop` or `Ctrl-C` flushes cleanly and exits. Hard kills (`SIGKILL`)
still drop the in-flight session by design.

**Fix when needed**: If raw fallback summaries are not acceptable, flush the
buffer incrementally (append per turn instead of per session) at the cost of
bigger daily-log files.

---

## D12 — Live-audit findings parked after P4 (2026-12-08)
**Status**: Fixed (2026-12-09) · **Trigger**: the combined live audit that
surfaced them.

**What**: the combined eight-route `/ws` audit after P4 passed on every route it
was asked to serve, and surfaced three defects outside that phase's scope. They
are recorded here so they are picked up by the phase that owns them instead of
being rediscovered.

| # | Item | Evidence | Fix in |
|---|------|----------|--------|
| D12.1 | **The browser route does not parse a URL out of prose.** `BrowserAgent` wants an http(s) URL or an action, and the route itself only fires on the literal keyword. Fixed (2026-12-09): a web target in the utterance (http(s) URL or bare domain) with a browser cue ("open", "go to", "visit", "browser") routes to `browser` (reason `browser_target`), and `BrowserAgent.parse_task` extracts the first web target — a bare domain like `example.com` becomes a `goto` to `https://example.com`; non-http(s) schemes (`file:`, `javascript:`) stay rejected. | Live: "open the browser to example.com and tell me the page title" routed to `browser` and answered *"Browser agent needs an http(s) URL or an action (click / type / fill / press / screenshot)."* | Browser agent (`src/l6_agents/browser_agent.py`) + dispatcher (`src/l5_orchestration/conductor.py`) |
| D12.2 | **Research follow-ups bypassed the cited pipeline.** A refinement went through the snippet path, so its answer carried no `[n]` markers (`citation_support: None`) and could restate the base answer instead of adding to it. Fixed (2026-12-09): a refinement now runs through the cited pipeline — the base query's passages are the context and the refinement's new angle is searched through search → fetch → extract → rerank → cite. | Live: "research how noise cancelling headphones work" → `support 1.0`, 2 sources, 17.99 s; the follow-up "what about the downsides" answered the same mechanism again, no citations, 13.3 s. | P5 (deep research) |
| D12.3 | **The memory recall answer concatenates facts without a separator**, so it reads as one run-on sentence. Fixed (2026-12-09): the recent-facts recall path ("what do you know about me?" etc.) returns the deterministic fact list — every stored fact rendered as the user's own detail, joined on `"; "`, with the terminal full stop. | Live: "what do you know about me" → "Your mom's name is Rajani. Your favorite genre of music is jazz. …" | memory (`src/l5_orchestration/intent.py`) |

**Why they were parked**: D12.1 needed the browser agent's input contract
rethought (P10) and D12.3 belonged with the memory façade rewrite that
already changes how stored facts are read back (P6); fixing them before
their owning phases would have meant designing those solutions early and
in the wrong place.

**Current status (2026-12-09)**: all three are fixed. D12.2 (refinement
through the cited pipeline), D12.1 (the route fires on "open <domain>" and
`BrowserAgent` parses a bare domain as a `goto` to `https://<domain>`) and
D12.3 (the recall answer lists the stored facts, joined on `"; "`, with
the terminal full stop). The combined live `/ws` audit (daemon + SearXNG
up) confirmed D12.2 live (refinement routed via `research_refinement`,
answer carried `[n]` markers, `citation_support 1.0`, frame `sources`
attached) and the D12.1/D12.3 fixes in the same audit.

---

## Browser parser and routing fixes (2026-12-10) — RESOLVED

**Status**: Resolved 2026-12-10.

**What**: the browser feature's natural-language parsing and routing had
defects found in the review and live audit: unquoted click targets kept
the leading article ("click the search box" -> click "the search box"),
action targets were single-word only ("type hello into the search box"
-> fill target "the"; "fill search box with hello" -> no fill action at
all), an "and then" clause broke the click lookahead ("click submit and
then screenshot" -> click value "submit and"), and a click swallowed the
rest of the sentence when followed by "and ...".

**Resolved by**: `src/l6_agents/browser_agent.py` — an action's target
now stops at a comma, "and" or "then", unquoted click targets and
unquoted `into`/`with` fill targets drop a leading article
("click the search box" -> click `search box`, "type hello into the
search box" -> fill `hello` into `search box`), and multiword unquoted
targets are accepted ("fill search box with hello" -> fill `hello`
into `search box`); quoted values are unchanged. `src/l5_orchestration/conductor.py`
— the `BROWSER_TARGET` fast path also fires when there is no web target
but the utterance names a click/fill action, and it moved to the front
of the fast-path table because the research-refinement thread match
could otherwise hijack those utterances ("take a screenshot" still
routes `direct`). Fill targets that match no locator now fall back to the
same text match the click path uses (`get_by_text(target, exact=False)`),
so a natural-language target like `search box` resolves when an element
with that text exists.

---

## Tracked but intentionally NOT deferred (already fixed)

| Finding | Status |
|---------|--------|
| #5 watchdog undeclared dep | ✅ fixed (requirements.txt) |
| #6 7 dead deps | ✅ fixed (requirements.txt) |
| #8 LLD compose snippet stale | ✅ fixed (matches repo file) |
| #9 log/preferences paths 3-way conflict | ✅ fixed (HLD/LLD → sandbox/logs, data/sqlite/casper.db) |
| #10 quick-start `cp docs/*.yaml` broken | ✅ fixed |
| #11 hardcoded prompts in source | ✅ fixed (→ config/system_prompts.json) |
| #12 make clean glob / format deps | ✅ fixed (find-based clean) |
| #13 LiveKit/router env dead | ✅ fixed (.env.example annotated) |
| #14 metrics docstring 1500→5000ms | ✅ fixed |
| #15 "65 components" → 68 actual | ✅ fixed |
| #17 orphaned docker scripts | ✅ fixed (wired into Dockerfile.backend) |
| #18 missing files in directory map | ✅ fixed |
| #19 `src/tools/sandbox_exec.py` phantom | ✅ fixed (→ l6_agents/coding_agent/executor.py) |
| #20 setup.cfg dead sections | ✅ fixed |
| #21 `qwen3.5:9b-instruct-q8_0` phantom | ✅ fixed (→ qwen2.5-instruct:7b) |