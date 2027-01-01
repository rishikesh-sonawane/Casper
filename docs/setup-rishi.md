# Casper — manual test guide (Rishi)

Living document: append a section here whenever a change needs a human ear/eye check.
Automated checks (`make test`, `make lint`, `make frontend-test`) are prerequisites, not a substitute for these.

## 0. One-time setup (if not already done)

```bash
brew install python@3.12 portaudio ffmpeg ollama
make setup                       # creates .venv-tts (Python 3.12) + all deps
cd frontend && npm ci && cd ..
# Groq is the default for the chat brain and both agents; Ollama is optional.
ollama serve                     # only for local mode
ollama pull qwen3:8b             # only if llm.provider: ollama
ollama pull qwen2.5-coder:7b     # only if coding agent provider: ollama
ollama pull deepseek-r1:14b      # only if research agent provider: ollama
```

First launch also downloads STT (Moonshine) / TTS (Kokoro) weights — warm up once before judging latency.

## 1. Start / stop

```bash
./scripts/searxng.sh start       # local search engine for research (Docker, :8081)
make frontend                    # build React app (FastAPI serves frontend/dist)
make run                         # daemon on http://localhost:8000
make stop                        # graceful shutdown (flushes session memory)
./scripts/searxng.sh stop        # stop search when you are done researching
```

- Research uses SearXNG first and falls back to keyless `ddgs` when the container is not
  running, so `start` is recommended but not required. `./scripts/searxng.sh status` reports it,
  `logs` follows the container.
- `make budget` counts `searxng` as a heavy process: stop it after research if you want the idle
  budget to read zero.

- Dev alternative: with `make run` up, `cd frontend && npm run dev` → http://localhost:5173 (Vite proxies `/ws` to :8000).
- Health check: `curl -s localhost:8000/health` → `{"status":"ok"}`.
- Open http://localhost:8000 in Chrome/Safari and **allow microphone access**.

## 2. Automated verification (run before manual checks)

```bash
make test            # 345 pytest + coverage report (htmlcov/index.html)
make lint            # ruff + mypy
make frontend-test   # 20 Vitest / 13 E2E + build + 8 Playwright E2E (uses system Chrome)
make smoke           # needs daemon + Ollama: feeds speech.wav through /ws
```

`make smoke` expected output:
```
PASS: transcript='...' audio=...B first_audio=...ms (budget 5000ms)
```

## 3. Manual checks by feature

### Typed chat + spoken replies (A1, A4, A7)
- [ ] On load, chat opens with a concise greeting picked from `ui.greetings` in `config/settings.yaml` (random, time-aware, never the same twice in a row; name comes from the vault profile, fallback is "there"). First click of Mic or Always-On makes Casper say that same line once (browser autoplay rules require a gesture). Chat and voice address you as **"sir"** (`ui.address_style`) without changing the stored name fact.
- [ ] Type "hello" → Enter. Sidebar shows **Connected**, reply appears in chunks, and you hear speech.
- [ ] Reload the page while the daemon is down: status shows **Offline** and typed messages say "Casper is offline — reply not sent." Restart daemon → reconnects automatically.

### Direct commands (A5) — no hangs
- [ ] Type "what is today's date?" → Casper replies with the local date/time (no cloud call).
- [ ] Ask by voice "can you tell me what is today's date and time?" → Casper answers from the clock (e.g. *"It's Sunday, November 29, 2026, 3:51 PM."*) and does **not** say it can't see the date. Polite phrasings, "date and time", "what day is it", "hey Casper, what time is it", and a clock question riding behind a preamble ("Nothing much for you tell me the date and time") all take the direct path; "what time does the meeting start" still goes to the brain.
- [ ] Type "set volume to 30" → Casper replies (Mac volume changes).
- [ ] Type "take a screenshot" → Casper replies and a screenshot is saved.
- [ ] Type "quit Safari" → Casper replies instead of trying to open Safari.

### Research / browser / speech cleanup (A2, A3, C1–C3)
- [ ] Ask "write a python script to explain palindrome" by voice → reply shows **Routed to Coding agent**, a fenced Python script with real line breaks, and its output; Casper says only "I wrote and ran a Python script for that…" instead of reading the code.
- [ ] Ask "research the benefits of clove" → reply shows **Routed to Research agent**, a short summary, a **Sources** row with a clickable Wikipedia link and confidence percentage, and one follow-up question about what to refine next.
- [ ] Ask "research the benefits of using essential oils" → grounded answer with Essential oil/Aromatherapy sources. Reply "yes look for other sources" → Casper reruns the same research with alternate sources and new links.
- [ ] Type "can you do some reseach on benefits of brushing twice a day" (typo included) → routes to Research agent with a grounded answer, not an empty reply.
- [ ] Type "benefits of AI code developement" (typo included) → grounded AI-assisted-development answer with relevant sources, not a broad "Ai" disambiguation snippet.
- [ ] Type "compare netflix and prime" → routes to Research agent, resolves `prime` as Amazon Prime Video (not Prime number), shows sources for **both** services, and the answer covers both.
- [ ] Type "compare kaju katli and rasmalai", then reply "regional variations" → Casper keeps the dessert context and researches regional variations for both sweets instead of switching topics.
- [ ] After a research turn, ask "can you share a beautiful thought" or "call me sir" → routes to Chat/Memory respectively, not Research; no stale Research badge.
- [ ] Start a research topic, switch to chat, then say "back to that comparison" → Casper resumes the earlier research thread from `Research Threads.md` in the vault. A passing mention of the topic must **not** resume it, and an unrelated question must not pull any thread text into the prompt (`memory.retrieval` / `memory.research_threads.match_threshold`).
- [ ] Ask something unrelated ("how do I install docker") → no vault notes or past turns are used. Then name a note ("what did I save in my Family note?") → that note is used even though it is not semantically close.
- [ ] After a session flush, check the vault for `Memory - Week …` and `Memory - Month …` notes with deduplicated bullets and `Sources:` lines. Ask about an old decision from a prior week → the answer can use the long-term summary context.
- [ ] Ask Casper to write a script → reply shows a **Saved script** download link; open the History panel to see the run with OK/FAIL status.
- [ ] Ask a factual question (e.g. "who painted The Starry Night?") → answer with live web info, not "No search results available".
- [ ] Say/type "open https://example.com and read the page" → response includes page title + visible text.
- [ ] Type text containing `Dr. Smith`, `3.14`, `https://example.com/docs`, `1. first item` → Casper speaks it naturally (no "dot" noise after Dr., no "h t t p").

### Voice turn-taking (B2, B3, B6, C4, D4, D6) — needs mic
- [ ] Click **Start listening**, say "what's the weather today?", then stop speaking. Within ~1s of silence: live italic partial transcript appears → final transcript → reply text + speech.
- [ ] While Casper is speaking, talk continuously for >~200ms → its audio stops, status returns to idle (barge-in).
- [ ] While Casper is speaking, say a short "mm-hmm" → it should **not** cut Casper off (backchannel guard).
- [ ] Click **Stop listening** → mic releases (browser mic indicator turns off).

### Advanced (remaining plan items — test when implemented)
- [ ] B1 wake word: "hey Casper" starts a turn without clicking (not yet implemented).
- [ ] E3 audio-reactive orb / E2 earcons (not yet implemented).
- [ ] D4 feel: with `turn_detector.provider: smart_turn` (default) tune `turn_detector.threshold` (0.7), `vad_stop_ms` (250ms) and `max_wait_ms` (3000ms); the silence heuristic (`vad.silence_frames_end` 30 ≈ 960ms, short-phrase guard 60 ≈ 1.92s) only applies with `provider: heuristic` or when the model is unavailable.

## 4. If something fails

1. Check the daemon terminal logs (look for `Frame handling failed`, `STT finalized`, `LLM reply`).
2. Re-run `make smoke` with the daemon up to isolate backend voice path from UI.
3. Re-run `make frontend-test` to isolate UI regressions.
4. `make stop` then `make run` for a clean session; report the exact phrase/step that failed.

<!-- Append new manual-test sections below, newest first or by feature, with a date. -->

## 2026-12-04 — E5: SmartTurn v3.2 learned endpointing (default)

End-of-turn is now scored by the Smart Turn v3.2 ONNX model instead of a fixed
silence window. The model file is **not** committed (`.gitignore` → `models/`):

```bash
.venv/bin/python scripts/fetch_smart_turn_model.py   # 8.7 MB, SHA-256 pinned
```

The script refuses to overwrite unless `--force`, and verifies
`sha256 = 2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f`.
No download ever happens at runtime; a missing file logs one warning and uses
the heuristic.

Config (`config/settings.yaml`):

```yaml
turn_detector:
  provider: "smart_turn"        # smart_turn | heuristic
  model_path: "models/smart_turn_v3.2_cpu.onnx"
  threshold: 0.7                 # calibrated 2026-12-11 (was 0.5)
  max_audio_s: 8
  vad_stop_ms: 250              # pause before the model is asked
  max_wait_ms: 3000             # finalize anyway if it keeps saying "incomplete"
  short_utterance_max_wait_ms: 4000
```

How a turn ends: 250 ms of VAD silence → the last 8 s of the turn (left-padded)
are scored → `score >= threshold` finalizes (`smart_turn_complete`), otherwise
Casper keeps listening and re-scores after the next speech + pause; if silence
passes `max_wait_ms` it finalizes anyway (`max_wait`). Above each check run:

```bash
curl -s http://127.0.0.1:8000/health | grep -o '"turn_detector":"[a-z_]*"'
# "turn_detector":"smart_turn"
```

Measured 2026-12-04 over `/ws` (same three clips, 100 ms client chunks,
wall-clock from the last speech chunk):

| clip | heuristic | smart_turn | finalize reason |
|---|---|---|---|
| "Can you tell me what the weather is going to be like tomorrow?" | 922 ms | **377 ms** | `smart_turn_complete` |
| "Hey Casper" | 1942 ms | **318 ms** | `smart_turn_complete` |
| "I was thinking about" (trailing off) | 929 ms (cut) | **3364 ms** | `max_wait` |

Inference is ~11–16 ms plus ~2–5 ms of features on CPU, off the event loop
(`add_pcm_async` → `asyncio.to_thread`), once per pause, with one shared ONNX
session per process.

Calibrated 2026-12-11 on the 41 real turns recorded under
`data/artifacts/audio_audit/` (24 kHz, resampled to 16 kHz) plus every
internal pause ≥250 ms in them (243 clips, each ending 250 ms into the pause,
the way the session scores it):

| threshold | turns finalized on the first pause | pause clips that would end the turn |
|---|---|---|
| 0.50 | 39/41 | 13/243 (5.3%) |
| 0.60 | 38/41 | 8/243 (3.3%) |
| 0.70 | 37/41 | 5/243 (2.1%) |
| 0.80 | 36/41 | 4/243 (1.6%) |
| 0.90 | 36/41 | 2/243 (0.8%) |

0.7 was chosen as the balance: 40% fewer mid-thought cut-offs than 0.5, at the
cost of two turns waiting out `max_wait_ms` (3 s) instead of answering on the
first pause. Real completion scores cluster at 0.93–0.99; the low-scoring
"complete" clips are mostly long monologues that were cut by `max_wait`
anyway. This is calibration on this Mac's recordings — recheck after a mic or
room change.

Manual checks:
- [ ] "Book a flight … um … tomorrow." → the mid-sentence pause does **not** end the turn.
- [ ] "What's the weather?" → reply starts as soon as the last word lands (~0.3 s).
- [ ] "Hey Casper" → a short command is still finalized promptly.
- [ ] Trailing off ("I was thinking about …") → finalizes after ~3 s of silence, not immediately.
- [ ] `grep 'STT finalized' logs` shows `smart_turn_complete` / `max_wait` / `heuristic`.

Calibration: if Casper cuts you off, raise `threshold` (0.6–0.7). If it waits
too long, lower `vad_stop_ms` (200) or `max_wait_ms`. Instant rollback:
`provider: heuristic` and restart — the heuristic numbers above are exactly
the old behaviour; deleting/renaming the model file does the same automatically.

## 2026-11-29 — Feature 02: Qwen3-TTS 0.6B (optional provider)

Already installed and live-verified in `.venv-tts` (single venv):

```bash
.venv-tts/bin/pip install mlx-audio==0.6.8   # bumps mlx 0.32.1 -> 0.32.5
# model (1.83 GB) is cached under ~/.cache/huggingface/hub
```

Switch providers in `config/settings.yaml` and restart:

```yaml
audio:
  tts_provider: qwen3          # or kokoro (default)
  tts_fallback_provider: kokoro
  qwen3:
    voice: Ryan                # aiden / vivian / serena / dylan / eric / ...
```

Measured 2026-11-29 (Apple Silicon, 16 GB), same ~10-word line:

| | Kokoro | Qwen3 6-bit Ryan |
|---|---|---|
| Load | 0.8 s | 6.7 s |
| Steady synthesis | 0.23 s (RTF 0.06) | 4.05 s (RTF 0.76) |
| First audio | 0.22 s (1 chunk) | 0.2 s (13 chunks, `stream=True`) |
| Peak RSS | ~1.0 GB | ~1.0 GB |

Checks:

- [ ] Set `audio.tts_provider: qwen3`, restart, and confirm `curl -s localhost:8000/health` shows `services.tts_provider: qwen3`, the 6-bit model, and `tts_voice: Ryan`.
- [ ] `curl -s localhost:8000/voices` lists lowercase Qwen3 names (`ryan`, `aiden`, `vivian`, `serena`, ...).
- [ ] Startup greeting, a typed reply, and a spoken turn all use Qwen3 without stalls.
- [ ] A/B by ear: `/tmp/casper-tts-kokoro.wav` vs `/tmp/casper-tts-qwen3-ryan.wav`.
- [ ] Voice direction: `audio.qwen3.instruct` (default empty) accepts a style instruction such as *"Speak in a calm, crisp, formal British accent, measured pace, slightly lower pitch"*; it is only sent when non-empty.
- [ ] Rollback: set `audio.tts_provider: kokoro` (no reinstall).

Notes: Qwen3 0.6B ignores emotion/speed (text-only emotion). If a Hugging Face
download restarts repeatedly, set `HF_HUB_DISABLE_XET=1` and rerun it.

## 2026-11-20 — Apple Notes (JXA bridge)

Casper can list accounts/folders, search notes by title (optional body), read a note, create a note, and append to a note. All access goes through a fixed JXA script; note data is passed as JSON argv, never as script source.

Config (`config/settings.yaml`):
```yaml
notes:
  enabled: true
  default_account: "iCloud"
  default_folder: "Notes"
  allow_write: true        # create/append
  allow_delete: false      # delete is not implemented in v1
  search_body: false
  search_snippets: true    # include a short body snippet in search results
  tts_read_mode: "summary"
  max_results: 10
  max_scan: 200
  max_body_chars: 4000
  title_max_chars: 200
  timeout_s: 10
```

Manual checks:
- [ ] First Notes command triggers the macOS **Automation** permission prompt; approve it for the terminal/app.
- [ ] “List my note folders” → real folders/counts.
- [ ] “Search notes for <known title>” → matching titles/snippets.
- [ ] “Read note titled <known title>” → readable plain text (spoken read-back is summarized by default).
- [ ] “Read note <lowercase title>” → still finds the note (title matching is case-insensitive; a unique partial title also works).
- [ ] “Note that I parked on level 3.” → creates a note in iCloud → Notes.
- [ ] “Append call the dentist to note <title>” → appends and preserves existing content.
- [ ] Create a note, then “append <text> to the same note” → appends to that note.
- [ ] “Delete note …” → refused (v1).
- [ ] A note containing quotes, newlines, `&`, `<`, `>` does not break the script; markup is escaped.
- [ ] With `notes.allow_write: false`, create/append return the read-only message.

Privacy: note bodies/titles are never logged at INFO; only op/result-count metadata is logged. `tts_read_mode: summary` sends the note text to the configured LLM provider to produce the spoken summary; set `tts_read_mode: full` to read the capped plain text instead (still no raw HTML).

## 2026-11-17 — B1: always-on wake word (placeholder phrase)

**Important:** built-in openWakeWord models ship with phrases like "alexa" / "hey_jarvis" — NOT "hey casper". A custom model is a later improvement (E4), set via `wake_word.model_path` in `config/settings.yaml`; no code change needed then.

Manual checks:
- [ ] With daemon up, click **Enable always-on** in the debug toggles. Browser mic indicator turns on; sidebar shows **listening** state.
- [ ] Say the placeholder wake phrase (e.g. "alexa" or "hey jarvis", depending on the loaded built-in model) → Casper switches to normal listening; then speak a request → normal partial transcript → reply + audio.
- [ ] Click **Disable always-on** → mic releases, status returns to idle.
- [ ] Wake detector runs locally in the daemon over ONNX; fetch the feature + fallback models once with `.venv-tts/bin/python scripts/fetch_wake_models.py` (no runtime download). If a model is missing or fails to load, the daemon logs a warning and the UI still works in push-to-talk mode.

## 2026-11-17 — E4: custom "hey casper" wake model (needs YOUR recordings)

The training dependency stack is installed in an **isolated** venv (`.venv-wake`, Python 3.11) so the main Kokoro runtime is untouched. Training itself needs real voice samples from you — please record them when convenient:

### What to record
- [ ] **20+ clips** of you saying "hey casper" (50–100 is better for reliability).
- [ ] Each clip **0.4–3 seconds**, **16 kHz mono, 16-bit WAV** (the validator checks this).
- [ ] Variety: different distances from the mic, quiet and normal volume, slightly different pacing. Include a few clips with background noise (TV/fan) — this improves robustness.
- [ ] Do **not** read them from a screen speaker; use your actual voice.

### How to record (macOS, free tools)
```bash
mkdir -p data/wake_samples
# Quickest: macOS Voice Memos or QuickTime → export, then convert each clip:
ffmpeg -i input.m4a -ar 16000 -ac 1 -c:a pcm_s16le data/wake_samples/hey_casper_01.wav
# Repeat for 20+ files (hey_casper_02.wav, ...).
# Or record directly with sox/ffmpeg if installed:
ffmpeg -f avfoundation -i ":0" -t 1 -ar 16000 -ac 1 data/wake_samples/hey_casper_01.wav
```
(Grant microphone permission to the terminal when prompted.)

### Wake-word Phase 0 setup (inference path, no training yet)
```bash
# Once per checkout: feature models + hey_jarvis ONNX fallback → models/openwakeword/
.venv-tts/bin/python scripts/fetch_wake_models.py
```
`config/settings.yaml` already points `wake_word.feature_models_dir` at `models/openwakeword` and `fallback_model_path` at `models/openwakeword/hey_jarvis_v0.1.onnx`; `model_path` stays empty until a custom model exists.

### Train + activate (I can run this once samples and training assets exist)
```bash
# Smoke run first (small CPU run), then the full run:
.venv-wake/bin/python scripts/train_wake_word.py --samples data/wake_samples --config config/wake_training.yaml --smoke
.venv-wake/bin/python scripts/train_wake_word.py --samples data/wake_samples --config config/wake_training.yaml
# After success, copy the printed path, then edit config/settings.yaml:
#   wake_word:
#     model_path: "models/hey_casper.onnx"
make test && make run
```
Manual check after activation: click **Enable always-on** → say **"hey casper"** → Casper switches to listening and responds. Say a similar phrase ("hey capture", "hey caster") 10× → should NOT trigger. Note false-trigger rate needs a real-room ear check; tune `wake_word.threshold` (default 0.5) upward if it fires too easily.

Until this is done, B1 uses openWakeWord's built-in placeholder phrases ("alexa"/"hey_jarvis").

## 2026-11-17 — Theme 2 sub-batch 1: voices, streaming audio, speech-style prompt

- [ ] Voice quality: `curl -s localhost:8000/voices` lists a curated shortlist (af_sky, af_heart, af_bella, am_michael, bf_emma, bm_lewis). Changing `audio.tts_voice` in `config/settings.yaml` and restarting changes the spoken voice.
- [ ] Spoken replies should now be shorter and cleaner (2–3 sentences, no URLs/markdown/lists read aloud, numbers spoken as words) — ask a factual question and listen.
- [ ] Native/CLI voice path (Kokoro `generate_stream`) starts audio sooner between sentence chunks — listen for fewer gaps in longer multi-sentence replies. The browser WS path already plays per-sentence chunks.

## 2026-11-18 — Theme 2: voices, emotion tint, earcons, reactive orb

- [ ] The orb's glow should brighten/scale with your voice while Casper speaks (audio-reactive), and its color should match the reply emotion (joy/calm/etc.).
- [ ] Four subtle WebAudio cues: on send (soft blip), wake phrase (higher chime), error (low tone), and done/idle. If browser audio is blocked, nothing else should break.
- [ ] `GET /voices` lists the curated voice shortlist; changing `audio.tts_voice` + restart changes the voice.
- [ ] Voice picker UI is a later item (E14) — no settings page yet.

## 2026-11-18 — Theme 3: UI states, a11y, keyboard, nav, history, cleanup

- [ ] Status line should show: Ready → thinking (processing) → speaking → ready; if the backend goes offline you see "Offline — reconnecting…".
- [ ] Error replies show a **Retry** button that re-sends the last typed message.
- [ ] Keyboard: Enter sends, Shift+Enter newline, Escape cancels the current reply (stops audio + sends interrupt). Composer grows as you type.
- [ ] The mic shows a 4-bar live level meter while listening; orb glow still reacts to speech.
- [ ] Sidebar **Local Models / System Config / History** now open real panels (voice list from `/voices`, privacy/audio summary, past sessions). History persists in this browser via localStorage — no backend yet.
- [ ] Debug toggles are visible in dev only; production build must not show them (CI/assertion checks this).
- [ ] Focus ring visible on keyboard navigation; reduced-motion setting disables animations; chat messages show timestamps + Copy; URLs render as "source" links.
- [ ] `curl -s localhost:8000/health` now includes `services.ollama`, `services.stt`, `services.tts`.
- [ ] LiveKit WebRTC stub removed — WebSocket is the only voice transport.

## 2026-11-18 — Theme 4 sub-batch A: turn detector, coding venv, mac toolkit, history context, voice settings

- [ ] System Config panel now has a voice picker (from `/voices`) and speed slider; choices persist in this browser. Voice change applies to the next reply that uses the runtime config; speed UI state is client-side for now.
- [ ] Mac control: ask Casper to "set clipboard to hello", "read clipboard", "list windows", "activate Finder window", "screenshot to file" — verify replies and that screenshots land in `sandbox/artifacts/`.
- [ ] Long-chat context: after a few conversations, ask a follow-up question referencing an earlier session — answer should use recent daily-log summaries.
- [ ] Turn detection uses a safe VAD-silence heuristic (800ms) by default; `turn_detector.model_path` in `config/settings.yaml` is ready for a learned model, no downloads at runtime.
- [ ] Generated code still runs isolated; `sandbox.extra_site_packages` can point to a curated directory (empty by default).
- [ ] E6 VRM avatar (Three.js lip-sync) NOT done — needs new npm packages; decide later.

## 2026-11-18 — E6: optional VRM avatar (model file needed for the full effect)

The Three.js + `three-vrm` + lip-sync layer is installed and wired, but **no VRM model is bundled** (models have their own licenses). Without one, the existing reactive glass orb is shown — nothing breaks.

To enable the VRM avatar later:
- [ ] Obtain a VRM model you are licensed to use (e.g. from VRoid Hub, check its license) and save it as `frontend/public/vrm/casper.vrm` (also copied into the built dist by `make frontend`).
- [ ] Create `frontend/.env.local` with `VITE_VRM_URL=/vrm/casper.vrm` and rebuild (`make frontend`); restart the daemon.
- [ ] Check: the 3D character replaces the orb, and its mouth moves in sync with spoken replies. If the model fails to load, the orb falls back automatically (browser log shows why).

## 2026-11-18 — Runtime fixes found during live testing

- Fixed `make test` coverage: `--cov=../../src` pointed outside the repo (cwd-relative) → now `--cov=src`; HTML report generates correctly (`htmlcov/index.html`).
- Fixed `make smoke` when run directly: the script now adds the repo root to `sys.path` (was `ModuleNotFoundError: No module named 'src'`).
- Smoke timeout/budget are configurable via env: `SMOKE_TIMEOUT_S` (default 60s) and `SMOKE_BUDGET_MS` (default from `config/settings.yaml` = 5000ms). On this Mac, warm first-audio measured ~10s (cold ~22s), so use:
  ```bash
  SMOKE_BUDGET_MS=30000 make smoke
  ```
  The 5s figure is an aspirational target; real CPU-side Ollama + Kokoro latency currently exceeds it. Treat repeated measurements as the regression baseline and tune later (D5).
- `stt`/`tts` showing `cold` in `/health` before first use is normal — they load on first turn.

- `make smoke` default budget is now `latency_budgets_ms.smoke_first_audio_budget` (15000ms, a measured baseline for this Mac); the aspirational `end_to_end_target` (5000ms) is unchanged. Override with `SMOKE_BUDGET_MS=... make smoke` for experiments.

## 2026-11-18 — Conversation reliability fix (Aarav incident, all 5 items)

Root cause: an earlier hallucinated answer ("Your name is Aarav") was stored in `chat_history` and later retrieved as prompt context without a trust label — the model treated its own past guess as fact. Fixed:

- [x] Retrieved chat turns are now explicitly **UNTRUSTED**; only user-stated facts in `User Profile.md` are authoritative.
- [x] Last 8 turns are carried verbatim per session for continuity (no reliance on similarity search alone).
- [x] Explicit name corrections ("my name is Rishi", "call me Rishi") are stored in `data/obsidian_vault/User Profile.md` and injected as trusted facts. Vague claims ("I am Rishi's friend") are ignored.
- [x] Poisoned chat-history entry deleted (`scripts/clean_chat_history.py --apply` verified 0 remaining).
- [x] Supervisor prompt tuned: warm 2–4 sentence replies with a follow-up question; never invent personal facts.

**IMPORTANT:** restart the daemon (`make stop && make run`) to load these fixes — the currently running process still has the old code. Live in-process verification after the fix: "My name is Rishi" → trusted fact stored; "What is my name?" → **"Your name is Rishi."** ✓

## 2026-11-18 — Mic slowness / stale audio + text latency fixes

- Mic uplink now buffers ~100ms (1600 samples) per WebSocket frame instead of posting every 128-sample render quantum (~375 frames/sec → ~10/sec). STT partial updates are throttled to ~5Hz (`audio.stt_partial_interval_s`, default 0.2).
- Mic teardown: every capture session's worklet/source/sink nodes and media tracks are disconnected on Stop; a generation counter discards late `getUserMedia` results. Stopping now finalizes the active streaming turn on the server (`final:true` with a live session), instead of running empty-audio STT and leaving the old stream open.
- Text latency: ordinary chat no longer makes an extra Ollama supervisor tool-call before replying (keyword-first routing; opt back in with `routing.llm_dispatch: true`). ChromaDB clients are reused across calls instead of reconnecting 2–4× per turn.
- [ ] Manual check: press mic, speak, stop, repeat 3× — each turn should transcribe ONLY the current utterance; stop releasing the mic indicator promptly.
- [ ] Manual check: typed replies should start noticeably sooner (warm baseline on this Mac: first audio ~8.3s, was 8.6–10.3s). Most remaining latency is qwen3:8b generation + Kokoro CPU synthesis.
- NOTE: daemon must be restarted after code changes (`make stop && make run`).
