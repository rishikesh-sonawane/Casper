# Active Task — What I'm Working on Now

**Last updated**: 2026-12-26 (wake-word trainer repair committed as `8aa4cf7`; status report requested)

Rule (per `.ai-memory/README`): update this file at the **start** of each step, not just at the end.

## Current step — 2026-12-26: trainer repair committed (`8aa4cf7`); Casper status reported

- **Instruction**: "commit the current changes and then give me the current status of the casper".
- **Committed `8aa4cf7`** `fix: port the wake-word trainer to openWakeWord 0.6.0 ONNX export` — 11 files, +679/−69 (config, trainer, tests, plan/roadmap/setup/CHANGELOG, memory), no attribution footer, `sandbox/artifacts/` left untracked, nothing pushed.
- **Status snapshot**: branch `feature/production-assistant`; daemon up on `*:8000` (`/health` ok, LLM chain groq → gemini → ollama all ready, `tts_provider: kokoro`, `turn_detector: smart_turn`); `models/` holds only `smart_turn_v3.2_cpu.onnx` — no wake models fetched, `data/wake_samples/`, `data/wake_training/`, `vendor/` absent, `wake_word.model_path: ""`.
- **Open work**: 02 Qwen3 G5 listening verdict; 03 mic-side SmartTurn 0.7 re-check and `/health` fallback state; 04 Phases 2–4 (G7–G9); 05 terminal not started (G10–G12).

## Previous step — 2026-12-25: wake-word trainer repaired (plan 04 Phase 1, committed in 8aa4cf7)

- **Instruction**: "commit changes and fix wake trainer".
- **Committed `42b794a`** `fix: repair wake-word ONNX inference and preserve streamed markdown` (18 files, +420/−32): the 2026-12-12 Phase 0 + display/trace + plan-doc batch, after inspecting status/diff/log; nothing pushed, `sandbox/artifacts/` left untracked.
- **Trainer repair (plan 04 Phase 1)**: new `config/wake_training.yaml` carries every openWakeWord 0.6.0 required key (from plan D1). `scripts/train_wake_word.py` now:
  - `build_config` loads that YAML, rejects missing required keys, and resolves repo-relative paths (`output_dir`, Piper, RIR/background, feature files, validation features);
  - `validate_assets` checks the Piper generator, non-empty RIR/background dirs and the `.npy` feature files with one actionable error listing what is missing;
  - `model_output_path` is `output_dir/model_name.onnx` (fixes the old nested path);
  - `run_training` ports the openWakeWord 0.6.0 orchestration (Apache-2.0, ONNX-only, **stops after ONNX export**, no TFLite/TensorFlow) including the `--smoke` overrides (`n_samples=200`, `n_samples_val=50`, `steps=1000`); `main` validates clips+assets, trains, and copies `models/wake/hey_casper.onnx` → `models/hey_casper.onnx`;
  - `test_train_wake_word.py` expanded to 8 tests: real config keys/piper/RIR/background/output path, resolved-path fixture, missing-key error, asset validation happy/missing paths.
- **Not run**: the trainer itself, the smoke run, model/data downloads, and recordings — Phases 2–4 wait on G7–G9.
- **Docs synced**: plan 04 status + Phase 1 boxes + D1 note; roadmap status/table; `docs/setup-rishi.md` smoke/full commands; CHANGELOG Fixed entry; `.ai-memory/` active task, session log, system state, ADR-041.
- **Checks**: `make test` **938 passed / 86.20% coverage**; `make lint` clean (ruff + mypy, 184 files); `ruff check scripts/train_wake_word.py` clean.
- **Committed 2026-12-26** as `8aa4cf7` `fix: port the wake-word trainer to openWakeWord 0.6.0 ONNX export` (11 files, +679/−69) after the user said "commit the current changes".

## Previous step — 2026-12-12: wake-word Phase 0 + display/trace fixes + plan-doc sync (committed 42b794a)

- **Instruction**: "Fix wake detector and display/trace and then sync plan docs."
- **Wake-word Phase 0 (plan 04)**: `WakeWordDetector` now uses `Model(wakeword_models=[path], inference_framework="onnx")`, prefers `wake_word.model_path` and falls back to `wake_word.fallback_model_path`, passes `feature_models_dir` paths, passes int16 PCM straight to `predict`, and logs an actionable error instead of raising when no model file exists or loading fails. `WakeSession.add_pcm` catches a loader exception. Config gained `wake_word.fallback_model_path` (`models/openwakeword/hey_jarvis_v0.1.onnx`), `feature_models_dir` (`models/openwakeword`), `inference_framework` (`onnx`); `model_path` stays `""`. New `scripts/fetch_wake_models.py` downloads and verifies the feature + fallback ONNX models; **not run yet** (download needs the user's go-ahead). New `test_fetch_wake_models.py`; `test_wake_word_detector.py` rewritten for the real API/dtype/fallback/failure cases; wake-session failure test.
- **Display/trace residuals**: `VoicePipeline.stream_reply` and the chat stream in `processor._stream_turn` now strip only trailing spaces/tabs, preserving trailing newlines (and newline-only segments), so markdown headings/paragraph breaks survive the UI join; `_source_url` in `processor.py` reads `url` from dict or object, fixing empty trace `sources`. Tests: `test_stream_reply_preserves_markdown_newlines`, `test_trace_sources_are_urls_from_dict_payloads`.
- **Docs synced**: plan 04 status = Phase 0 implemented (manual check unchecked, download not run); plan 01 status = committed `4ae7347` + note that `supervisor_agent.py` became `conductor.py`; roadmap status note + 06 marked complete; `docs/setup-rishi.md` wake-word fetch instructions; CHANGELOG entries.
- **Checks**: `make test` 934 passed / 86.21% coverage; `make lint` clean (ruff + mypy, 184 files).
- **Still open**: plan 04 Phases 1–4 (trainer rewrite, `config/wake_training.yaml`, data downloads, recordings, G7–G9), 02 G5, 03 mic recalibration + `/health` fallback state, 05 terminal (not started).
- **Committed `42b794a`** `fix: repair wake-word ONNX inference and preserve streamed markdown` (18 files, +420/−32) after user approval; nothing pushed.

## Previous step — 2026-12-12: plan-file audit (read-only)

- **Instruction**: "check all the plans files and tell me what all things are either pending to implement or needs a fix".
- **Read**: `00-roadmap`, `01`–`06`, plus `docs/DEFERRED_ISSUES.md`, `docs/LIMITATIONS.md`, `config/settings.yaml`, `scripts/`, `models/`, and the wake/notes/TTS code paths.
- **Still open from the plans**: 02 G5 (listening verdict, `audio.tts_provider` still `kokoro`; samples in `/tmp/ab/`); 03 mic-side threshold re-check + `/health` reporting a runtime `fallback` state; 04 wake word entirely unimplemented (detector raises on `Model()` in `.venv-tts`, `model_paths=`/float32 bugs intact, no `config/wake_training.yaml`, no fetch/eval scripts, `data/wake_samples/` empty); 05 terminal not started (no policy config, scripts, agent).
- **Doc drift found**: `01-apple-notes.md` still says "Implemented (2026-11-20, uncommitted)" though it landed as `4ae7347`, and its file references (`supervisor_agent.py`) predate the conductor; `00-roadmap.md` calls 06 "in progress" while it is complete.
- **Residual fix candidates** (older than the plans' own acceptance lists): streamed segments drop paragraph/heading newlines so `##` headings render inline; the trace `sources` list holds empty strings although reply frames carry the sources.
- **Checks**: none run — no code changed.

## Previous step — 2026-12-11: typed research display fixed (committed 7de004d)

- **Instruction**: "Fix the deep-research display so typed turns show the full report, not the spoken slice" (the audit finding, option "display the full answer when `speak: false`").
- **Cause**: `VoicePipeline.stream_reply` → `OrchestratorProcessor.stream` applied `research.max_spoken_chars` on every streamed turn, including `speak: false` typed turns (the chat UI always sends `speak: false`), so a deep report's display ended at its first heading.
- **Fix**: `speak` (default `true`) is threaded `_stream_reply` → `VoicePipeline.stream_reply` → `OrchestratorProcessor.stream` → `_stream_turn`. A `speak: false` research turn yields and stores the whole answer (`_research_display`, which clears the pending-detail state) and a typed "tell me more" yields the whole remaining text (`_remaining_research`); voice turns keep the cap and the slice-by-slice continuation.
- **Files**: `src/l5_orchestration/processor.py`, `src/l2_speech/voice_pipeline.py`, `src/l1_frontend/webui_server.py`, `src/tests/unit/{test_orchestrator_processor,test_webui_frames,test_voice_pipeline}.py`, `CHANGELOG.md`, `docs/API.md`, `config/settings.yaml` (comment).
- **Checks**: `make test` 923 passed / 85.77% coverage; `make lint` clean (ruff + mypy, 183 files).
- **Live re-check** (2026-12-11; daemon restarted on the new tree, SearXNG up, then stopped): one typed `speak: false` deep-research turn ("research health benefits of green tea") → **5,944 chars in 56 `agent_text` frames, 0 audio frames, 0 error frames, 43.1 s**, 7 sources, `citation_support: 1.0`, $0.002464, `deadline_hit: false`, no "tell me more" cue. The saved report (`data/artifacts/research/research-health-benefits-of-green-tea-20261211-123342.md`, 5,987 chars, 5 `##` sections) is carried in full: a word-level diff shows the only difference is whitespace between sentence frames (the audit client joins with `""`; the UI inserts a space). Frames in `/tmp/research_display_frames.jsonl`, reply in `/tmp/research_display_reply.txt`.
- **Residual observations (pre-existing, not fixed)**: `VoicePipeline.stream_reply` strips each sentence segment, so paragraph/heading newlines do not survive frame boundaries (headings show inline, as before this fix); and the trace's `sources` field is a list of empty strings although the reply frames carried the 7 sources.
- **Committed `7de004d`** `fix: show the whole research report on typed turns` (12 files, +218/−31) after the live re-check; nothing pushed.
- **Next**: mic-side SmartTurn 0.7 verification and G5 stay open; feature 04 next.

## Previous step — 2026-12-11: calibration committed; full live route audit done (8/8 routes, 0 error frames)

- **Instruction**: "do a commit ... update memory docs and then move to a live route audit".
- **Committed `e3cff1c`** `fix: raise the SmartTurn finalize threshold to 0.7 after calibration` — 7 files, +53/−9 (config, CHANGELOG, plan 03, setup-rishi, memory). Nothing pushed.
- **Daemon restarted on the committed tree** (`feature/production-assistant` @ `e3cff1c`), SearXNG up for the research turns, one `/ws` connection, 8 text frames with `speak: false`. Frames in `/tmp/route_audit_frames.jsonl`, per-turn results in `/tmp/route_audit_turns.jsonl`.
- **Result: 8/8 routes answered, 0 error frames, 0 timeouts.** chat 3.2 s (agent `chat`, reason `keyword_fallback`, $0.000424); direct 0.0 s (`direct_pattern`, "Friday, December 11, 2026, 3:11 PM in Tokyo"); memory_access 0.1 s (`memory_recall`, the 5 stored facts); notes 3.6 s (`notes_read`, "I couldn't find that note." — the groceries note does not exist on this machine, known); research 43.1 s deep (8 sources, `citation_support: 1.0`, $0.002897, report saved); research refinement 23.2 s (`research_refinement`, cited `[7]`, 2 sources, `citation_support: 0.667` after the audit dropped 1 of 3 sentences); coding 0.7 s (artifact saved, script ran, `Hello, world!`); browser 2.2 s (`browser_target`, opened `https://example.com`, page title + body extracted).
- **Trace/ledger**: every turn has a `turn_id`, `route_reason`, cost, `deadline_hit: false`; `/health` spend 8 priced calls $0.004723; jobs rows `deep_research` and `research` both `done`.
- **Finding (not fixed, needs a decision)**: with `research.depth: deep`, the **displayed** research reply is only the first spoken slice — the deep report's first body sentence is longer than `research.max_spoken_chars: 320`, so `_split_spoken` ends the slice at the first heading and the user sees `# research health benefits of green tea ## What are the main health benefits …?` plus the "tell me more" cue. The full 4-section report is in `data/artifacts/research/` and the thread. The cap was designed for speech length; it also truncates the typed/displayed text (`processor._spoken_research` → `_answer_and_store(text, spoken)` → `yield spoken`). Options: display the full answer when `speak: false`, or skip markdown headings when slicing for speech.
- **Other observations**: chat reply arrives as three separate `agent_text` frames (harness joins with `""`, so the missing spaces are a harness artifact, not a server defect); browser page text legitimately contains example.com's multilingual body.
- **Not exercised**: mic audio — this audit drove text frames, so the 0.7 SmartTurn threshold and the `/voices` fallback path were not re-run live (config read at startup = 0.7; `/health` shows `turn_detector: smart_turn`).
- **Daemon left running** on `127.0.0.1:8000`; SearXNG stopped after the audit.
- **Next**: decide on the research display truncation (report or fix); Qwen3 G5 listening verdict (`/tmp/ab/*.wav`); then feature 04 (wake word).

## Previous step — 2026-12-11: SmartTurn threshold calibrated to 0.7 (committed e3cff1c)

- **Instruction**: "fix /voices provider and then A/B Qwen3 vs Kokoro and then review smartturn".
- **`/voices` fixed**: `src/l1_frontend/webui_server.py` now prefers `TTSEngine.active_provider` over the configured provider, matching `/health`; new `test_voices_report_the_active_provider_after_a_fallback` in `test_webui_frames.py`; CHANGELOG Fixed bullet. Checks: 72 tests in the two TTS/webui files pass, `make lint` clean.
- **A/B samples** (10 lines x 2 providers, `/tmp/ab/{kokoro,qwen3}_NN_<name>.wav`, both at 24 kHz PCM16): Qwen3 `Ryan` overall RTF 0.42 (25.62 s synth for 61.04 s audio), Kokoro `bm_lewis` RTF 0.14 (8.05 s for 59.03 s; first line includes compiler warm-up). Same text, different total durations (Qwen3 ~3% longer). Listening verdict (G5) is the user's; config still `kokoro`.
- **SmartTurn review** (feature 03, implemented 2026-12-04): implementation matches plan — `smart_turn_detector.py` (ONNX, lazy load, missing/failed model -> `None` and heuristic), `smart_turn_features.py` (vendored numpy Whisper log-mel, BSD-2 attribution), `voice_session.py` (turn buffer capped at `max_audio_s`, score at `vad_stop_ms`, incomplete -> `max_wait_ms` fallback, short-utterance longer wait, `cancel()` resets), shared process-wide detector, `/health` `turn_detector`.
- **SmartTurn tests**: 28 passed (`test_smart_turn_detector`, `test_smart_turn_features`, `test_voice_session`, `test_turn_detector`).
- **SmartTurn live**: model SHA-256 matches §17, loads, inference 30-45 ms. Scores with 300 ms trailing silence: silence 0.987; complete question 0.510 (borderline); "I want to book a flight" as a pause point 0.839 (would finalize); "I was thinking about" 0.014 and "um" 0.080 (keep listening -> max_wait). TTS/say audio is not the user's mic, so this is indicative only.
- **SmartTurn risk/open item**: threshold 0.5 is borderline on synthetic speech and a mid-sentence pause can score >= 0.5; the plan's §15 Q2/Q3 calibration on the user's real mic is still open (`threshold`, `max_wait_ms`). `/health` `turn_detector` is config+file-derived, so it reports `smart_turn` even if the ONNX load later fails (no `fallback` state).
- **Committed** `43cb2a0` `fix: report the active TTS provider on /voices` (6 files, +96/−12; includes the offline multiword-click regression test, CHANGELOG, memory).
- **SmartTurn calibration (2026-12-11, uncommitted)**: `turn_detector.threshold` 0.5 -> 0.7 after scoring the 41 real turns in `data/artifacts/audio_audit/` (24 -> 16 kHz) and the 243 internal pauses (>=250 ms) found in them, each clip cut 250 ms into the pause as the session does. At 0.5: 39/41 turns finalize on the first pause, 13/243 pauses would end the turn; at 0.7: 37/41 and 5/243. Numbers + tradeoff table in `docs/setup-rishi.md`, record in plan 03 §17, CHANGELOG Changed bullet. `make test` 920 passed / 85.76% (one run exited 2 on a non-reproducible onnxruntime teardown abort after all tests passed; the next run exited 0), `make lint` clean. Live verify after the next daemon restart.
- **Next**: commit the calibration batch; G5 verdict; feature 04 (wake word).

## Current step — 2026-12-09: D12.1 + D12.3 fixed; combined live audit re-run (code changes committed as b3eaf9c)
- **User instruction**: "commit memory updates ... Fix D12.1/D12.3 ... and then re-run combined live audit".
- **Committed** `935a9fb` `docs: memory sync — record the D12.2 live audit` (4 files, +24/−7).
- **D12.1 fixed**: new fast path (reason `browser_target`) fires the browser route when a web target (http(s) URL or bare domain) appears with a browser cue ("open", "go to", "visit", "browser"); `extract_web_target` in `src/l6_agents/browser_agent.py` extracts the first web target, and `parse_task` turns a bare domain into a `goto` to `https://<domain>`; non-http(s) schemes (`file:`, `javascript:`) stay rejected.
- **D12.3 fixed**: the recent-facts recall path ("what do you know about me?", "what did I ask you to remember"?) returns the deterministic fact list via `_facts_list_reply` (facts joined on `"; "`, terminal full stop) instead of an LLM-merged run-on; `_fact_omitted` removed (its only caller was the dropped-fact fallback this path no longer uses).
- **Docs updated**: `docs/DEFERRED_ISSUES.md` (D12 section now "Fixed (2026-12-09)"), `CHANGELOG.md`; `config/system_prompts.json` (`recent_facts_prompt` removed with the code path).
- **Live re-audit** (daemon restarted with the new code, SearXNG up, frames in `/tmp/live_ws_frames3.jsonl`; all 9 turns idle): memory turn answered "You've asked me to remember 5 things: Your mom's name is Rajani; Your favorite genre of music is jazz; Your name is Rishi; Your sister's name is Maya; Your passport expires in June 2031."; both browser turns (turn 7 "open the browser to example.com and tell me the page title", turn 8 "open example.com and tell me the page title") routed via the new fast path, navigated `https://example.com` and extracted the page ("Example Domain"); chat/direct/notes/coding/research/refinement turns unchanged.
- **Code changes committed** `b3eaf9c` (13 files, +100/−78).

## Current step — 2026-12-09: D12.2 batch committed; live /ws audit of all routes done
- **User instruction**: "Commit the batch (code, tests, docs, memory) ... and then Live /ws re-check of a research thread plus a refinement ("what about the downsides") with the daemon + SearXNG up, to confirm the refinement now answers with [n] citations and inherited base sources. and then Full combined live audit of all routes (the remaining parked item, D12.1 and D12.3 still open)."
- **Committed** `b2b6511` `feat: route research refinements through the cited pipeline` — 11 files, +281/−35, no footer, nothing pushed.
- **Live audit (daemon + SearXNG up, one /ws connection, text frames, `speak:false`)**: chat ("what's the weather like today?"), direct ("what time is it in Tokyo?"), memory_access ("what do you know about me?"), notes ("read note groceries"), research ("research health benefits of green tea"), research refinement ("what about the downsides"), coding ("write a python script that prints hello world"), browser ("open the browser to example.com and tell me the page title"), chat ("open example.com and tell me the page title").
- **D12.2 confirmed live**: the refinement turn routed via `research_refinement`; the daemon log shows the base query search + the new angle search (`the downsides green tea`) with fetch/extract/rerank; the LLM reply carried `[n]` markers (live: `[14]`; offline reproduction: `[7][13][15]`); the research frame carried `sources`; an existing `research_refinement` trace row showed `citation_support: 1.0`; an in-process `_refine_cited` reproduction showed `last_sources` inheriting base + new sources (base: NCCIH; new: Prevention, timesofindia, verywellhealth) with support 1.0.
- **D12.1 still open**: "open the browser to example.com and tell me the page title" goes to chat; "open the browser to example.com ..." routes to browser but BrowserAgent answers "needs an http(s) URL or an action".
- **D12.3 still open**: "what do you know about me?" recall lists the stored facts run together in one sentence (now ". "-separated after each fact's period, not one per line or "; " join).
- **No code changes from the live audit**.

## Current step — 2026-12-08: P5 deep research BUILT (mechanics live-verified; 10-question set pending)
- **User instruction**: "park the ones not fixed so we will not skip it and then commit fixes and then move to next P" → D12 parked in `docs/DEFERRED_ISSUES.md`, fixes committed `841f415`, now building P5.
- **P5 scope (plan §6)**: `research/plan.py` — planner → ≤4 sub-questions → bounded per-question research → per-question synthesis → final report with a source table; durable job row + ordered step events; report saved as an artifact and to the research thread. Rollback `research.depth: quick`.
- **Carries D12.2**: refinements/thread answers should stop bypassing citations; P5 owns research synthesis, so the follow-up path gets citations here or is re-deferred with a reason.
- **Built**: `src/l6_agents/research/plan.py` (`plan` → `gather` (2 workers) → `cited_section` → `assemble`), `Report`/`Section`/`Step`, `search_query` shaping, `save_report` to `data/artifacts/research/`; `ResearchAgent.deep()` + `run(deep=True)`; conductor reads `research.depth`; processor uses `deep_research` budget + job kind, adds the run's steps to the trace and the summary to `SessionState.last_research_report`.
- **Config/prompts**: `research.depth: quick|deep`, `research.deep.{max_questions,concurrency,max_pages_per_question,budget_s}`, prompts `plan_prompt`, `section_prompt`, `section_retry_prompt`, `section_no_evidence`.
- **Two defects found building it**: (1) the shared cross-encoder segfaulted with two sub-questions scoring at once — `Reranker.score` is now serialised under its lock; (2) full-sentence sub-questions returned zero hits — `search_query()` strips the question word and `gather` retries with the terms.
- **Live (2026-12-08)**: "How do noise-cancelling headphones reduce low-frequency noise?" → 4 sections, **634 words**, `support 1.0`, 9 unique sources, 33.6 s, report at `data/artifacts/research/how-do-noise-cancelling-headphones-…-171017.md`; steps ordered plan → gather×4 → synthesize×4 → assemble.
- **Checks**: `make test` **902 passed / 85.68 %**, `make lint` clean (182 files).
- **The 10-question acceptance set ran (2026-12-09) and passed** (all 10 final reports >=600 words, every section cited, no duplicate sources; four borderline questions re-run once); `research.depth` flipped to `deep` (rollback `research.depth: quick`).
- **Parked: D12.2 stays open** — refinements still take the snippet path; inheriting the thread's citations is a design change not made.
- **Committed 2026-12-08** (user approved, "park this … and then commit P5 and update Ai memory"): `3a7f3d1` `feat: plan up to four sub-questions and write a cited report` — 17 files, +977/−35, no attribution footer, no forbidden paths, nothing pushed.

## Current step — 2026-12-08: P4 DONE (search → fetch → extract → rerank → cite); awaiting commit approval
- **User instruction**: "commit memory and start P4" → memory sync committed `f68e5ad`; P4 built and verified; **no commit yet** (AGENTS.md §3).
- **Deps (approved: "do what is best for the software yet staying secure and within the device limits")**: `trafilatura 2.4.0` + `curl_cffi 0.17.0` installed (+28 MB); **Scrapling rejected** — `scrapling[fetchers]` 0.5.3 hard-imports `patchright` (+136 MB second browser stack) and took the venv to +682 MB against the 600 MB ceiling. Recorded as a dated `last-plan.md` §13 amendment. Playwright pinned to `>=1.65` because the cached browser builds are 1255 and a downgrade to 1.62 looks for 1234 and fails at launch.
- **Built**: `src/l6_agents/research/{search,fetch,extract,rerank,cite}.py` (five stages, typed dataclasses down the chain), `docker/searxng/{docker-compose.yml,settings.yml}` + `scripts/searxng.sh` (start/stop/status/logs on `127.0.0.1:8081`, JSON API verified: 24 results, no unresponsive engines).
- **Wired**: `ResearchAgent._cited_research` (pipeline for plain research turns when `research.pipeline`, falls back to the snippet path on provider outage / unreadable pages / refusal), `ResearchAgent.citation_support`, conductor payload `citation_support`, `SessionState.last_citation_support`, `TurnTrace.citation_support`, prompt `agents.research.cited_prompt`, config `research.{pipeline,search,fetch,extract,rerank,cite}`.
- **Verified**: `make test` **882 passed, coverage 85.73 %** (floor 85); `make lint` ruff + mypy clean (180 files); `make budget` green (+310 MB venv growth, 0 heavy processes after stopping the container). Live: "health benefits of green tea" → 4 fetched pages, 8+ passages reranked, 3 cited sentences, `citation_support 1.0`; browser fetch of example.com = 200/1,989 chars; uncited sentence dropped by the audit as designed.
- **Fixed live**: browser escalation now tests raw HTML length (a 21 KB static page no longer launches Chromium); Playwright version/browser-build mismatch surfaced by the `scrapling` install and fixed by restoring 1.65.3.
- **Committed 2026-12-08** (user approved, "Commit P4"): `10801d7` `feat: make research read the pages it cites` — 30 files, +1890/−5, no attribution footer, no forbidden paths, nothing pushed.
- **Live audit ran** (2026-12-08, 8 turns over `/ws`, SearXNG up):
  - **Passes**: all 8 routes answered with 0 error frames — chat, direct (clock), `memory_access`, `notes`, `research`, research refinement, `coding`, `browser`. Every trace has a `turn_id`, a cost and no `deadline_hit`; `/health` chain `groq → gemini → ollama` all ready; today's spend $0.0315 over 65 priced calls; 10 research job rows all `done`; budget green.
  - **Citations**: research turn `support=1.0`, 2 sources, 17.99 s (acceptance p95 ≤ 25 s holds on this sample); refinement turn took the snippet path (`support=None`) and 13.3 s.
  - **Defect found and fixed**: research/coding calls inside a **streamed** turn had no `turn_id` → trace `cost_usd: 0.0`. Cause: the streaming path opens no `turn_scope` (deliberate), so worker-thread calls saw an empty ContextVar. Fix: `turn_trace.run_in_turn()` + `_run_route` passes the id into the worker's copied context; live re-check shows cost on every route.
  - **Defect found and fixed**: "open example.com and tell me the page title" matched `open_app` → `osascript` error. `PatternMatcher` now refuses URL/domain targets for `open_app`/`quit_app`.
  - **Reported, not fixed (out of P4 scope)**: the `browser` route needs the literal keyword ("open the browser to example.com …" routes there, but `BrowserAgent` answers "needs an http(s) URL or an action" for that phrasing); research follow-ups/refinements still use the snippet path, so they carry no `[n]` citations and can restate the base answer; the memory answer concatenates facts without spaces.
  - **Procedure note**: run `make budget` as its own command — a shell line containing "searxng" is itself matched by the heavy-process scan.
- **Uncommitted after the audit**: `src/l5_orchestration/processor.py`, `src/shared/turn_trace.py`, `src/l4_router/pattern_matcher.py`, `src/tests/unit/test_orchestrator_processor.py` (+ CHANGELOG, scripts/searxng.sh, memory). `make test` 884 passed / 85.75 %, `make lint` clean (180 files).
- **Note**: `./scripts/searxng.sh stop` then an immediate `make budget` reads the tearing-down `docker compose` command as a `searxng` heavy process — wait a few seconds.

## Previous step — 2026-12-08: P3 DONE (gateway, fallback chain, cost ledger) → committed
- **User instruction**: "commit P2 and begin P3 … we will test everything together at once at last" → P2 committed, P3 built, **no live full-suite audit yet** (that comes when the user asks for the combined test).
- **P2 committed** as `0f13f6b` `refactor: make one dispatcher decide every turn` (28 files, +1967/−1206, no attribution footer). Nothing pushed.
- **G6 executed** ("begin P3"): `litellm 1.112.3` installed in `.venv-tts` (+251 MB measured, inside the 600 MB venv-growth ceiling); `pip check` clean; `browser_use` / `livekit.agents` / `llama_index` still import.
- **Built**: `src/l3_llm/gateway.py` — `LLMGateway` (chain from `llm.provider` + `llm.fallback_chain`, per-attempt `timeout`, 429 hint retry, failover on 401/5xx/timeout, streams only fail over before the first token), `CostLedger` (`llm_usage` table: provider/model/tokens/USD/`priced`/`turn_id`, `summary()`, `turn_total()`, `recent()`), `gateway_status()` for `/health`, `CallUsage`/`LLMReply`/`ChainEntry`, `GatewayError`. Pricing: `llm.pricing` overrides, then litellm's `model_cost`; unknown = unpriced, never free.
- **Wired**: `LLMProcessor` and `AgentLLM` route through the gateway unless `llm.gateway: legacy` (rollback, still tested); `processor._record_cost` copies the turn's ledger total into the trace (`tokens_in`/`tokens_out`/`cost_usd`/`model`); `/health` gained an `llm` block (chain + readiness + today's spend). Config: `llm.gateway`, `llm.fallback_chain`, `llm.gateway_timeout_s`, `llm.pricing`, `llm.gemini` block.
- **Bug found live and fixed in the same change**: the streaming turn id lived in a `ContextVar` and its token was reset from a different asyncio task → `Token was created in a different Context`, `Frame handling failed`, second turn of a conversation got no frames. Streaming now passes `turn_id` explicitly; `turn_scope` tolerates a cross-context reset; the streamed OTel span uses `start_span`/`end()` (it was logging "Failed to detach context" on every streamed turn).
- **Verified**: `make test` **846 passed, coverage 86.34 %** (floor 85) — the macOS teardown abort after the summary still appears intermittently (pre-existing, recorded in LIMITS); `make lint` ruff + mypy clean (173 files). Live `/ws`: two chat turns answered, ledger rows attributed to their `turn_id`, trace cost $0.00041–$0.00047 per turn; **failover proven** with a temporary `groqbad` provider holding an invalid key → log `Provider groqbad unavailable: … Invalid API Key`, turn answered by groq; `/health` showed the configured chain. Temp provider and config restored (`git diff config/settings.yaml` = only the intended additions). Daemon stopped.
- **Plan deviation recorded** (`last-plan.md` §13): chain is `groq → gemini → ollama` rather than `groq → openrouter → ollama` — no OpenRouter key exists here, `GEMINI_API_KEY` does. Config-only swap later.
- **Committed 2026-12-08** (user approved, "commit P3 as one change"): `2f3c1cc` `feat: give every model call a fallback chain and a price` — 23 files, +1508/−44, no attribution footer. Nothing pushed. Memory sync for this commit is the only uncommitted work.
- **Next**: P4 (search → fetch → extract → rerank → cite) per plan §6, or the combined live audit the user wants ("test everything together at once").

## Previous step — 2026-12-08: P2 DONE (single dispatcher, real tools) → committed
- **G3 executed** ("start P2"): `pydantic-ai-slim==1.107.11[openai,mcp,evals]` + `openai>=2.7.2,<3` in both `.venv` and `.venv-tts`; `pip check` clean in both. 2.79 was rejected because it needs `openai` 3.x, which breaks browser-use / livekit-agents / llama-index-llms-openai.
- **Built**: `conductor.py` (ordered fast-path table → `ReasonCode`; one pydantic-ai agent with typed `RouteChoice`; keyword map default + fallback), `tools.py` (9 typed tools, pydantic-validated arguments, JSON schemas, failure-returning `ToolResult`), `intent.py` (was `fsm_nodes.py`), `processor.py` rewritten around `conductor`.
- **Deleted**: `fsm_edges.py`, `orchestrator.py`, `state_manager.py`, `supervisor_agent.py`, `langgraph`.
- **Verified**: 821 passed at 86.26 % coverage, lint clean, `make budget` within limits, live 12-turn `/ws` run + 3 turns (vault/research/refinement).

## Previous step — 2026-12-07: P0 + P1 done, P2 next
- **P0 (measurement + workspace)**: `make budget` gate live (`src/l9_infrastructure/resources.py`, `scripts/measure_resources.py`, `budget:` ceilings in `config/settings.yaml`), baseline recorded (idle 0.07 GB, 216 GB free, 8.6 GB venvs, 585 MB Playwright cache, 0 heavy processes), gate proven to fail. 33 skills vendored into `.agents/skills/` with an origin/license README.
- **P1 (trace, deadlines, jobs, single write)**: `src/shared/turn_trace.py`, `src/shared/budget.py`, `src/l9_infrastructure/tracing.py` (OTel spans + JSONL `data/traces/`), `src/l5_orchestration/jobs.py` (SQLite jobs, `resumable()`, `JobRunner`). Processor traces every turn, `_run_graph` enforces the route deadline and returns `turn_budget.degraded_answer`, route reason codes are set, research passes write a job row, and `synthesize_output` no longer double-persists.
- **Verified**: 723 tests (coverage 86.22%), ruff + mypy clean, `make budget` green, live 12-turn `/ws` run = exactly 12 trace lines, forced 3 s research budget = degraded answer in 3.1 s with `deadline_hit: true`.
- **Next (P2)**: build `conductor.py` + `tools.py` (typed tool registry), port routing to pydantic-ai with a fast-path table, then delete `fsm_nodes`/`fsm_edges`/`orchestrator.py`/`langgraph` **after** 60 route goldens pass. Needs G3 (`pip install pydantic-ai-slim[mcp,openai,evals]`).
- **Committed 2026-12-07** (user approved): `d53bfb5` `feat: turn the 16GB device budget into a measured gate` (P0 — plan, skills, budget gate) and `c93941f` `feat: give every turn a deadline and a trace` (P1 — tracing, jobs, deadlines, single write). No attribution footer. Nothing pushed.
- **Open with the user**: approval to commit this memory sync; then G3 (`pydantic-ai-slim`) to start P2.
- **Do not** commit before explicit approval.

## Previous step — 2026-12-07: `last-plan.md` rewritten (v2), ADR-009 void
- **User instruction**: drop the old architectural decisions, think with a fresh mindset, rewrite the plan; the only restriction is device health. Plus: explain why ragas was "banned" and why LangChain is unused.
- **Answer given**: no ban existed. ADR-009 (2026-08-19) excluded LangChain "until a concrete need appears" and `langchain-community`/`langchain-core` were removed as dead deps (verified again: zero imports in `src/`); LangGraph stayed as the FSM backbone (1.2.11). ragas depends on `langchain*`, so it was isolated in `.venv-eval` to respect that ADR — not because of quality.
- **`last-plan.md` rewritten in full (426 lines, v2)**: one pydantic-ai runtime replacing the LangGraph FSM after parity; litellm gateway with fallback chain + cost ledger; **self-hosted SearXNG** as primary search (the service catalog only returned a paid sponsored SERP vendor, so no vendor lock-in) with ddgs as keyless fallback; Scrapling + trafilatura fetch/extract; cross-encoder rerank; sentence-level citation binding; hybrid memory (SQLite FTS5 + vectors + RRF + rerank + entity graph) with `bge-small-en-v1.5`; **whisper.cpp instead of openai-whisper (no torch)**; durable SQLite job table; OTel spans + JSONL trace; ragas in `.venv-eval`, promptfoo for conversation evals; files/documents/images/vision parity; skills runtime from `.agents/skills`; ag-ui + canvas + step timeline UI. New §2 parity scorecard makes "as good as ChatGPT" measurable; §4 device contract (idle ≤ baseline+15 %, research ≤ 4.5 GB, no torch, no model >8B, zero extra daemons); §5.5 excluded list is binding; P0–P12 phases; gates G1–G11.
- **Memory**: ADR-035 written (supersedes ADR-009); session_log appended.
- **Awaiting**: approval of G1–G3 to start P0/P1 (skills copy, OTel, pydantic-ai), the **G-Search** decision (keyed vendor vs keyless SearXNG+ddgs), and confirmation that deleting LangGraph at P2 is wanted.
- **Do not** commit before explicit approval.

## Previous step — 2026-12-07: production-grade rebuild, starting from research (branch `feature/production-assistant`)
- **Branch**: `feature/production-assistant` cut from `main`; the previous uncommitted fixes came along and stay uncommitted.
- **User goal (explicit)**: a production-grade assistant with ChatGPT-level capability; the developer/architect role is delegated to the assistant. UI-tools (`/Users/rishi/Code/Psnl-Projects/UI-tools`) must be used to their full extent (they are design/UI skills plus `ag-ui` and `playwright-mcp`; no research/backend tooling).
- **Done this step**: architecture audit read directly from code (not docs) and reported — layered prototype with production touches, not production-grade as an agent platform. Key defects identified: no agentic loop (empty tool schemas, keyword dispatch), four competing routing layers, global `state_manager` writes from `Orchestrator.run`, duplicate turn persistence (`synthesize_output` + `processor._store_turn`), duplicated context retrieval, unused `ExecutionTrace`/metrics, no turn deadline/cancellation, scraping-based research with no fetch/extract or inline citations, no behavioural eval harness.
- **`last-plan.md` written (repo root), 2026-12-07** — the binding build plan: D1–D10 done-criteria, full tool inventory (pydantic-ai, litellm, Scrapling, ragas isolated in `.venv-eval`, ag-ui, playwright-mcp, Agent-Reach, last30days, codebase-memory-mcp, Trail-Code, CLI-Anything, whisper opt-in, linger reference-only, graft/ponytail/t3code/agency-agents/claude-plugins, all UI-tools design skills), 16 GB device-safety ceilings + `CASPER_NO_HEAVY`, target file map, phases P0–P9 with tests/acceptance/rollback, risk register, gates G1–G10, and change control (deviations need a dated approved amendment).
- **Awaiting the user**: approval of gates G1–G3 (skills copy, pydantic-ai, Scrapling) to start P0/P1, plus the G-Search decision (keyed search provider vs keyless ddgs).
- **Do not** commit before explicit approval.

## Previous step — 2026-12-07: spoken-split, acknowledgment and confirmation fixes (uncommitted)
- **`_split_spoken`** (src/l5_orchestration/processor.py): a chunk now ends at the last sentence end within the limit instead of cutting mid-sentence via the word-boundary fallback; the word-boundary/hard-limit fallback only applies when no sentence end exists in the window.
- **Bare acknowledgments no longer re-run research**: the `immediate` refinement rule (previous research answer ended with "?") excluded `_is_confirmation` utterances ("ok", "yes", "sure", "yeah sure", …), so they route to chat; "thank you"/"thanks"/greetings were already blocked by the `ui.research_followup.greetings` list.
- **Tests added** (src/tests/unit/test_orchestrator_processor.py): `TestSplitSpoken` (4 cases: chunk ends at a sentence boundary, short text in full, no mid-sentence cut when a boundary is in window, word-boundary fallback with no punctuation) and `test_acknowledgement_after_research_question_is_not_a_refinement` (parametrized ok/yes/sure/yea sure/thank you/thanks).
- Search-snippet truncation mid-sentence comes from the search engine (ddgs `body`), outside this repo; the spoken research chunks inherited the mid-sentence cuts and are fixed by the `_split_spoken` change.
- **Live /ws conversation test (2026-12-07)**: daemon (`python -m src.main`) driven with text frames (`speak:false`). Turns: "Good evening" → chat; "ok" → chat; "thank you" → chat; "what is today's date?" → direct (correct date/time); "regional variations"/"the downsides"/"tell me more" → chat (no research thread existed). The research turn could not complete live (ddgs search unreliable here; it hung >4 min), so the research-dependent follow-ups (refinement, more-detail) are covered offline by the new tests and the existing tell-me-more tests.

## Previous step — 2026-12-06: L1/L2/L9 unit tests added, coverage 80.71% → 84.95%, uncommitted
- **Why**: `src/l9_infrastructure/` was never imported by a test (0% of 147 statements) and the L1 protocol/UI modules plus the L2 error paths were unexercised, so the 80% floor was held by other layers alone.
- **`src/tests/unit/test_frontend_layer.py`** (31 tests): audio-chunk encode/decode round trip and malformed frame, layer re-exports, waveform envelope (per-window RMS, short buffer, silence) and amplitude normalisation, `WebSocketManager` register/unregister/broadcast incl. the full-queue back-pressure path, and the HTTP surface — `/health` (ready *and* unreachable Ollama), `/tts` (200/400/503), index + missing-build page, `/vrm`, `/assets` with traversal refusal, favicon/icons, artifact history + download + 404, and lazy `get_pipeline()`.
- **`src/tests/unit/test_speech_layer.py`** (15 tests): the four L2 error classes (code/layer/message/trace_id), layer re-exports, STT one-shot join, partial-update throttling, stream-update failure keeping the last transcript, `end()` closing a failed stream, VAD inference failure reading as no speech, turn-detector config defaults + reset, Smart Turn bad-ONNX fallback (cached, no exception) and empty/odd-length audio.
- **`src/tests/unit/test_infrastructure.py`** (24 tests): compose `up`/`down`/`ps` command lines, INFRA_* error codes, `SystemHealth`/`ModelStatus`, health mapping up/down + `_tcp_check` address, memory sampling, CRITICAL/low-memory warnings (deterministic by stopping after the third sample), start idempotency + join, stop-without-start, Ollama `is_running` (ok/refused), `start` skip vs spawn, `list_models` (list, non-list payload, HTTP error), signal registration + shutdown event + `run_forever` ordering.
  All host calls are faked (`subprocess`, `requests`, `psutil` sampling, `asyncio.get_event_loop`, `socket.socket`); nothing touches Docker, Ollama or the real vault.
- **Floor raised**: `pyproject.toml` `fail_under` 80 → **84** (measured 84.95%), per the file's own "raise it as tests are added" rule; `docs/CONTRIBUTING.md` and `docs/ARCHITECTURE.md` headings/paragraphs updated; CHANGELOG bullet added.
- **Checks**: `make test` **656 passed**, "Required test coverage of 84.0% reached. Total coverage: 84.95%"; `make lint` ruff clean, mypy clean (165 files, +3).
- **Uncommitted**: the three new test files, `pyproject.toml`, `docs/CONTRIBUTING.md`, `docs/ARCHITECTURE.md`, `CHANGELOG.md`, plus the whole D2/D3/D4/D9/D10 sweep from the step below. Nothing pushed.
- **Next**: commit approval for both batches; still open are `black --check` on `src/` (120 files, CI-only) and the parked items.

## Previous step — 2026-12-06: audit debt D2/D3/D4/D9/D10 FIXED, uncommitted
- **D2 packaging**: one manifest. `setup.py` deleted (was a third metadata copy + the lost console script); `setup.cfg` now holds only the `[mypy]` sections mypy reads ahead of pyproject; `pyproject.toml` owns metadata, `[project.scripts] casper = "src.main:main"` and discovery at the repo root (`include=["src*"]`, `exclude=["src.tests*"]`) because the code imports `src.l1_frontend` and `where=["src"]` installed the layers as top-level modules. Dependencies are no longer a fourth list: `[tool.setuptools.dynamic] dependencies = { file = ["requirements.txt"] }` — which also removed the phantom `langchain-community` dep (ADR-009 excludes LangChain). Verified in a throwaway venv: `pip install -e . --no-deps` OK, entry point registered, `import src` / `src.l5_orchestration` resolve, wheel = 110 files under `src/` only, no tests.
- **D3 coverage**: CI's `--cov=../../src` (→ `/src`, 0% collected) is `--cov=src` plus `--cov-report=term`. Measured the truth first: the entry's "real 34%" was stale — **80%** of 6191 production statements (88% counting `src/tests`, which only means the tests import each other). Pinned `[tool.coverage.run] omit=["src/tests/*"]` + `[tool.coverage.report] fail_under = 80`, so `make test`/CI fail on regression; verified the gate exits 1 when set above reality. `docs/CONTRIBUTING.md` + `docs/ARCHITECTURE.md` state the floor next to the 90% target.
- **D9 RAM rule**: `ModelManager` now reads `models`/`concurrency` from `models.yaml`, `prepare()` unloads the resident model when `max_active_models` is 1 and warns past `ram_budget_gb`, and a `get_model_manager()` singleton is called before **every** Ollama call (supervisor generate + stream, supervisor tool dispatch, agents' local path). `src/tests/unit/test_model_manager.py` (7 tests). Live check: the unload POSTs are accepted with `done_reason: "unload"`. **Limit discovered**: `/api/ps` was flapping because an unrelated app in another project (`faceless/autoclip`) keeps `qwen3:8b` warm — the rule is per Casper process, recorded in D9 and ADR-034.
- **D10 recall**: `_answer_is_grounded` requires the reply to carry a distinctive token from the retrieved note that the question did not contain; a fabrication is replaced by `no_stored_fact`. First live run exposed a false positive (it replaced the model's own honest "I don't have anything stored"), so `_is_no_fact_refusal` now recognises the configured refusal and passes it through. Two new tests; live 10-turn memory run: jazz answered, "favourite classical music composers" refused (the original failure mode), honest refusal untouched, 0 grounding misfires.
- **D4 frontend story**: the TS *was* built since the audit (27 `.ts`/`.tsx`, React 19 + Vite + Tailwind, Vitest + Playwright) — so the stale half was the docs and Docker. LLD §1 rewritten against the code (module map, HTTP endpoints, AudioWorklet mic path, full `/ws` frame tables); `webui` compose service + `docker/Dockerfile.webui` deleted (they pointed Open WebUI at `backend:8000/v1`, which returns 404 — verified); `Dockerfile.backend` builds the UI in a `node:22-slim` stage because `frontend/dist` is git-ignored; new repo-root `.dockerignore` replaces the dead `docker/.dockerignore` (the context is the repo root); `ports.webui` removed.
- **D8**: unchanged by decision (ADR-009) — no action was due.
- **Checks**: `make test` **586 passed**, coverage 80.71% ≥ 80 floor; `ruff` + `mypy` clean (162 files). Five live conversation runs over `/ws`, one after each fix: general 12 turns (D2), routes 9 (D3), general 12 (D9), memory 10 twice (D10, the first run being the one that exposed the false positive), general 12 (D4) — every run 0 empty replies, 0 turns without audio, 0 error frames.
- **Docs/memory**: `docs/DEFERRED_ISSUES.md` D2/D3/D4 resolved, D9 "ENFORCED", D10 "GUARDED" with the third mitigation; CHANGELOG under Unreleased; ADR-034; `system_state.md` debt-sweep entry + deployment line corrected.
- **Uncommitted**: all of the above. **Not pushed** (unchanged decision).
- **Next**: nothing agreed; candidates are the CI remainder (`black --check` on 120 files, workflows only on `main`) and the parked items (G5 verdict, L9 calibration).

## Previous step — 2026-12-06: docs/memory refresh DONE (D1 closed, state checkboxes corrected)
- **D1 closed** in `docs/DEFERRED_ISSUES.md`: verified before writing that the audit finding no longer holds. `src/shared/utils.py` caches and exposes `settings()` / `get_setting()` / `system_prompts()` / `get_system_prompt()`; 42 source and test modules call them; `config/models.yaml` is read by `src/l3_llm/agent_llm.py:142`; `.env` loads through `get_env()`. Entered as RESOLVED with the evidence, not deleted, matching how D7 and D11 were retired. `config/error_codes.json` remains a Python mirror (`src/shared/error_codes.py`) by design — noted inline.
- **`system_state.md` refreshed** against real history: six "Uncommitted" claims replaced with the commits that actually landed them (41ebacd, 5997284, 7e688cc, 75bc12d, 8e111c7); SmartTurn's stale hashes `0f73137`/`d718b37` were **orphaned** (unreachable from any branch after the rebase) and are now `42179e7` on `main`; the "Next" line and the Qwen3-TTS bullet now describe the real state (TTS installed and merged, only G5 left; CI is the next area); added dated entries for L1/L4/L5 (`eab8de9`) and L8 (`7b4e10b`). Historical phase sections below the as-built block were deliberately left alone — they are labelled historical and the block wins.
- **Not committed yet**: `docs/DEFERRED_ISSUES.md`, `.ai-memory/system_state.md`, this memory sync. Awaiting the user's word.
- **Next**: still nothing agreed for CI; push stays on hold until the user lifts it.

## Previous step — 2026-12-06: L8 HF cache cleanup COMMITTED (7b4e10b), push DEFERRED by the user
- **L8 done**: deleted every stale Hugging Face `.incomplete` blob under `~/.cache/huggingface` (10 files: abandoned OmniVoice download of 2026-08-13 plus the interrupted Qwen3-TTS download of 2026-11-29). The documented "~2.4 GB" was stale — the real figure was **5.6 GiB**; the cache went 9.1 GB → 3.5 GB. Checked first: no process held the files (`lsof`), `k2-fsa/OmniVoice` is referenced nowhere in the repo (abandoned experiment), every snapshot symlink in both affected repos still resolved afterwards, and the complete `Qwen3-TTS-…-6bit` weights were untouched. Nothing at runtime changed.
- **Docs**: `docs/LIMITATIONS.md` L8 rewritten — the blob bullet is gone, what remains is the by-design item (audit daily/weekly notes stay in the vault; test facts never do), with the cleanup recorded inline. No CHANGELOG entry: no behaviour changed.
- **Push BLOCKED, then deferred**: `git push origin main` was rejected by GitHub **secret-scanning push protection**. Commit **41ebacd** contains a literal `gsk_…` string in `src/tests/unit/test_notes_agent.py:358,378` — sample text for the API-key redaction tests (`gsk_zQy…`, also present in `d9b5251` on `feature/qwen3-tts`, nowhere else). Nothing was published: `origin/main` is still `80da9be`. The user's call (2026-12-06): **ignore the string and do not push for now** — CI checks need work first, so local-only is fine. No history rewrite, no GitHub unblock, no test-file edit.
- **Committed** as `7b4e10b` `docs: record the HF cache cleanup and mark L8 by-design` (3 files, 25+/9−) at the user's request, no attribution trailer.

## Previous step — 2026-12-06: L1 + L4 + L5 FIXED and COMMITTED (eab8de9)
- **L1 per-connection sessions**: new `src/l5_orchestration/session.py` (`SessionState`, `session_scope`, `current_session`, `new_session`). `webui_server` creates one per accepted socket and runs each frame inside it; `OrchestratorProcessor`'s turn fields became properties over the current session; `get_conversation_memory()` resolves to it; `_run_graph` propagates the context into its worker thread. `CasperState` gained `research_refinement` and the research flags now travel on the invocation state, so two clients cannot swap threads. Shared by design: models, vault, persisted research threads. Outside a connection everything falls back to one default session.
- **L4 research voice cap**: `research.max_spoken_chars: 320`, sentence-boundary split, `agents.research.more_detail_cue`; the full answer stays on the session + thread; `research.more_detail_starts` speaks the next slice with no new search; `agents.research.no_more_detail` when nothing is left (chat used to improvise more claims). Under-cap answers are spoken unchanged.
- **L5 note target**: `storage.notes_state_file` (`data/state/notes.json`, atomic, best-effort), written on create/append and read when a session is created.
- **Checks**: `make test` **577 passed**; `make lint` ruff + mypy clean (161 files). New `src/tests/unit/test_session.py`; L4 tests in `test_orchestrator_processor.py`; a session test in `test_webui_frames.py`; a `conftest.py` autouse fixture keeps the notes state file in `tmp_path`.
- **Live** (`/ws`, daemon restarted twice): connection A recalled "Good evening, Casper." while a fresh connection B answered "I don't have a record of the very first thing you said"; research answered 242–350 chars with the cue, "tell me more" gave 287–324 char continuations with no new search, and a third request when exhausted answered "That is the whole answer, sir. Say 'look for other sources'…".
- **Docs**: LIMITATIONS L1/L4/L5 deleted (header notes gaps = fixed), `docs/API.md` per-connection note, CHANGELOG, ADR-033.
- **Committed**: user approved; **eab8de9** `fix: isolate conversation state per connection and cap spoken research` — 21 files, 657 insertions / 94 deletions, no attribution footer (`grep -ci codebuff` on the body = 0). `main` is 73 commits ahead of `origin/main`; nothing pushed.
- **Next**: plan 04 wake word once `data/wake_samples/` has recordings; plan 05 needs the user's five decisions.

## Previous step — 2026-12-05: history rewritten + save-claim guard COMMITTED (8e111c7)
- **Commit messages de-attributed**: the `🤖 Generated with Codebuff` / `Co-Authored-By: Codebuff` footer was in 14 commits on `main` and 12 on `feature/qwen3-tts` (two spacing variants). All branches were unpushed (`origin/main` had none), so `git filter-branch --msg-filter` rewrote just those messages: `main` 8760b26 → **fa76e76**, `feature/qwen3-tts` d718b37 → **5dcbbac**; 0 occurrences left on any branch, commit count still 87, every tree byte-identical (`git diff 8760b26 HEAD` empty). `refs/original/*` kept as the recovery ref.
- **Standing rule**: `AGENTS.md` §3 got rule 5 — never add AI attribution trailers to commit messages.
- **P1 save-claim defect FIXED**: chat can no longer claim a memory write. `chat.save_claim_patterns` (6 regexes, `config/settings.yaml`) matched per sentence in a chat reply is replaced with `system_messages.chat_no_save_claim`, keeping the emotion tag; applied to both the streamed chat path (`processor.stream`, sentence-buffered so no added latency) and the non-streamed `chat` node, and the replacement is what gets stored for the turn. `memory_access` confirmations are untouched (they are true and composed from config).
- **Checks**: `make test` **566 passed**; `make lint` ruff + mypy clean (159 files).
- **Live** (`/ws`, daemon restarted, 4 turns): both complaint turns answered honestly ("I don't have the ability to store that information myself"), the third routed `memory_access` and answered honestly, the control chat turn normal; vault unchanged (Rajani / jazz / Rishi), no sidecar written. The model happened not to claim a save in those turns, so the guard itself is proven by the unit test rather than by a live claim.
- **Committed**: user approved; **8e111c7** `fix: stop chat claiming memory writes it never made` (10 files, no attribution trailer). `main` is 72 commits ahead of `origin/main`, nothing pushed. The `.ai-memory` files changed by this entry are the only uncommitted work.
- **Next**: (resolved 2026-12-06 — L1/L4/L5 taken first).

## Parked by the user — 2026-12-06 (not next steps; do not raise as outstanding)
1. **G5 TTS listening verdict** — `audio.tts_provider` stays `kokoro` (`bm_lewis`). Qwen3 backend is installed and working, samples sit at `/tmp/casper-tts-kokoro.wav` and `/tmp/casper-tts-qwen3-ryan.wav`. Revisit only if the user brings up the voice. `docs/LIMITATIONS.md` L7 status updated to parked.
2. **SmartTurn own-mic calibration (L9)** — live on synthetic clips (`threshold: 0.5`); no own-mic session. L9 status updated to parked.
3. **Routing nit** — "I'll note that down." still routes `memory_access` rather than chat. Left as-is; parked.
Parking means the items stay unfixed by choice and no work starts on them without the user asking.

## Previous step — 2026-12-04: longer live audit DONE; one P1 defect awaiting the user's call
- **22 turns over `/ws`**: 0 empty replies, 0 turns without audio, 0 error frames. Memory store → correction → forget cycle worked and the vault ends byte-identical; the two notes turns behaved (search: no matches; "New Note": refused as ambiguous); clock, unknown-timezone and weather answers were all honest; research + "what about the downsides?" both used the research path with citations.
- **Defect (P1, unfixed)**: "You were supposed to save that." → chat claimed "I've saved your favorite tea as oolong again" although no store happened and the fact had just been forgotten. The prompt forbids save claims but the model ignored it, so it needs a deterministic guard.
- **Latency**: first audio 759–820 ms (direct), 1257–2696 ms (memory), 2075 ms (coding), 4174–4345 ms (research, ~50 s spoken — known L4).
- **Open question for the user**: deterministic save-claim filter vs a fixed reply for complaint turns; also whether "I'll note that down." should stay on `memory_access`.
- **Uncommitted**: this memory entry (session log + active task).

## Previous step — 2026-12-04: plan-status correction + verification DONE
- **Plan 02 header corrected**: it claimed "Phase 0 install/download pending G3/G4" on `feature/qwen3-tts`, while Phase 0 ran on 2026-11-29 and the branch is merged. It now reads implemented + merged to `main`, with G5 as the only open item.
- **Phase 5 ticked**: `docs/API.md`, `setup-rishi`, CHANGELOG, ADR-023 and the test/lint line were all done, so they no longer read as outstanding. Phase 4 A/B items stay unticked (G5 pending).
- **End-to-end**: `make smoke` PASS — transcript "What is the weather like today?", 589 200 B audio, first audio 1 973 ms against a 15 000 ms budget.
- **Live conversation**: 10 turns over `/ws` with `speak: true` — 0 empty replies, 0 turns without audio, 0 error frames; routes chat/direct/memory×2/research+refinement/coding/chat×3; vault untouched (Rajani / jazz / Rishi). Transcript `data/artifacts/live_audit_smartturn12.jsonl`.
- **Uncommitted**: plan 02 + this memory set; commit needs approval.
- **Next**: commit if approved, then G5 listening verdict and own-mic endpointing calibration.

## Previous step — 2026-12-04: E5 SmartTurn v3.2 endpointing COMMITTED; branch work awaiting user verdicts
Committed `0f73137` (feature + docs) and `ef4a424` (memory sync); tree clean, 68 commits ahead of `origin/main`, nothing pushed.
Remaining on `feature/qwen3-tts` is user-owned, not code: G5 listening verdict before flipping `audio.tts_provider` to `qwen3`, and own-mic calibration of `turn_detector.threshold` / `vad_stop_ms` / `max_wait_ms` (L9).
G6 approved ("do the thing"). Plan 03 §17 has the record; ADR-031 the decision.
- **Model**: `models/smart_turn_v3.2_cpu.onnx` (8.68 MB, SHA-256 `2bb0263…967e4f`), fetched by the new `scripts/fetch_smart_turn_model.py` (`--force` to overwrite, checksum verified); `models/` added to `.gitignore`.
- **Spike facts**: ONNX input `input_features (1,80,800)` f32, output `logits (1,1)` which is **already a probability** (complete 0.92, mid-thought 0.136, "Hey Casper" 0.986) — no sigmoid. Features 2–5 ms + inference 11–16 ms on CPU.
- **Code**: `src/l2_speech/smart_turn_features.py` (vendored Pipecat numpy Whisper log-mel), `src/l2_speech/smart_turn_detector.py` (`SmartTurnDetector` + process-wide `shared_detector()`), `voice_session.py` (8 s turn buffer, score after 250 ms pause, re-score after more speech, `max_wait_ms` 3 s / 4 s short, heuristic fallback, `add_pcm_async`), `webui_server.py` (`await add_pcm_async`, `/health.services.turn_detector`).
- **Config**: `turn_detector.provider: smart_turn`, `model_path`, `threshold: 0.5`, `max_audio_s: 8`, `vad_stop_ms: 250`, `max_wait_ms: 3000`, `short_utterance_max_wait_ms: 4000`; `silence_ms` kept for the heuristic.
- **Measured live** (`/ws`, same clips): complete 922 → **377 ms**, "Hey Casper" 1942 → **318 ms**, "I was thinking about" 929 (cut) → **3364 ms** (`max_wait`). `provider: heuristic` reproduced the old numbers exactly; one model load per daemon run.
- **Docs**: plan 03 §17, ADR-031, CHANGELOG, `docs/API.md` (`turn_detector`), `docs/setup-rishi.md` (§2026-12-04), new `docs/THIRD_PARTY.md`.
- **Checks**: `make test` 564 passed; `make lint` ruff + mypy clean (159 files). Daemon is running the new code.
- **Committed**: `0f73137` (16 files: code, config, tests, script, docs) + `ef4a424` (memory). `models/`, `.env`, `data/` stayed ignored.
- **Next**: user's own-mic calibration (`threshold` up if it cuts, `vad_stop_ms`/`max_wait_ms` down if slow); then plan 04 "hey casper" (still blocked on `data/wake_samples/`), and the Qwen3-TTS G5 listening verdict.

## Previous step — 2026-12-04: known-limitations file written, batch being committed, moving to roadmap
- **`docs/LIMITATIONS.md`** now tracks the behavioural limits that are not in-flight defects: L1 process-global conversation state (24-turn buffer, no per-connection session), L2 STT hears "Casper" as "guys" (blocked on wake recordings), L3 no local/provider failover (by design), L4 research answers run 50–55 s of speech (design choice), L5 Notes same-note memory resets on restart, L6 Notes delete + read policy (by design), L7 Qwen3-TTS still not default (G5), L8 housekeeping (~2.4 GB stale HF blobs, kept audit notes). Cross-referenced from `docs/DEFERRED_ISSUES.md`.
- Committed: `ae3f29a` (refinement fix) and `09d2cb3` (limits doc). Tree clean apart from this memory file.
- G5 A/B samples re-rendered: `/tmp/casper-tts-kokoro.wav` (11.5 s) vs `/tmp/casper-tts-qwen3-ryan.wav` (13.5 s, ~18 % slower). User chose "let me listen first" — nothing changed in config; `audio.tts_provider` is still `kokoro`.
- SmartTurn (G6): user asked for the change explained before any download — written out (buffer + model-scored pause at 200 ms, 3 s cap, heuristic fallback via `turn_detector.provider: heuristic`, `/health` reporting, 8 MB ONNX in a new `models/`). Awaiting G6 and the `models/` placement confirmation.

## Previous step — 2026-12-04: limitations closed, full spoken audit done (uncommitted)
- **`make test` teardown crash — CLOSED.** Three consecutive runs exit 0 with 544 passed, coverage 88 %, HTML written; the abort no longer reproduces.
- **Downsides answer — VERIFIED live**, then improved: the answer had the right content but spent ~60 % recapping benefits, so `agents.research.refinement_focus` now tells the summariser to lead with the follow-up angle. Re-verified with audio: ~80 % downsides.
- **Full spoken audit (run 7)** — 27/27 turns with audio, 0 error lines, one 429 waited out (6.4 s), 5 fillers only on slow turns, fact lists 5/5 and 4/4, vault restored byte-identical. Plan §18; transcript `data/artifacts/live_audit_audio_audit7.jsonl`.
- **Checks**: `make test` 544 passed exit 0; `make lint` clean (155 files).
- Next: commit approval for the refinement-focus batch (code, config, test, docs, memory).

## Previous step
**DONE (uncommitted) — all five live-run-5 defects fixed, tested and live-verified (2026-12-01).** Plan §15, ADR-029.
- **P0 no raw sources**: `_summarize` raises `ResearchUnavailable` on `ProviderError`; `run()` answers `agents.research.failed`, clears sources, sets `failed`; the processor no longer stores the thread. Live: two strawberry research turns answered normally instead of dumping 12,913 chars.
- **P1 refinement searches its angle**: `<topic> <focus>` per entity; broader/final retries use the clean query, so `User's additional focus:` can't become a search term.
- **P1 429 retry**: `ProviderError.retry_after_s` parsed from the body/`Retry-After`; wait the hint + `hint_buffer_s` (2 s) under `llm.retry.max_wait_s` (20 s), fail fast above it. Measured live: a boundary retry (+0.25 s) hit a second 429 at 16.4 s; hint + 2 s recovered (10.1 s hint → answer in 14.3 s). Keyword routing knows `look up` / `find out` → research.
- **Live run 6** (27 turns, 8 s pacing): **0 error lines** (was 6 of 33), no raw dumps (longest reply 929 chars), fact lists 5/5 and 4/4, unnamed company asked, no phantom writes, bicycle → research. Only nit: the downsides refinement answers "the snippets have no downsides" — recorded for later weighting, not changed.
- **P2 fact list**: `fact_bullets` reads the default note (source of truth) and merges sidecar records; prompt asks for every fact; limit 10; deterministic second-person list when the model drops one.
- **P3 spacing**: `write_fact` rewrites trailing newlines, so no growing blank lines.
- **Checks**: `pytest src/tests -q` → **540 passed**; `make lint` → ruff + mypy clean (155 files). Live `/ws`: bicycle → research, 3-fact and 4-fact lists complete, store clean, downsides answered. Teal test fact + sidecar removed; note byte-identical to the snapshot.
- **Pending**: commit approval for this batch (7 source/config files + 4 test files + docs + memory).

## Previous step
**DONE — live run 5 audit: 27-turn `/ws` conversation, every reply checked (2026-12-01).** Plan §14.
- **Stayed fixed**: three phantom-write turns refused (log: `Memory store refused, no fact in …`), "So tell me." asks which topic instead of repeating, store/recall/correction/forget, Tokyo clock, Family-note read, honest Notes not-found. Vault byte-identical after the three guard turns.
- **New defects found**: (1) **P0** `ResearchAgent._summarize` returns `"\n".join(snippets)` on `ProviderError`, so a 429 turned a research answer into 12,913 chars of scraped text and stored it as the thread answer with no sources; (2) **P1** a refinement ("What about the downsides?") never searches the new focus and the broader retry searched `health strawberries User` (the `User's additional focus:` suffix leaks into `_broad_query`); (3) **P1** the fixed 2 s 429 retry ignores the provider's "try again in 5–52 s", so 6 of 33 turns answered the sanitised failure line and one of those misrouted "look up the history of the bicycle" to chat; (4) **P2** the fact list enumerates only some stored facts (2 of 5, then 1 of 4); (5) **P3** a store leaves two blank lines in the note.
- **Cleanup**: test podcast fact + sidecar removed (note byte-identical to the snapshot), scraped-dump thread answer replaced with the good summary; `recent_facts()` back to Rajani / jazz / Rishi.
- **Not fixed**: awaiting the user's call on which defects to fix.
- Transcripts: `data/artifacts/live_audit5.jsonl`, `live_audit5b.jsonl` (git-ignored).

## Previous step (uncommitted)
**DONE (uncommitted, with the memory polish) — phantom memory writes stopped (2026-12-01).**
- **Live run 4**: a voice conversation wrote four junk bullets into the real vault and answered each with "Noted. I've saved that to 'Casper Memory'." Three deterministic causes: `i meant`/`what i meant` counted as a correction cue on its own, a bare `save` matched a complaint about Casper's behaviour, and extraction stored the raw utterance (and ignored `FACT: NONE`) when it found no fact.
- **Fix**: `memory.complaint_markers` vetoes memory routing for remarks about Casper (`is_memory_request`, `_is_store_request`, `_is_correction_request`); the store prompt may answer `FACT: NONE`; `_extract_store_target` returns `None`; `_looks_like_fact` rejects questions/meta/complaints and lines under three words; a rejected store is answered conversationally instead of written (fallback `memory_no_fact`).
- **Chat quality**: the persona asks which company when the referent is unnamed, and asks what to hear about instead of repeating its previous reply ("so tell me").
- **Research**: `ResearchAgent.run` repeats the search once (`research_topics.json → final_retry_rounds`) before `no_relevant_results`, so a flaky result page no longer becomes a refusal.
- **Live (`/ws`, 7 turns + 3-turn recheck)**: both Deloitte clarifications answered, complaint acknowledged with no write, "so tell me" no longer a verbatim repeat, vague company → "which company?", strawberries researched. Vault byte-identical during the run; the four junk bullets then removed via `VaultMemory.remove_fact` (note back to Rajani / jazz / Rishi; empty sidecar deleted).
- **Checks**: `pytest src/tests -q` → **530 passed**; `make lint` → ruff + mypy clean (155 files).

**DONE (uncommitted) — memory polish: forget/delete + vault-note reads (2026-12-01).**
- **Forget**: `VaultMemory.remove_fact` deletes the bullet, drops its sidecar record and re-indexes the note (unindexes it when empty). `memory_access` routes explicit forget cues (`memory.forget_starts`/`forget_verbs`+`forget_nouns`) through `_forget_target` — unique lexical match, else a numbered `FORGET: n` choice over stored facts — and answers `memory_forgotten` / `memory_forget_not_found` / `memory_forget_failed`. "Never mind, forget it", "delete that file" and "forget everything" never edit the vault (`memory_forget_all`).
- **Vault-note reads**: `is_vault_note_request` (read cue + existing vault title) routes "what's in my Family note?" to `memory_access` before the Apple Notes agent; "Apple Notes" explicitly or a title only Notes has still goes to Notes.
- **Live (`/ws`, 7 turns)**: Family note read → "My favorite country is Japan."; "Read note groceries" → notes agent, honest not-found; store/recall/forget locker code worked and the fact disappeared from the vault and the fact list; "Never mind, forget it" → chat. Vault restored to its 3 real facts.
- **Checks**: `pytest src/tests -q` → **525 passed**; `make lint` → ruff + mypy clean (155 files). Uncommitted, pending approval.

**DONE (committed `24b9b1c`) — memory write policy + full memory regression pass (2026-11-30).**
- **Store target**: `NOTE: NEW` honoured only with a user cue (`memory.new_note_cues`); `VaultMemory.resolve_note` maps "the Family note" to the existing `Family note.md`.
- **Corrections**: `memory.correction_markers` + grounded "… is X, not Y" rule → `_reconcile_fact`(numbered stored facts, `REPLACE: n`/`ADD`) → in-place line replacement; `memory_corrected` / `memory_already_stored` confirmations; chat persona cannot claim a save.
- **Routing**: recall/`recent_facts` wins over classification (a question can never be stored); classification call skipped on deterministic turns; memory routed before the DIRECT command matcher.
- **Fact index**: sidecar records `{note, fact}` (updating on correction), so "what did I ask you to remember?" lists only stored facts; recall prompt explains the note prefix.
- **Live run 3** (30 turns, `/ws`, `/tmp/live-memory3.jsonl`): store/recall, no stray dated note, named-note resolution, both correction phrasings, dedupe, accurate fact list, honest refusals, small-talk/non-correction guards, new-note-on-request — all pass. Vault restored to its 3 real facts; test dated note + sidecar removed.
- **Checks**: `pytest src/tests -q` → **513 passed**; ruff + mypy clean (155 files). (`make test` still aborts at exit after the suite: pre-existing macOS coverage teardown.)
- Committed as `24b9b1c`; optional leftovers are the Apple-Notes-vs-vault-note phrasing ("what's in my travel note") and delete/forget support.
**DONE (uncommitted) — named-note recent facts + DDGS upgrade (2026-11-30).**
- `VaultMemory.write_fact` records its target note in a sidecar `.obsidian_vault.fact-notes.json` next to the vault (never inside it, so Obsidian only sees the user's notes); `recent_facts()` reads the default note plus those notes in write order. Live: a fact stored in the Family note appears in "what did I ask you to remember?".
- `ddgs` 9.16.1 installed (approved); `requirements.txt` now `ddgs>=9.0`; the import falls back to `duckduckgo_search` only if `ddgs` is missing. `search()` asks the web first with the full natural query, retries once on an empty answer (`web_retry_attempts`/`web_retry_delay_s`), and keeps keyless sources as fallback.
- Live: "best time of year to visit Japan" now returns five travel sources and a grounded answer (was a refusal); green tea and the 10,000-steps question still resolve (web results / Pedometer alias).
- Cleanup: the test `Family.md` note, its Chroma doc and the sidecar entry were removed; the user's `Family note.md` is untouched and `Casper Memory.md` is back to its 3 facts.
- Checks: `pytest src/tests -q` → **496 passed**, exit 0; ruff + mypy clean (155 files). Note: `make test` (coverage) reports all tests passing but the process aborts at exit with `recursive_mutex lock failed`; the committed baseline in a temporary worktree does the same, so it is a pre-existing macOS teardown issue, not this change.

**DONE (uncommitted) — the four long-run limitations fixed (2026-11-30).**
1. **General memory questions** — `memory.recent_facts_markers` + `VaultMemory.recent_facts()` + `memory.recent_facts_prompt`: "what did I ask you to remember?" / "what do you know about me?" now answer from the last bullets of the default note. Live: named Rishi, passport (test), jazz.
2. **`I'm …` misroute** — `memory.small_talk_starts` keeps "I'm back from my walk." out of `memory_access` (now `chat`); explicit "remember …" still stores.
3. **Second-person facts** — extraction prompt asks for first person + `_first_person()` rewrites "Your …"/"The user's …"/"You are …". Live: vault gained `- My passport expires in June 2027.`
4. **10,000-steps research** — alias (`steps a day`, `10000 steps`, …) → `Pedometer`/`Walking`; curated aliases now suppress search-guessed titles; `search()` resolves the alias from the full request. Live: grounded answer + `Pedometer` citation.

Checks: **494 passed**; ruff + mypy clean (155 files). Test bullet removed from `Casper Memory.md` afterwards.

**DONE (uncommitted) — long manual conversations after the fixes, plan §9 long run 3 (2026-11-30).**
Two live runs over `/ws` (24 + 17 + 13 turns) exercised every change: recall phrasings, 429 retry/sanitising (real 429s occurred: log shows retries, then the sanitised line), research retry/refusal, green-tea research + refinement, notes redaction, city clock, store/recall. They exposed two defects, both fixed with tests:
1. A greeting right after a research answer re-ran that research (`good evening` missing from `ui.research_followup.greetings`).
2. Only chat turns were stored, so "what was the very first thing I asked?" skipped research/direct/memory turns — `OrchestratorProcessor._answer_and_store` now stores every route.

Live re-verified after both fixes: greeting → chat, "first thing I asked" → the actual research request, all recall phrasings correct, walking-10000-steps → broader-retry refusal with no citations, rate-limited turns → sanitised line only. `make test` → **488 passed**; `ruff` + `mypy` clean (155 files).
Known limitation (not fixed): "What did I ask you to remember?" routes to memory but the evidence gate finds nothing (query terms don't overlap the stored bullet) — needs a recent-facts fallback.

**DONE (uncommitted) — 429 handling + research retry, plan §10 items 4–5 (2026-11-30).**
- **429 / provider errors** — `chat.error_message` is a fixed line (the `{error}` placeholder is gone), so a failure never speaks the gateway URL, org id, TPM numbers or "Upgrade to Dev Tier"; detail stays in the log. `ProviderError` now carries `status_code` + `retryable` (429 only), and `OpenAICompatibleClient.complete()` / the new `_open_stream()` retry a 429 once after `llm.retry.backoff_s` (2 s) — other statuses fail immediately.
- **Research retry** — `_search_keyless` rejects material that only shares a word with the query (`research_topics.json → min_query_term_coverage`, 0.5), keeping it as a last resort; `summarize_prompt` answers `NO_RELEVANT_INFO` when the snippets do not address the task, and `run()` retries once with a broader query (`broad_query_max_terms`, 3), merges sources, then refuses with `agents.research.no_relevant_results` and no citations. `whether` added to the stopwords.
- Verified live (daemon restarted, `/ws`): "walking 10000 steps a day" retries with "walking 10000 steps" and refuses honestly with zero citations; "health benefits of green tea" still answers from the Green tea article. Sanitised message checked in-process against a real provider 404; 429 retry covered by unit tests (a live 429 cannot be forced without burning quota).
- Checks: `make test` → 486 passed, exit 0; `make lint` → ruff + mypy clean (155 files).

**DONE (uncommitted) — recall routing from the long run, plan §10 item 1 (2026-11-30).**
Plan: `docs/plans/06-conversation-audit-fixes.md` §10.
- `memory.recall_markers` extended (`what are/was/were my`, `when is/was/does my`, `when did i`, `where is/did i`, `how old am i`, `which note`, `which of my`) plus new `memory.recall_patterns` regexes for "which … my" / "which … did I".
- `fsm_nodes._is_recall_request` is shared by `is_memory_request` and `_is_store_request`, so a recall question is never classified as a store.
- Live (daemon restarted, `/ws`): "When is my sister's birthday?", "When does my passport expire?", "Which airline did I say I was flying?" → badge `memory_access` + honest "nothing stored"; store + same question → "Your sister's birthday is on 5 March"; "What's the weather like today?" → chat. Test fact removed from `Casper Memory.md`, index re-verified empty.
- Checks: `make test` → 475 passed (was 466, +9 routing cases); `make lint` → ruff + mypy clean (155 files).
- Still open from the long run (plan §10 items 2–3): `NOTE: NEW` honoured unasked, corrections claimed but not stored.

**DONE (uncommitted) — conversation audit fixes, top four issues (2026-11-29).** Plan: `docs/plans/06-conversation-audit-fixes.md` (linked from `00-roadmap.md` §6b). ADR-024.

Evidence: 23-turn live run (`/tmp/convo.jsonl`). All four fixed, tested and recorded:
1. **P0 store confirmation lies — FIXED.** `memory_access` writes the fact, then asks the persona model to confirm — the persona is told never to invent user facts, so it answers "I don't have that detail saved" (live turn 6). Fix: deterministic confirmation composed from `config/system_prompts.json` (`memory.store_confirmation`, `store_confirmation_links`); no LLM call.
2. **P0 research resolves the wrong article — FIXED.** `_wikipedia_extract` uses single query words as Wikipedia titles and the first non-empty source short-circuits the rest, so "health benefits of green tea" fetched the colour **Green** (turns 11/13/14). Fix: resolve titles through `list=search` first, fetch extracts for those titles, fall back to word titles only when search is empty.
3. **P0 rate limits produce silence — FIXED** (the thread-unsafe queue wakeup is fixed too). `LLMProcessor.stream._pump` swallows the exception, so a 429 yields an empty reply ×5 (turns 19–23). Fix: record the failure, yield `chat.stream_error_message` once when nothing was emitted; detail stays in the log.
4. **P1 follow-up not refined — FIXED.** `non_refinement_starts` rejects anything starting with "what", so "What about the downsides?" was answered from the previous clothing chat (turn 12). Fix: config `ui.research_followup.followup_starts` (`what about`, `how about`, …), honoured only when the previous turn was research.

Implementation notes: store confirmation is now deterministic (`system_messages.memory_stored`/`memory_stored_links`), Wikipedia titles come from `list=search` with word titles only as fallback, disambiguation is judged from the first 300 chars, `stream` yields `chat.stream_error_message` once on a failed pump (and uses `loop.call_soon_threadsafe`), and `ui.research_followup.followup_starts` refines the last research thread. **456 tests pass; ruff + mypy clean (155 files).**

**DONE (uncommitted) — audit phases 2–3 + live re-test defects (2026-11-29, plan `06-conversation-audit-fixes.md` §5–9, ADR-025).** All of the remaining audit findings were fixed, then the daemon was restarted and driven through two real `/ws` conversations:
- **Tokyo/timezone clock** — new `time_in_place` matcher (accepts "And what time is it in …"), `ui.timezone_cities` map + `ui.datetime_city_template`, resolved with `zoneinfo`; unknown city asks (`system_messages.unknown_timezone`). Live: Tokyo 11:54 PM, New York 9:54 AM.
- **Natural recall phrasing** — recall prompt moved to config `memory.recall_prompt`: one short spoken sentence, never quote the stored bullet, and facts are appended oldest-first so the newest conflicting fact wins.
- **Long-conversation context** — `ConversationMemory` reads `memory.conversation.max_turns` (24, was 8); `CURRENT SESSION` header now says the turns are verbatim and oldest-first. Live: "what was the first thing I said?" → "Good evening, Casper."
- **Notes read-back secrets** — `_redact_secrets` masks `gsk_…`, `sk-…`, `ghp_…`, `github_pat_…`, `xox…-`, `AKIA…`, `AIza…` in reads and search snippets. Live: the stored Groq key prints as `[redacted]`.
- **Defects the live re-test exposed** — `write_fact` now indexes the note synchronously (watcher debounce left a fresh fact unfindable); recall adds a lexical line lookup `VaultMemory.fact_lines` so "what tea do I like?" finds a literally stored fact the semantic gate scored as unrelated; store confirmation no longer lists the written note as its own connection; "last fact wins" wording in the recall prompt.

**Checks**: `make test` → **466 passed**, exit 0; `make lint` → ruff clean, mypy clean (155 files). Both live transcripts checked turn by turn; test facts (teal, darjeeling) removed from the vault afterwards. Stale pre-existing noise in `Casper Memory.md` (`favorite color is blue`, duplicate `My name is Rishi`/`Jazz.` lines) left untouched — needs the user's call.

**DONE (uncommitted) — trusted profile cleaned + Knowledge Map links restored (2026-11-29).**
- Name facts: `extract_name_fact` no longer reads an adjective as a name ("I am So glad" → `name is So`); only the cue is case-insensitive, "I am X" needs a clause end/connector, `_NOT_NAMES` blocks common words, and `store_user_fact` skips duplicates. `User Profile.md` cleaned to one line.
- Canvas: `VaultMemory.related_notes` uses the retrieval gate (was a dead 0.45 cut-off), anchors are queried by note content, `session_logger.related_note_max_distance` removed. Live Knowledge Map: 11 nodes / 16 edges.
- 451 tests pass; ruff + mypy clean (155 files). Not committed.

**Previously done (uncommitted) — memory retrieval gated so Obsidian memory is used only when relevant (2026-11-29).**

User asked for the Obsidian memory to stop surfacing random threads unless the context needs them or they point at one, to reduce hallucination. Approach: a relevance gate rather than more top-k (measured first — L2 distance alone cannot separate relevant from random).
- `src/l7_memory/retrieval.py` (new): `is_relevant` = strong distance (≤1.05) alone, or weaker distance (≤1.3) plus a shared content word; plus `excluded_note` / `trimmed` / `filtered` and config accessors. Config block `memory.retrieval`.
- `retrieve_chat` / `VaultMemory.search_text`: gate, dedupe, trim; skip structural notes (`Research Threads.md`, daily logs, `Memory - Week/Month`).
- Explicit pointer: `VaultMemory.named_notes` + `build_context(explicit_notes=…)` → `NOTES THE USER EXPLICITLY POINTED AT` section, wired through processor, `fsm_nodes._retrieve_context` and `memory_access` recall.
- Research threads: `match_threshold` 0.3 → **0.5**, new `ignored_tokens` (yeah/yes/sure/uh/just/…) so acknowledgements cannot match.
- Verified live on the real vault/chroma: unrelated questions get no memory; recall and named notes still work. 446 tests pass; ruff + mypy clean (155 files). Not committed.

**Previously done (uncommitted) — voice + date/time + research routing, live-verified 2026-11-29 (branch `feature/qwen3-tts`).**

0. **Latest report (5:14 PM session).** Two more live misses: "Nothing much for you tell me the date and time" reached the LLM (it answered that it could not see the time), and "I was just testing you But can you research for me?" went to the research agent intact and came back about the album "Just Testing".
   - Clock: `pattern_matcher` now also searches the whole transcript for unambiguous clock phrases (`_CLOCK_REQUEST`), not just the start; prefers/negatives unchanged ("time difference", "time of the meeting", complexity/timezone phrasings stay with the brain). `direct_execute` on the failing sentence → "It's Sunday, November 29, 2026, 5:24 PM."
   - Research: `OrchestratorProcessor._is_topicless_research_request` (clause split on punctuation + `but`, scaffold word set) now answers "Of course, sir. What would you like me to research?" (`agents.research.missing_topic`) instead of searching filler. Live `stream()` on the failing sentence returns that prompt and dispatches nothing; "can you research quantum computing for me" still dispatches to research.
   - Tests: +1 router test (4 preambles), 3 router negatives, +2 processor tests. Full suite **427 passed**; ruff + mypy clean (153 files).

1. **Date/time.** Two gaps fixed: (a) the greeting prefix now accepts `[,\s]+`, so "Hey, what's today's date and time?" matches; (b) `PatternMatcher.match` now strips leading filler/discarded clauses (`_strip_leading_noise`), because live transcripts arrive as "Okay, ignore that part. Uh... Can you tell me today's date and time?" and the patterns are `^`-anchored. `direct_execute` returns "It's Sunday, November 29, 2026, 4:30 PM." for the filler-prefixed phrasing and "uh, what's the date today"; negatives ("what time does the meeting start", "uh what's the weather like") still go to the brain. Two router regression tests cover both directions.
   **Stale-research hijack (looked like hallucination).** A bare "yeah sure" scored 0.5 token overlap against a noisy stored thread and re-ran an unrelated beetle query. Confirmations now continue research only when the previous turn was research; "look for other sources" still works from any turn. Guarded in `_research_followup`, `_research_refinement` (`_is_confirmation`) and `stream()`.
2. **Voice.** `audio.tts_voice` is now `bm_lewis` (Kokoro British male); provider stays `kokoro`, so no resource change. `bm_george` was tried first and the user rejected it by ear ("does not sound like Jarvis"). Daemon restarted and `/health` reports `tts_provider: kokoro`, `tts_model: mlx-community/Kokoro-82M-bf16`, `tts_voice: bm_lewis`; a fresh `POST /tts` sample was rendered to `/tmp/bm-lewis-check-out.wav`. Alternatives: `bm_george`, `bm_fable`, or Qwen3 with `audio.qwen3.instruct` + G5 approval.

Vault cleanup (2026-11-29): deleted the three garbled research threads from `Research Threads.md` (daemon stopped first so its in-memory store could not re-save them, then restarted, `/health` ok). Two noisy threads remain (`was_just_testing_but`, `not_really_uh_vitamin_deficiency`) — awaiting the user's call.

Open: commit approval (15 modified files incl. the Qwen3 batch, docs, memory; never stage `.env`/`data/`/model cache). The currently running daemon was started from an agent background shell, so it may stop with the session — `make stop && make run` in a terminal is the durable way.

**Feature 02 (Qwen3-TTS) context:**

Plan: `docs/plans/02-qwen3-tts.md`. Done without installs: Phases 1–3 — `_KokoroBackend` + `_Qwen3Backend` behind the `TTSEngine` facade, `audio.tts_provider` (still `kokoro`) / `tts_fallback_provider` / `audio.qwen3.*`, provider-aware `/voices` + `/health`; 82 targeted tests pass, ruff + mypy clean (153 files).

Phase 0 is DONE (G3+G4 approved and executed): `mlx-audio==0.6.8` installed in `.venv-tts` (`mlx` 0.32.5; Kokoro still works), 6-bit model downloaded, Qwen3 verified live — load 6.7 s, 9 speakers, RTF 0.76, streaming first audio 0.2 s (13 chunks), ~1.0 GB RSS. Fixed `/voices` lowercase-name mismatch (case-insensitive curation; lowercase config shortlist).

Next: user A/B listening (`/tmp/casper-tts-kokoro.wav` vs `/tmp/casper-tts-qwen3-ryan.wav`), then G5 approval to set `audio.tts_provider: qwen3`. Optional cleanup: ~2.4 GB of stale `.incomplete` HF blobs (cache is 3.6 GB) — needs approval to delete. Still uncommitted: the four Notes memory-sync edits.

## Previous step
**COMPLETE (committed `4ae7347`) — Apple Notes robustness fixes; tested, lint-clean, live-verified.**

User reported that Notes create/append/change "does not work very well". Reviewed the implementation, reproduced real failures, and fixed them:
- JXA title lookup is now case-insensitive with a unique-partial fallback (`read note groceries` finds `Groceries`); ambiguous matches still refused.
- Append-vs-create parsing fixed: `add milk to the shopping note` is an append, not a note titled "milk to the shopping"; `add to note X: text` works.
- Same-note appends: last successful write is remembered; pronouns ask for text; missing target asks which note.
- Broader create/read phrasings; trailing punctuation stripped from titles/queries.
- Read output strips the duplicated title line; search snippets no longer repeat the title.
- Summary prompt now substitutes `{text}` once and strips a leading `[emotion]` tag.
- `is_notes_request` delegates to the same parser, so chat like "I will note that down" is not routed to Notes.
- Config: `notes.search_snippets: true`; new `missing_text` / `missing_target` prompts.
- Tests: 49 notes tests; full suite **405 passed**; `ruff` + `mypy` clean (153 files). Live create/append/read/search/summary verified with temp notes and cleanup.
- Committed as `4ae7347` (`feat: apple notes integration and robust parsing`) — code, tests, config, docs, and memory; working tree clean.

Earlier planning/implementation state: five feature plans in `docs/plans/`; Notes implemented (read/search/create/append, delete refused) after G1/G2 approval. Other decisions: Qwen3-TTS 6-bit `Ryan`; SmartTurn threshold 0.5; terminal read-only v1, no TTY; wake word evaluation-first, ACAV100M, hot swap via config.

## Next step
1. Commit approval for the live-run-5 fix batch (code, config, 4 test files, docs, memory; never `.env`/`data/`). The earlier memory batch is committed as `6f9ca6a`.
2. Re-run a long `/ws` conversation on the new code when the provider quota allows it, to confirm the 429 path waits and answers (the unit tests simulate the hint).
3. Then the next roadmap item: Qwen3-TTS G5 listening approval (A/B the two WAVs, then flip `audio.tts_provider`), then "hey casper" wake word or SmartTurn endpointing.
4. Known limits left as-is: `ConversationMemory` keeps 24 verbatim turns, so a 26-turn-old opening greeting is out of scope for "the very first thing I said"; the pipeline and conversation memory are process-global, so a new `/ws` connection continues the previous conversation.

## Previous step (committed)
**COMMITTED — Jarvis-style address + randomized greetings (`864b31d` code, `3bca82f`/`dd23d85` memory).**
- `ui.address_style: "sir"`, `ui.greetings` pools, `GreetingSelector`, `/health` greeting, prompt injection, honorific guard.
- 354 Python tests, ruff + mypy clean (151 files).

## Done — major committed batches
- `5f95350` — configurable cloud brain (Groq) + voice UX fixes.
- `5569dce` — agent routing badge, date/time, code-block preservation, research grounding.
- `be10081` — research citations with source links + confidence.
- `d7f15de` / `2568b2a` — spoken coding summary + greeting/follow-up work.
- `ee460cd` / `815cb81` — research quality, config-driven templates, multi-entity search.
- `9c69b58` / `ae8fa08` — obsidian-backed research threads.
- `dde1876` / `f2da88c` — long-term rolling memory + retrieval.
- `c25f0e2` / `18f9ccc` — coding artifacts + reliable shutdown.

## Next roadmap after current task
Execution order (easiest → most complex, per `docs/plans/00-roadmap.md`):
1. **Apple Notes integration** — implemented + robustness pass done; committed `4ae7347`.
2. **Qwen3-TTS 0.6B upgrade** — approval needed for `mlx-audio` install + ~2 GB model; Kokoro fallback.
3. **SmartTurn endpointing** — ONNX model + turn-audio buffer; heuristic fallback retained.
4. **Custom “hey casper” wake word** — repair trainer config/piper + record clips; then train/evaluate.
5. **Restricted macOS terminal** — separate standard user + root-owned wrapper + Seatbelt profile; highest risk.

Deferred/parallel: stage latency instrumentation, browser/Mac-control hardening, VRM avatar (blocked on licensed `.vrm`), full manual pass in `docs/setup-rishi.md`.

## Blockers / notes
- No local LLM fallback and no cross-provider failover by design.
- `GROQ_API_KEY` lives in `.env`; never print it.
- Old local-model RAM constraint is obsolete for the supervisor/agents because Groq is default; still relevant if `provider: ollama` is selected.
- Known STT limitation: Moonshine can mishear “Casper” as “guys”; custom wake model is the proper fix.
- Wake-word training is blocked on user recordings in `data/wake_samples/` (currently empty), multi-GB training data, and a CPU training run.
- Notes "same note" memory is a module-level title (`_last_note_title`), set only after a successful create/append; it is process-local and resets on restart. Acceptable for single-user voice use.

## 2026-12-01 — downsides, 429 silence, audio audit (in progress)

- **Downsides answer**: refinement searches `<focus> <topic>` through the primary web search; `_focus_topic` drops claim words, keeps numbers; `min_source_confidence` 0.6 → 0.4 (web sources are 0.5, so refined/compared answers had zero citations). Live search check: downside articles + downside snippets reach the summariser. Model answer not re-verified (daily cap).
- **429 silence**: `audio.reply_filler` (4 s, once per turn, `speak` only) spoken from the same coroutine that streams the reply; `is_filler` frame flag; not stored, not counted in `first_audio_ms`.
- **Audio audit**: `1009 message too big` killed a run — `_send_audio` now chunks PCM at `audio.pcm_chunk_bytes` (1 s). Full run: 27/27 turns with audio, 3 fillers, longest 46.7 s, 7 honest quota failures.
- **Checks**: `pytest src/tests -q` 544 passed; `make lint` clean.

