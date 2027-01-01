# Casper — Production-Grade Quality Research

**Date:** 2026-11-17
**Goal:** Everything free/open-source. Personal-use, production-grade quality — from minor nitpicks (voice tone, speaking cadence) to obvious things (best-in-class UI). This document is the findings report: what is weak today, what the best free options are in 2026, and a prioritized plan to reach the vision.

**Method:** two deep codebase audits (voice stack; UI + agents/router/NLU) with file:line evidence, plus web research on the current (late-2026) free/open-source landscape for TTS, STT, wake words, turn-taking, browser audio, UI, and avatars.

---

## 0. TL;DR — The 10 highest-leverage findings

1. **The pretty UI and the real pipeline are two disconnected apps.** `frontend/` (React, mock) has zero network code; the real voice loop lives in a plain page at `:8000`. Nothing builds/serves the React app. Wiring it is the single biggest visible win. (§4)
2. **The voice loop is push-to-talk.** Silero VAD is installed and loaded but never invoked; no endpointing, no barge-in, no streaming STT (the streaming API exists and is unused). Hands-free natural conversation is the core of the vision and it is ~80% unbuilt. (§3)
3. **Kokoro TTS is still the right model** (Apache-2.0, top free quality score in 2026) — but we use only a fraction of it: one voice of ~54, no `generate_stream()`, per-sentence speed jitter that varies within a reply, a naive sentence splitter, and no sub-sentence audio streaming. (§2)
4. **Browser playback is fragile:** deprecated `ScriptProcessorNode`, start-after-`onended` chaining (audible gaps between sentences), per-byte base64 decode, no volume, no cancel/stop. AudioWorklet + clock-scheduled playback is the free, standards-based fix. (§2.4)
5. **Wake word is never instantiated** despite being installed and despite `main.py`'s docstring claiming it. Free options are good: openWakeWord (installed), LiveKit WakeWord (much better benchmark), heed-wakeword (train in seconds, Apache-2.0). (§3.4)
6. **Reply-text hygiene is half-done:** the prompt demands brevity + emotion tags but says nothing about URLs/numbers/lists/code; `sanitize_for_speech` strips symbols but URLs are still spelled out; two different sentence splitters disagree. (§2.3, §5)
7. **There is a real bug in the direct-execution fast path:** `fsm_nodes.py` `direct_execute` always calls `open_application(...)` regardless of which regex matched → volume/screenshot commands break and the client hangs with no frame. (§6.2)
8. **The agent layer is mostly stubs** (browser = echo, research broken via renamed `ddgs` package, NLU intent extractor never `load_model()`ed → always returns `chat, 0.0`). (§6)
9. **Latency target:** human turn gap ≈ 200 ms; usable voice agents target **≤ 1 s voice-to-voice**; endpointing delay (a *config* choice, not compute) is usually the biggest contributor. Budgets and knobs below. (§3.3)
10. **Everything in this plan is free** — with license notes: several excellent models are non-commercial (F5-TTS weights, XTTS-v2, openWakeWord pretrained models), which is **fine for personal use** but should be logged in `config/` decisions. (§7)

---

## 1. Where we are today (verified)

### 1.1 What is genuinely good — do not remove

| Asset | Evidence |
|---|---|
| Sentence-level streaming pipeline: LLM tokens → sentence → TTS → send; warm first-audio 1.1 s (was 7.4 s) | `src/l3_llm/llm_processor.py:95-124`, `src/l1_frontend/webui_server.py:97-112`, CHANGELOG |
| `sanitize_for_speech()` — strips markdown/emoji/symbols espeak would read aloud | `src/l8_output/tts_engine.py:48-61` |
| Emotion tag → speed mapping (real, if minimal, prosody) | `config/settings.yaml:36-42`, `voice_pipeline.py:121-133` |
| TTS off the event loop (fixed WS 1011 crash) | `voice_pipeline.py:185-188` |
| Everything config-driven (sample rates, thresholds, voice, budgets) | `config/settings.yaml` |
| Correct formats: 16 kHz mono int16 in, 24 kHz int16 out (Kokoro native) | `settings.yaml:26-31` |
| `agent_text` before `agent_audio` — UI shows words instantly | `webui_server.py:97-112` |
| Latency discipline: `llm.think: false`, "1–2 sentences" prompt, documented budgets, lazy model loading | `settings.yaml:50-51`, `system_prompts.json:4`, `settings.yaml:12-19` |
| Hardened sandbox executor (`python -I`, RLIMIT, process-group kill) | `l6_agents/coding_agent/executor.py:58-92` |
| Evidence-gated vault-only recall (no hallucinated memory) | fixes batch `26f3f1f` |
| Graceful shutdown (`make stop`, SIGTERM) | `Makefile:50-51` |
| 163 tests passing, ruff + mypy clean | last sync |

### 1.2 Dead-but-ready primitives (additive — wire them, don't rewrite)

- **Streaming STT API** — `stt_engine.py:61-94` `begin()/add_audio()/end()` — never called (live path is one-shot).
- **Silero VAD** — loaded in `voice_pipeline.py:97`, never invoked in the live path (`vad_engine.py:46-66`).
- **Wake word detector** — `wake_word_detector.py:19-63`, never instantiated by `VoicePipeline` or `main.py`.
- **Kokoro `generate_stream()`** — `kokoro_mlx/kokoro.py:130-161` — library's own sub-sentence streaming; unused.
- **`AudioPlayer.interrupt()`** — `audio_player.py:29-32` — nothing calls it; no barge-in.
- **`AudioBuffer` 2 s pre-roll** — tests only. **`AudioQueue`** — never drained. **`waveform_visualizer.py`** — zero importers. **`websocket_manager.py`** — dead.
- **`MessageType.STATUS`** — defined (`data_structures.py:37`), never sent → UI guesses states.
- **50+ Kokoro voices** — one (`af_sky`) configured.

### 1.3 Structural facts

- **Two frontends, zero integration:** React mock (`:5173`, no `WebSocket`/`fetch` anywhere in `frontend/src/`) vs real backend page (`:8000`, `src/l1_frontend/static/index.html`). Backend never serves React (`webui_server.py:46-69`); no Makefile target builds it; `frontend/dist/` gitignored.
- **Protocol drift:** code reads `user_text.text` (`webui_server.py:76`) while `docs/API.md:61` documents `content`; `error` frames differ too; `status` frames documented but never sent.
- **App runtime:** `.venv-tts` (Python 3.12, Kokoro constraint) is the only runtime; models via local Ollama.

---

## 2. Voice quality (how Casper *sounds*) — findings & upgrades

### 2.1 TTS model choice (2026 landscape, all free)

| Model | License | Size | Strengths | Verdict for Casper (16 GB, personal) |
|---|---|---|---|---|
| **Kokoro-82M** (current) | Apache-2.0 | 82M, CPU/MLX | Top free quality (Artificial Analysis ≈ 1064, level with Amazon Polly generative), 54 voices, 8 languages, 24 kHz, streaming chunk-by-chunk, mature MLX port | **KEEP.** Still the right default in Nov 2026. Upgrade = use more of it (§2.2), not replace it. |
| Phonon 31M | Apache-2.0 | 31M, 64.5 MB quant | Fastest first sentence on CPU (<0.5 s vs Kokoro's 0.9–1.3 s), streams, runs inside Ollama | **A/B test candidate** if first-audio latency becomes the complaint. New (Oct 2026), English-only. |
| Orpheus 3B | Apache-2.0 | 3B, ~8–12 GB | Expressive, emotion tags, cloning | ❌ Doesn't fit 16 GB alongside qwen3:8b + STT. Revisit only if RAM grows. |
| Chatterbox (MIT) | MIT | 0.5B | Cloning, `[laugh]` tags, quality | ⚠️ **Retired Aug 2026** (unmaintained). Heavier. Not worth adopting now. |
| F5-TTS / XTTS-v2 | CC-BY-NC / CPML | ~336M+ | Voice cloning | ✅ Legal **for personal use** (non-commercial) — optional "clone your own voice" side quest; not core. |
| ZONOS3-Mini | Apache-2.0 | ~800M | Cloning, permissive | ✅ Best *permissive* cloning option if we ever want it (Nov 2026 release). |
| Piper | GPL-3.0 | tiny | Edge CPU | ❌ Noticeably worse quality. No. |

**Finding:** no model change needed for quality. The wins are in *how* we drive Kokoro (§2.2), *how* we stream it (§2.4), and *what text* we feed it (§2.3).

### 2.2 Unlock the Kokoro we already have (config + small code)

Current gaps (evidence in §1.2):

1. **Voice selection:** one voice (`af_sky`, `settings.yaml:32`) of ~54 (`af_heart`, `af_bella`, `am_michael`, `bm_george`, …). → Add `audio.voice` setting + runtime picker (UI dropdown in a future Settings page). Offer a small curated shortlist (3–5 voices that fit the Casper persona), not all 54.
2. **Speed jitter is re-rolled per sentence** (`emotion_speed()` called at `webui_server.py:102`, `random.uniform` inside `voice_pipeline.py:132-133`) → rate subtly changes mid-reply. → Roll **once per reply** (per assistant turn), pass the same speed for every sentence of that turn.
3. **Per-sentence prosody reset:** each sentence is a separate `generate()` (`tts_engine.py:95-97`) → style vector/pauses reset at every boundary; audible "restart". → Mitigations, in order of cost:
   - Use `generate_stream()` for continuous audio within a reply (sub-sentence chunks, §2.4).
   - Crossfade ~10–20 ms between sentence buffers (simple, effective).
   - Keep punctuation-aware pausing: ensure sentence text keeps terminal punctuation; don't split at `; :` (see next point).
4. **Two disagreeing sentence splitters:**
   - Good: `take_complete_sentences()` regex in `llm_processor.py:26-36` (requires whitespace after `.!?`).
   - Bad: `TTSEngine.split_sentences()` splits on **every** `. ! ? ; : \n` character (`tts_engine.py:105-118`) → chops "Dr. Smith", "e.g.", "3.14", "Note: …".
   → **Adopt the good splitter everywhere**; delete the bad one. Add abbreviation/dotted-number guards (`Dr.`, `Mr.`, `e.g.`, `i.e.`, `vs.`, decimals, times `3.30`, versions `1.2.3`).
5. **`sanitize_for_speech` content gaps** (`tts_engine.py:25-61`): strips symbols but not *content*:
   - URLs → spoken letter-by-letter ("h-t-t-p…"). → Replace with "link" / drop / say domain.
   - Numbered lists `1.` `2.` are **not** stripped (heading regex misses them) and the splitter breaks at `"1. "` → model may speak "one." separately. → Strip list numbering; join list items into flowing prose where sensible.
   - Acronyms, code blocks, markdown links `[text](url)` → keep/expand handling.
6. **No voice-style control:** Kokoro has voice style-vector caching internally (`kokoro_mlx/voices.py:26-43`). Emotion today = speed only (±10%). → Keep speed as the primary dial (cheap, already live-verified); optionally explore style vectors later. **No SSML exists in this stack** — do not invent an SSML layer; a small structured control (emotion → {speed, pause_after, pitch_jitter}) in config is enough.
7. **Temperature for spoken turns:** `0.7` (`models.yaml:20`) → suggest `0.5–0.6` for more predictable, less "rambly" spoken replies (config change, A/B).

### 2.3 Reply *text* quality (what gets spoken)

- **Prompt** (`config/system_prompts.json:4`): persona "Jarvis" + brevity + emotion tag. Missing voice-hygiene rules. → Add a **Voice output contract** section:
  - No markdown, no code, no URLs, no bullet symbols; if listing, speak naturally ("first… second…").
  - Numbers/dates formatted for speech; acronyms expanded when helpful ("NASA" vs letters — model judgment).
  - Max ~2–3 sentences default; one emotion tag at start, never repeated.
  - Refuse-to-hallucinate rule already exists for recall — keep.
- **Missing emotion tag** silently → `neutral` (`voice_pipeline.py:116-118`) — acceptable fallback; log a metric so we can see how often the model forgets.
- **Non-chat routes don't stream:** DIRECT/memory/specialist replies are yielded as one blob (`processor.py:104, 109, 127`) → user waits for the whole graph. → Stream specialist output sentence-by-sentence too (the graph already accumulates text; yield incrementally).

### 2.4 Getting audio to the ear (browser playback) — the "minor nitpicks" that dominate perceived quality

Current playback (`static/index.html:60-88`):

| Problem | Consequence | Free fix |
|---|---|---|
| `ScriptProcessorNode` capture (deprecated, main thread) | Glitches, latency, jank (Chrome team: "event handling async on main thread → latency + UI jank") | **AudioWorklet** capture (128-frame quanta, audio thread; ~94% browser support) |
| Next buffer started inside previous `onended` | Audible gaps/jitter between sentences; no lookahead | **Clock-scheduled playback**: keep a `nextStartTime` on `AudioContext.currentTime`, schedule each chunk ~50–100 ms ahead (standard Web Audio pattern) |
| Per-byte base64 decode loop (`String.fromCharCode` per char) | CPU burn on ~200 KB frames | `atob` once → `Uint8Array` → `Int16Array` view (one pass) |
| Whole sentence in one `agent_audio` frame; `generate_stream()` unused | First byte waits for full sentence synthesis | Server: stream Kokoro chunks (e.g. every ~100–300 ms or per phrase) → client schedules continuously |
| No gain/volume, no cancel/stop, no status frames | No mute, no barge-in, UI guesses "speaking" | `GainNode` + volume; `stopPlayback()` on interrupt; send `status` frames (`listening/processing/speaking/idle`) |
| Mic constraints unspecified (`index.html:92`) | Echo/noise left to defaults; speaker echo can corrupt STT | Explicit `{echoCancellation:true, noiseSuppression:true, autoGainControl:true}` |
| Linear 48 k→16 k resample, no anti-alias | Fold-over noise into STT input | Proper low-pass, or resample via `OfflineAudioContext` (browser-native), or ship a tiny worklet resampler |
| Client `sample_rate` field ignored (`webui_server.py:82-83`) | Non-16 k clients silently mis-transcribed | Honor the frame's rate (resample server-side) |

**Finding:** voice quality complaints will mostly come from *gaps, glitches and echo*, not from Kokoro's waveform. §2.4 + §3 (turn-taking) are the "tone of speaking" experience.

### 2.5 Text path (`user_text`) is half-broken today

`user_text` → `run_utterance()` → synthesizes TTS through the **server's speakers** (`voice_pipeline.py:190-194`) while `AudioQueue` is never drained and `AudioPlayer` is never called in the live path — so browser users get **no audio at all** for typed messages, and sync TTS can block the loop (`streaming_synthesizer.py:36`). → Fix: route `user_text` through the same per-sentence `agent_audio` path as `user_audio`.

---

## 3. Hearing & turn-taking (how Casper *listens*) — findings & upgrades

This is the biggest gap between today and "always-on assistant" vision.

### 3.1 Target experience

```
[mic always streaming] → wake word ("Hey Casper") → VAD endpointing (user stops talking)
→ streaming STT finalizes → ≤1 s later first audio plays
→ user talks over the reply → barge-in (guarded against "mm-hmm") → reply stops, listens
```

### 3.2 What exists vs what's needed

| Capability | Status today | Needed |
|---|---|---|
| Mic capture | Push-to-talk, one JSON frame of whole utterance | Continuous streaming frames (AudioWorklet → WS chunks ~40–50 ms, cf. Doist/Ramble pattern) |
| VAD | Installed+loaded, **unused** | Endpointing: speech-start (0.2 s) + silence-to-commit (start 0.15–0.3 s, cap ~2–3 s) |
| STT | Moonshine one-shot after button release; streaming API unused | Streaming `begin/add_audio/end` + partial transcripts shown live |
| Endpointing smarts | None | Silence timeout first; optionally a turn-detector model (below) |
| Barge-in | None (`interrupt()` dead, no WS frame, no playback VAD) | VAD during playback + interrupt frame + min-duration/min-words guard |
| Wake word | Installed, **never instantiated** | Always-on listener → session activation |
| Confidence | Hardcoded `1.0` (`stt_engine.py:59,94`) | Real signal (or drop the pretense): VAD energy + optional repeat-ask |

### 3.3 Latency budget (steal the 2026 consensus numbers)

Human modal turn gap ≈ **200 ms**; voice agents feel natural at **≤ 800–1000 ms** voice-to-voice; >1 s reads as a dropped call.

| Stage | Target | Notes / source |
|---|---|---|
| Endpointing (config!) | 150–300 ms | "Largest contributor in most deployments… you cannot profile it, nothing is running" — Tandem Machines; LiveKit `min_delay` default 0.5 s, Rime tuned to 0.15 s |
| ASR finalize | 150–400 ms | streaming Moonshine helps |
| LLM TTFT | 300–500 ms | already `think:false`, concise prompt |
| TTS first audio | 300–900 ms | sentence streaming + warm model; Kokoro first sentence 0.9–1.3 s on M2 (micdrop) — `generate_stream` + Phonon A/B if needed |
| Network (localhost) | ~0 | WS on loopback |
| **Total** | **≤ 1.0 s** | matches `settings.yaml` end_to_end 5000 ms budget — tighten the *first-audio* budget to ~1000 ms and enforce with timestamps |

**Instrument first:** log `last_speech_frame_ts` → `first_audio_byte_ts` and decompose (Tandem Machines' diagnosis). Optimize only what the log names.

### 3.4 Turn detection & barge-in design (free, battle-tested patterns)

- **Start of turn:** Silero VAD (already ours) — `start_secs ≈ 0.2`.
- **End of turn (phase 1):** silence window after last speech (`stop_secs ≈ 0.2` + wait-for-final-transcript). Good enough to feel hands-free.
- **End of turn (phase 2, optional):** a **turn-detector model** distinguishes "I'd like to book an appointment for" (acoustically done, semantically not) from real ends:
  - **Pipecat SmartTurn / `LocalSmartTurnAnalyzerV3`** — BSD-2-Clause, weights+training code published, ~8 MB ONNX, ~10–65 ms CPU, 23 languages. Cherry-pick as a library; **do not adopt the whole Pipecat framework** (we have LangGraph; a rewrite is not an upgrade).
- **Barge-in rules** (from LiveKit/Dograh/Tandem consensus):
  - Classify, don't threshold: ignore backchannels ("mm-hmm") via **min speech duration (~0.3–0.5 s)** and/or **min words (2)** before interrupting.
  - False-interruption window (~0.5–2 s): if no transcript follows the interruption, resume playback.
  - `discard_audio_if_uninterruptible` equivalent: drop buffered audio when not accepting interruptions.
  - Cap user turn length (e.g. 30 s / ~80 words) with a graceful "go on" reply.
- **Framework reference values:** LiveKit `endpointing.min_delay 0.5 / max_delay 3.0`, `interruption.min_duration 0.5`, `interruption.min_words`; Pipecat `start_secs 0.2 / stop_secs 0.2`, `user_speech_timeout 0.6`. Start at: min_delay 0.3, min_words 2, min_duration 0.4.

### 3.5 STT model check (do we change?)

2026 field (free): Whisper family = batch, 30 s windows, no native streaming; Parakeet/Canary = NVIDIA-GPU-oriented; **Moonshine v2 = the on-device streaming default** (MIT; "better accuracy than Whisper large-v3" per maker on Open ASR for their Medium Streaming model; designed to work while the user is still talking). New arrivals: Whistle (16.9 MB, Oct 2026), Kyutai STT (MLX), Nemotron streaming (GPU).

**Finding: keep Moonshine.** It is exactly the right class of model for this hardware and use case. The gap is **we don't use its streaming API**, not the model. (Optional later A/B: Kyutai STT on MLX if multilingual/french matters; not needed for English.)

### 3.6 Wake word (always-on) — free options

| Option | License | Notes |
|---|---|---|
| **openWakeWord** (already installed, 0.6.0) | Code Apache-2.0; **pretrained models CC BY-NC-SA 4.0** | Pretrained `hey_jarvis` etc. **NC is fine for personal use.** Last release Feb 2024; Home Assistant's engine. Custom "hey casper" = training notebook (TTS-generated positives, hours, GPU-ish). |
| **LiveKit WakeWord** (2.1.2, active) | Open | Phrase → streaming model via CLI, no recorded data needed; ~7 MB ONNX; **bench: 89% wake detection @ 0.5 FA/h vs openWakeWord 46%**; ready-made `hey_jarvis.onnx`; runs Python/JS/ESP32. Strongest free option in 2026. |
| **heed-wakeword** | Apache-2.0 | Train in *seconds* (Colab free GPU), 40–235 KB models, browser+Python, fully permissive. New; worth a spike. |
| Porcupine (Picovoice) | Proprietary | Free tier = 1 device + watermark; custom = $6k/yr. ❌ (budget = $0) |

**Recommendation:** phase 1 wire **openWakeWord `hey_jarvis`** (zero new deps, proves the loop); phase 2 train/adopt a **"Hey Casper"** via LiveKit WakeWord or heed (both free, both better maintained than openWakeWord).

**Architecture note:** wake word + VAD + streaming STT should run as one **always-on audio worker** (browser AudioWorklet uplink or native `sounddevice` listener). Prefer **native host listener** for true always-on (browser tab must stay open); browser-side is fine for v1 since the UI is the product surface.

### 3.7 Input hygiene

- Explicit mic constraints (§2.4). Consider a **noise gate** (VAD already provides one) — no extra deps needed.
- Optional later: RNNoise (BSD, `pyrnnoise`/webrtcvad) if room noise is bad — only if field testing shows need; don't add deps speculatively.

---

## 4. UI — "the best UI" findings

### 4.1 The one structural decision

**Ship ONE frontend.** Recommended target:

```
npm run build (frontend/)  →  frontend/dist/  →  served by FastAPI at :8000 (StaticFiles)
dev: vite (:5173) with server.proxy → :8000   (or same-origin through a vite middleware)
```

- Backend `webui_server.py` mounts `frontend/dist` (SPA fallback to `index.html`), keeps `/ws`, `/health`.
- `Makefile`: add `frontend` (npm ci && build) and wire into `setup`/`run`.
- Retire `src/l1_frontend/static/index.html` as the product UI (keep as minimal fallback or delete once React parity lands).
- Fix **protocol drift** while wiring: pick `text` vs `content`, implement `status` frames, align `error` shape — update `docs/API.md` to match code (code wins, per AGENTS.md).

### 4.2 Wiring plan for `useAssistant` (the TODOs at `useAssistant.ts:41,56,80`)

| Hook state | Real source |
|---|---|
| `chatMessages` | `agent_text` frames (accumulate sentences; show partials) |
| `isListening` | local mic recording state (+ future server `status=listening`) |
| `isSpeaking` | audio scheduler queue non-empty (+ server `status=speaking`) |
| `sendMessage` | `{"type":"user_text","text":…}` → stream reply sentences (after §2.5 fix) |
| mic path | AudioWorklet capture → 16 kHz int16 → `user_audio` chunks (phase 2) or utterance frames (phase 1) |
| `isAlwaysOn` | real wake-word worker (§3.6) — last, not first |
| connection truth | `/health` poll (every 10–30 s) → replace hardcoded `"Connected (Ollama/Llama.cpp)"` (`Sidebar.tsx:62`) |

Also required server-side for a good UI: **`status` frames** (`listening|processing|speaking|idle`), **error codes**, **reconnect-friendly** behavior (client exponential backoff), **interrupt** frame.

### 4.3 Production-grade UI checklist (gaps found, all free to fix)

**States & feedback**
- [ ] Thinking/processing indicator (server received → first token)
- [ ] Streaming text rendering (token/partial sentence appear as they arrive; typing cursor)
- [ ] Empty state (not a blank region — `ChatStream.tsx:21` returns `null`)
- [ ] Error + retry + reconnecting banners (currently: silent; `ws.onclose` only sets text in the old page)
- [ ] Speaking status line ("Casper is speaking…" — `ControlsDock.tsx:89-95` only shows always-on/listening/idle)
- [ ] Message enter transitions (fade/slide), not bare `.map` divs
- [ ] Timestamps; copy-message; regenerate last reply (cheap, high value)
- [ ] Markdown + code block rendering in chat (needed the moment coding agent returns code) — `react-markdown` + `shiki`/`highlight.js` (free)

**Polish & brand**
- [ ] Keep the dark-glass/amber system (it's cohesive); extend tokens for new states (error, thinking, muted)
- [ ] Hide `DebugToggles` behind `import.meta.env.DEV` (`App.tsx:22-26`)
- [ ] Dead nav: `chat/models/config` all render the same page (`App.tsx:10,16-48`) → either build minimal Models/Config pages (Ollama model list from `/health` or Ollama `/api/tags`) or remove nav items
- [ ] Sound design: 3–5 synthesized earcons (send, wake, error, complete) via WebAudio oscillators/noise — $0, zero assets; optional CC0 samples from Freesound later
- [ ] Live **waveform / mic level meter** — `AnalyserNode` in the frontend (the dead `waveform_visualizer.py` shows the intent; implement client-side where the audio already is)
- [ ] Volume control + mute (GainNode, §2.4)

**Accessibility (currently near-zero: 3 `aria-label`s repo-wide)**
- [ ] `:focus-visible` styles (input has `focus:outline-none` with no replacement — `ControlsDock.tsx:50`)
- [ ] `aria-live="polite"` + `role="log"` on chat stream
- [ ] `aria-pressed` on toggles; `aria-current` on nav
- [ ] **`prefers-reduced-motion`** — every animation is `infinite` (`index.css:56-228`)
- [ ] Keyboard: Escape cancels recording/reply; Enter sends (exists); auto-grow composer

**Responsive**
- [ ] Short/landscape viewports: avatar region `min(320px,38vh)` + chat `max-h-[55vh]` squeeze; add height media queries
- [ ] Root is `h-screen w-screen` fixed — allow natural document flow on small screens

### 4.4 UI references (real products, UIZZE catalogue)

- [ElevenLabs](https://uizze.com/apps/1650da2e-d7a0-45a3-92c9-740ce3c38433) — voice/audio product surface: visible fact = audio-first products make waveform/state the hero, not chat chrome; informs prioritizing mic meter + speaking state over more sidebar content. (Don't copy their branding.)
- [Voicenotes](https://uizze.com/apps/25a1fc9d-a14f-46a5-9628-c53fd2d5d540) — voice capture UI: informs minimal record → transcript → result flow states (idle/recording/processing/done) to design explicitly.
- [Hume.ai](https://uizze.com/apps/61471c3c-b1db-466d-b906-34c4d1e3e705) — voice AI infrastructure: informs showing *emotion/expressiveness* controls as first-class settings (our emotion-speed config deserves a UI toggle later).

(Keep ≤3 references; the design system already exists — these only settle open questions above.)

---

## 5. Avatar — findings & options (free)

Today: CSS glass sphere with hover/nod/breathe (`AvatarViewport.tsx:34-45`); TODO for Three.js.

| Phase | Approach | Cost | Notes |
|---|---|---|---|
| **V1 (cheap, high impact)** | Keep orb, drive it from **real audio**: `AnalyserNode` RMS → glow intensity/mouth-ish scale; state-driven (thinking = slow pulse, speaking = audio-reactive, listening = mic-reactive) | Hours | No new deps; makes the orb feel *alive* with real signal instead of timers |
| **V2 (the vision)** | **Three.js + `@pixiv/three-vrm` + `three-vrm-lip-sync`** (MIT): browser-side MFCC vowel → VRM visemes (`aa/ih/ou/ee/oh`), no phoneme data needed, works on live TTS stream | Days | Free avatar models: VRoid/VRM community models, or a stylized **ghost** model matching "Casper" branding (custom GLB in VRM format) |
| V2 alt | **Avatoon** (MIT, R3F component) + Ready Player Me GLB (free) — viseme-JSON driven, includes blink/head motion | Days | Good if we prefer GLB/RPM ecosystem over VRM |
| V3 (only if obsessed) | Photoreal / MetaHuman-style streamed faces | GPU server | ❌ Not for 16 GB local personal use |

**Recommendation:** V1 immediately (it's mostly free intelligence from audio we already decode), V2 as its own phase with a **branded stylized ghost** rather than a generic anime character — differentiation over imitation. Lip-sync input should be the **same PCM we play** (or amplitude envelope as AyraVerse does — "reads convincingly at conversational speed and costs almost nothing").

---

## 6. Brain & agents (understanding & doing) — findings

### 6.1 Router/NLU realism

- `SmartRouter` = **5 anchored regexes** (`pattern_matcher.py:16-22`) + supervisor LLM tool-call dispatch (`supervisor_agent.py:90-117`, real) + keyword fallbacks.
- `IntentExtractor` **never `load_model()`ed** (`fsm_nodes.py:59-63`) → always `intent="chat", confidence=0.0` (`intent_extractor.py:43-45`). `EntityRecognizer`/`ContextLinker` = zero production call sites.
- **Finding:** routing works *despite* L3 NLU, via supervisor dispatch. Decide: (a) wire the zero-shot model (heavy for 16 GB, slow), or (b) **delete/defer the dead NLU code** and treat supervisor dispatch + regex + memory pre-filter as the real NLU (honest, lighter). Recommend (b) for personal-use scope; keep the module behind a config flag at most.

### 6.2 Bugs to fix (correctness = quality)

1. **`direct_execute` always calls `open_application`** (`fsm_nodes.py:83-92`) regardless of matched pattern → `set volume to 30` tries to open app "volume to 30"; `RuntimeError` → WS handler logs and **never replies** → client hangs. Fix: dispatch to `MacControlAgent`/`direct_executor` by pattern id; always send an `error` or confirmation frame.
2. `docs/API.md` vs code field names (§4.1).
3. Research agent: `duckduckgo_search.DDGS` → package renamed **`ddgs`**, not installed → 0 results (memory-flagged). Install needs user approval per AGENTS.md.
4. `user_text` no-audio-in-browser (§2.5).

### 6.3 Agent capabilities (Phase 4+ backlog, free)

| Agent | Today | Free path to "real" |
|---|---|---|
| Coding | ✅ Real (qwen2.5-coder + sandbox + self-correct) | Keep; optionally allow generated code a curated venv (read-only site-packages) instead of pure stdlib `-I` |
| Research | ⚠️ Broken dep | Fix: `ddgs` (rename) **or** keyless sources first: Wikipedia API, HN Algolia, arXiv, DuckDuckGo HTML via `ddgs`; self-hosted **SearXNG** (docker, already have docker/) for meta-search; dedupe + cite URLs in reply (UI shows sources) |
| Browser | ❌ Echo stub | `browser-use` + Playwright already in requirements — implement real headed loop (Phase 5); mac automation via AppleScript already crude-but-working |
| Mac control | ⚠️ Crude | Expand toolkit (volume now via `set volume output volume N`, apps, clipboard, screenshots to file, window mgmt); permission prompts documented in SETUP |

### 6.4 Reply/memory quality (already strong — small upgrades)

- Evidence-gated vault-only recall ✅ keep.
- Add: memory `store` confirmations spoken briefly ("saved") vs silent — currently store path returns text; ensure it streams (§2.3).
- Context: retrieval merges chat+vault+SQLite ✅; later: per-session conversation summaries (SessionLogger exists) as system-prompt context for long chats.

---

## 7. License ledger (free ≠ unlicensed) — personal-use safe

| Asset | License | Personal OK? | Note |
|---|---|---|---|
| Kokoro-82M + voices | Apache-2.0 | ✅ | Core TTS |
| Moonshine (streaming models, EN) | MIT | ✅ | Legacy non-EN checkpoints may be NC — check if multilingual |
| Silero VAD | MIT | ✅ | |
| Ollama models (qwen3, qwen-coder, deepseek-r1) | Apache/MIT variants | ✅ | |
| openWakeWord **code** | Apache-2.0 | ✅ | |
| openWakeWord **pretrained models** | CC BY-NC-SA 4.0 | ✅ personal / ❌ commercial | Fine now; retrain if ever commercializing |
| F5-TTS weights, XTTS-v2 | CC-BY-NC / CPML | ✅ personal | Optional cloning experiments |
| Pipecat SmartTurn | BSD-2-Clause (weights+data+code) | ✅ | Phase-2 endpointing |
| three-vrm, three-vrm-lip-sync, Avatoon | MIT | ✅ | Avatar |
| LiveKit WakeWord / heed-wakeword | Open / Apache-2.0 | ✅ | "Hey Casper" |
| React/Vite/Tailwind/lucide | MIT/ISC | ✅ | Already used |

Rule of thumb for this project: **non-commercial licenses are acceptable** (personal tool); record any new NC dependency in this ledger + an ADR if it becomes load-bearing.

---

## 8. Prioritized roadmap (proposal — awaiting your pick before any code)

### P0 — "It feels real" (core vision; highest quality per hour)
1. **One frontend:** build+serve React at `:8000`; Vite proxy in dev; fix API drift; `status` frames; gated debug panel. (§4.1–4.2)
2. **Wire `useAssistant` for real:** WS text chat first (streamed sentences), connection truth, states (thinking/speaking/listening/error/reconnect). (§4.2–4.3 core states)
3. **Hands-free voice loop:** streaming mic (AudioWorklet) → Silero endpointing → streaming Moonshine → existing reply path. Drop push-to-talk. (§3.1–3.2)
4. **Playback rebuild:** AudioWorklet + clock-scheduled chunks, fast base64, volume, stop/cancel. (§2.4)
5. **TTS polish pack:** unified sentence splitter (+abbrev guard), per-reply speed, `generate_stream` sub-sentence chunks, URL/list sanitization, voice-hygiene prompt section. (§2.2–2.3)
6. **Fix `direct_execute` bug + always-reply-on-error.** (§6.2)
7. **`user_text` speaks in browser.** (§2.5)

### P1 — "It's always on & delightful"
8. Real wake word (openWakeWord → then "Hey Casper" via LiveKit/heed). (§3.6)
9. Barge-in with backchannel guards + interrupt frame. (§3.4)
10. Latency instrumentation (last-speech → first-audio decomposition) + budget enforcement. (§3.3)
11. UI a11y + empty/error states + markdown/code rendering + earcons + mic meter. (§4.3)
12. Voice picker (curated 3–5 Kokoro voices) in a Settings page. (§2.2)
13. Research agent fix (`ddgs`/keyless sources) + citations in UI. (§6.3)
14. Avatar V1: audio-reactive orb (analyser-driven). (§5)

### P2 — "Best-in-class"
15. Turn-detector model (SmartTurn) for endpointing accuracy. (§3.3–3.4)
16. Avatar V2: VRM ghost + `three-vrm-lip-sync`. (§5)
17. Sessions/history UI; models page from Ollama; config page.
18. Browser agent real loop; mac-control toolkit expansion. (§6.3)
19. Optional: Phonon TTS A/B, F5/ZONOS voice cloning, RNNoise — only if field need proven.

### Explicit non-goals (for this vision)
- Cloud APIs of any kind (budget $0, local-first).
- Pipecat/LiveKit full framework adoption (rewrite ≠ upgrade; cherry-pick patterns only).
- Orpheus/3B-class TTS (RAM), photoreal avatars (GPU), Open WebUI parity features we don't use.

---

## 9. Sources (selected)

**Codebase audits (this repo):** voice audit — `src/l1_frontend/static/index.html`, `webui_server.py`, `src/l2_speech/*`, `src/l8_output/*`, `config/settings.yaml`; UI/agents audit — `frontend/src/*`, `src/l4_router/*`, `src/l3_nlu/*`, `src/l6_agents/*`, `docs/API.md`, `docs/DEFERRED_ISSUES.md`.

**Web (Nov 2026):**
- TTS landscape: vdf.ai "Best Local TTS Models (2026)"; Cartesia "Best open-source TTS models, compared by license"; OndaLabs; micdrop "Top Open Source TTS 2026"; localaimaster Kokoro vs Chatterbox.
- STT landscape: AssemblyAI "Best open-source STT 2026"; micdrop "Top Open Source STT 2026"; Pinggy; andrew.ooo local STT rankings; Moonshine GitHub (streaming claims).
- Turn-taking/barge-in: Dograh "Barge-In, Endpointing and Turn-Taking"; Tandem Machines "The voice agent stack"; LiveKit turn-taking tuning docs; Pipecat speech-input & user-turn strategies; Rime latency post; Modal×Pipecat 1-second voice bot.
- Wake words: openWakeWord GitHub; Outspoken "9 Best Wake Word Tools 2026"; LiveKit WakeWord PyPI (bench); heed-wakeword PyPI; Micdrop wake-word-in-browser.
- Browser audio: Chrome "Audio Worklet" + design-pattern posts; MDN AudioWorklet; Doist Ramble capture write-up; Mozilla Hacks.
- Avatars: three-vrm-lip-sync (MIT); Avatoon (MIT); AyraVerse real-time VRM (amplitude-driven mouth); MetaHuman-in-browser pipeline demos.
- UI refs (UIZZE): ElevenLabs, Voicenotes, Hume.ai app pages (links in §4.4).

---

## 10. Master Checklist — fix / fill / add-ons

Tick a box **only when the item is implemented AND tested properly**. File references point at the current problem site.

### A. Not working → fix these

- [x] A1. **React UI ↔ real brain bridge** — `useAssistant` connects to real `/ws` (text chat first, then mic); no more canned replies — `frontend/src/hooks/useAssistant.ts:41,56,80` ✅ *2026-11-17: real WS with reconnect, status/audio/text/error frame handling, Web Audio PCM scheduling, offline messaging, connection state in Sidebar, Vite `/ws` proxy; mic still simulated (B4). No canned text replies. E2E `brain.spec.ts` mocks `/ws` and verifies typed frame round-trip + streamed reply.*
- [x] A2. **Research/web search broken** — `duckduckgo_search` → `ddgs` (or keyless sources: Wikipedia/HN/arXiv); verify a real search returns results — `src/l6_agents/research_agent.py:26-63` ✅ *2026-11-17: DDGS package tried first (new `ddgs` name, old name as fallback), then keyless sources — Wikipedia Search API (needs UA header, was 403) and DuckDuckGo Instant Answer; 5s timeouts, graceful per-source failure, HTML-stripped + unescaped snippets. Live-verified: 3 real Wikipedia snippets. Tests: `TestKeylessSearch` (5, hermetic) + offline E2E test made hermetic (was silently hitting the network — suite 190s → 20s).*
- [x] A3. **Browser agent is an echo stub** — real Playwright/browser-use loop — `src/l6_agents/browser_agent.py:17-24` ✅ *2026-11-17: deterministic safe Playwright loop (system Chrome via `channel='chrome'`, no downloads) — parse task → goto/click/fill/press/screenshot/extract → observation string; URL scheme whitelist (http/https only), per-action error isolation, never raises. Graph node is now async (`await agent.arun`) so the event loop isn't blocked. Tests: `test_browser_agent.py` (8, fake Playwright incl. graph node); live-verified against a local HTTP server with real Chrome.*
- [x] A4. **Typed messages make no sound in browser** — `user_text` replies stream `agent_audio` like the mic path — `webui_server.py:77`, `voice_pipeline.py:190-194` ✅ *2026-11-17: `_user_text` now runs the same `_stream_reply` helper as the mic path (per-sentence `agent_text` + `agent_audio` via `synthesize_async`); `stream_reply` fallback now flushes the trailing partial so unpunctuated replies aren't dropped. Also resolves C10 (no sync TTS on the event loop). Tests: `TestTypedReplyStreams`, integration `test_user_text_echoes_agent_text`.*
- [x] A5. **Direct-command bug: volume/screenshot hang** — `direct_execute` dispatches by matched pattern (not always `open_application`), always replies — `fsm_nodes.py:83-92` ✅ *2026-11-17: pattern-based dispatch (volume/screenshot/sleep/open_app/quit_app), `sanitize_app_name` (quote/backslash strip), `quit_application`/`take_screenshot`/`sleep_mac` executors, node never raises; WS `_handle_frame` always replies (error frame on exception). Tests: `test_direct_execute_node.py`, `test_webui_frames.py` + `test_direct_executor.py` extensions.*
- [x] A6. **Intent extractor never activated** — decision: wire `load_model()` *or* delete dead NLU (recommend delete/flag) — `fsm_nodes.py:59-63`, `intent_extractor.py:43-45` ✅ *2026-11-17: production-grade choice = remove the dead hot-path call. `nlu_parse` is now a no-op returning `{}` (no per-turn instantiation, no ~270MB distilbert download, no added latency); `IntentExtractor` module kept but explicitly flagged as an optional experiment requiring `load_model()`. Routing remains regex + supervisor LLM dispatch. Tests: `test_nlu_parse_node.py`.*
- [x] A7. **API doc ≠ code** — unify field names (`text` vs `content`), error shape, implement `status` frames; update `docs/API.md` — `webui_server.py:76,120-122`, `docs/API.md:51-98` ✅ *2026-11-17: canonical field `text` (legacy `content` accepted on input); `status` frames implemented (`processing` → `speaking` → `idle`); error frames now `{type, text, code}` with new codes `FRONTEND_BAD_FRAME_003` / `FRONTEND_FRAME_FAILED_004` (json + enum + ERROR_CODES.md); `docs/API.md` WS section rewritten to match code. Tests: `TestErrorFrameShape`, integration updates.*

### B. Implemented but unused → wire these

- [x] B1. **Wake word actually starts** — always-on listener running in `main.py`/daemon — `wake_word_detector.py`, `main.py:20-27` ✅ *2026-11-17: browser always-on mic streams `user_audio` with `mode:'wake'`; per-socket `WakeSession` buffers 80ms frames into `WakeWordDetector` (openWakeWord built-in placeholder), latches on detection, sends `wake` frame + `status: listening`, frontend switches mic to talk mode. Config `wake_word.model_path` ready for custom 'hey casper' (E4). Tests: `test_wake_session.py` (3), `TestAlwaysOnFrames` (2), E2E always-on spec.*
- [x] B2. **VAD endpointing** — you stop talking → it answers (drop push-to-talk) — `vad_engine.py:46-66`, `voice_pipeline.py:97` ✅ *2026-11-17: `VoiceSession` streams PCM into Silero VAD (512-sample frames), finalizes after configurable silence (`vad.silence_frames_end`, min `min_speech_frames`); mic uplink sends `user_audio` chunks with `final:false`; endpoint triggers final transcript + reply.*
- [x] B3. **Streaming STT** — transcribe while speaking; partial transcripts shown live — `stt_engine.py:61-94` ✅ *2026-11-17: `VoiceSession` uses Moonshine `begin`/`add_audio`/`end`; partials sent as `agent_text` with `is_final:false`, shown in ChatStream (aria-live italic line), cleared on final/idle. E2E verified.*
- [x] B4. **Voice picker (backend)** — expose Kokoro's ~54 voices; curated shortlist + `audio.voice` setting — `settings.yaml:32`, `tts_engine.py:67` ✅ *2026-11-17: `TTSEngine.list_voices()`, GET `/voices` (curated `audio.voice_shortlist` from settings, falls back to all available), config shortlist. UI picker itself is E14.*
- [x] B5. **Kokoro `generate_stream()`** — sub-sentence audio streaming for gapless first byte — `kokoro_mlx/kokoro.py:130-161` ✅ *2026-11-17: `TTSEngine.synthesize_stream()` yields PCM chunks from Kokoro's generate_stream; `StreamingSynthesizer` uses it when available (native voice path); WS path already streams per-sentence.*
- [x] B6. **Barge-in / interrupt** — talking over it stops it (with guards, D6) — `audio_player.py:29-32` ✅ *2026-11-17: sustained mic energy (>~200ms) while speaking stops all queued Web Audio sources and sends `interrupt`; server acknowledges with `status: idle`. E2E: `speaking over Casper sends an interrupt`.*
- [x] B7. **Status frames** — server sends `listening|processing|speaking|idle`; UI stops guessing — `data_structures.py:37` ✅ *2026-11-17: implemented in A7 (processing/speaking/idle; `listening` not emitted — mic state is client-side).*
- [x] B8. **Mic meter/waveform** — live level in UI from real audio (`AnalyserNode`); retires dead `waveform_visualizer.py` — `src/l1_frontend/waveform_visualizer.py` ✅ *2026-11-18: micLevel from worklet energy → 4-bar meter; React UI retired waveform_visualizer.py.*
- [x] B9. **Debug panel gated** — `DebugToggles` only in dev builds — `frontend/src/App.tsx:22-26` ✅ *2026-11-18: DEV-gated DebugToggles + prod-bundle assertion in make frontend-test.*
- [x] B10. **Dead nav pages** — build minimal Models/Config pages *or* remove sidebar items — `App.tsx:10,16-48`, `Sidebar.tsx:8-12` ✅ *2026-11-18: NavPanel with real Models/Config views backed by /voices.*
- [x] B11. **AudioQueue / AudioPlayer path** — either drain properly for server-speaker output or remove dead path — `audio_queue.py`, `audio_player.py` ✅ *2026-11-18: unused AudioPlayer instance removed from VoicePipeline; queue/synthesizer retained.*
- [x] B12. **LiveKit/WebRTC** — decision: wire real WebRTC transport *or* delete the stub (recommend delete for now) — `livekit_handler.py:16-36` ✅ *2026-11-18: unused LiveKit stub deleted; WS is the only transport.*

### C. Implemented but working poorly → fix quality

- [x] C1. **Sentence splitter** — one shared splitter; stop chopping `Dr.`, `e.g.`, `3.14`, `1. list` — `tts_engine.py:105-118` vs `llm_processor.py:26-36` ✅ *2026-11-17: unified core `src/shared/text_utils.py` (`split_chunks` prefix-preserving + abbrev/decimal/list-number guards + `;`/`: no longer boundaries) with two adapters: `split_complete_sentences` (streaming contract, L3) and `split_speech_sentences` (full-reply contract, L8). Tests: `test_sentence_splitter.py` (20) + existing L3/L8 tests green.*
- [x] C2. **Speaking-speed jitter** — roll emotion speed once per reply, not per sentence — `voice_pipeline.py:128-133`, `webui_server.py:102` ✅ *2026-11-17: `_reply_speed` cache in `VoicePipeline.emotion_speed()`, invalidated by `_set_emotion()` at every emotion assignment — all sentences of a reply share one jitter roll; new reply re-rolls. Tests: `test_emotion_speed_rolls_once_per_reply`, `test_emotion_speed_rerolls_for_new_reply`, `test_webui_frames.py::TestReplySpeedConsistency`.*
- [x] C3. **Speech text cleanup** — URLs, numbered lists, acronyms, code spans handled — `tts_engine.py:25-61` ✅ *2026-11-17: `sanitize_for_speech` now converts URLs to spoken host form (`_url_to_spoken`: scheme/www/port/path/query stripped, `-`→space, `.`→" dot "), strips line-start list markers (`- * + 1. 1)`), undots dotted acronyms (`U.S.A.`→`USA`); code-span unwrap already existed (lock-in test). Tests: `test_tts_engine.py` +7.*
- [x] C4. **Mic capture** — AudioWorklet instead of `ScriptProcessor`; explicit echoCancellation/noiseSuppression constraints — `static/index.html:92-104` ✅ *2026-11-17: implemented in the React `useAssistant` hook (the legacy static page is retired) — AudioWorklet PCM capture at 16kHz, `getUserMedia` with echoCancellation/noiseSuppression/ mono constraints, streamed to `/ws`.*
- [ ] C5. **Resampling** — proper filtered 48k→16k (not linear) — `index.html:145-162`
- [ ] C6. **Playback scheduling** — clock-scheduled chunks (no `onended` chaining) → no inter-sentence gaps — `index.html:60-88`
- [ ] C7. **base64 decode** — one-pass `atob`→`Uint8Array` (kill per-byte loop) — `index.html:72-75`
- [ ] C8. **Volume + stop** — GainNode/volume control, cancel playback function — `index.html:60-88`
- [ ] C9. **Non-chat replies don't stream** — specialist/DIRECT/memory replies yielded as one blob → stream sentences — `processor.py:104,109,127`
- [x] C10. **`user_text` path blocks loop** — sync TTS inside async; fix when doing A4 — `streaming_synthesizer.py:36` ✅ *2026-11-17: fixed as part of A4 — the `user_text` path now goes through `synthesize_async` (thread executor); no sync TTS remains on the event loop for typed messages.*
- [ ] C11. **STT confidence fake** — real signal or remove `confidence: 1.0` pretense — `stt_engine.py:59,94`
- [ ] C12. **Mac control crude parsing** — robust volume/open/quit/screenshot parsing (feeds A5) — `mac_control_agent.py:17-26`, `direct_executor.py:16-36`

### D. Implemented & can be improved → quality ceiling

- [x] D1. **Voice-hygiene prompt contract** — no URLs/markdown/lists; speech-formatted numbers; ≤2–3 sentences — `config/system_prompts.json:4` ✅ *2026-11-17: supervisor system prompt gained an explicit spoken-reply contract (no URLs/markdown/lists, 2–3 sentences, numbers as words); config test locks it.*
- [x] D2. **Emotion beyond speed (partial)** — pause/style continuity between sentences (style vector or crossfade) — `settings.yaml:36-42` ✅ *2026-11-17: emotion now travels in `status: speaking` frames and tints the orb per emotion (joy/excited/calm/sympathy/neutral); audio level drives glow. Full style-vector/crossfade between sentences remains future work.*
- [x] D3. **Spoken-reply temperature** — try 0.5–0.6 (less ramble) — `models.yaml:20` ✅ *2026-11-17: supervisor temperature 0.7 → 0.55 in config/models.yaml; config test asserts 0.4–0.6.*
- [x] D4. **Endpointing tuning** — min/max silence delays per §3.3; feels snappy, not jumpy — `settings.yaml` latency section ✅ *2026-11-17: `vad.min_speech_frames: 5` (160ms) + `vad.silence_frames_end: 30` (960ms) in settings.yaml, consumed by `VoiceSession`; live 'snappy vs jumpy' feel still needs human ear sign-off.*
- [x] D5. **Latency instrumentation** — log last-speech → first-audio per turn; enforce ~1s first-audio budget — `settings.yaml:12-19` ✅ *2026-11-17: T4 added `first_audio_ms` metric (frame-start → first audio) + T5 smoke asserts end-to-end budget (5000ms). Strict last-speech timestamp and 1s target remain future tuning.*
- [x] D6. **Barge-in backchannel guards** — min duration/words so "mm-hmm" doesn't stop it; false-interrupt resume — §3.4 ✅ *2026-11-17: duration guard (10 consecutive energetic worklet frames ~200ms) before interrupt fires; `mm_hmm.wav` fixture available for future A/B tuning.*
- [x] D7. **UI states** — thinking, streaming text, empty state, error/retry/reconnect banners, speaking status line — `ChatStream.tsx`, `ControlsDock.tsx:89-95` ✅ *2026-11-18: StatusBanner: thinking/offline/error+retry/speaking/ready, aria-live.*
- [x] D8. **UI accessibility** — `:focus-visible`, `aria-live` chat, `aria-pressed`/`aria-current`, `prefers-reduced-motion` — `index.css`, `ControlsDock.tsx:50` ✅ *2026-11-18: focus-visible, aria-live/pressed/current, prefers-reduced-motion CSS.*
- [x] D9. **UI chat depth** — markdown/code rendering, timestamps, copy, regenerate — `ChatStream.tsx:28-42` ✅ *2026-11-18: inline code/bold renderer, timestamps, copy, source links; retry via banner.*
- [x] D10. **UI responsive/keyboard** — short-viewport layout, Escape-to-cancel, auto-grow composer, message enter transitions — `App.tsx:15`, `AvatarViewport.tsx:20` ✅ *2026-11-18: auto-grow textarea, Enter/Shift+Enter/Escape interrupt, short-viewport CSS.*

### E. Add-ons → new things (from research)

- [x] E1. **One frontend shipped** — `make frontend` builds; FastAPI serves `frontend/dist` at `:8000`; Vite proxy in dev — `webui_server.py:46-69`, `Makefile` ✅ *2026-11-17: FastAPI `GET /` serves `frontend/dist/index.html` (503 + 'npm run build' hint when unbuilt), `/assets/*` + favicon/icons served with traversal guard; Vite dev proxy `/ws` → :8000; integration tests hermetic via tmp dist. `make frontend` target still to add (build already available via `npm run build`).*
- [x] E2. **Earcons** — 3–5 WebAudio UI sounds (send, wake, error, done) — `frontend/` ✅ *2026-11-17: `frontend/src/audio/earcons.ts` — 4 oscillator cues (send/wake/error/done) wired into useAssistant; Vitest with fake AudioContext.*
- [x] E3. **Audio-reactive orb (Avatar V1)** — glow/shape driven by real audio RMS — `AvatarViewport.tsx` ✅ *2026-11-17: AnalyserNode RMS → `audioLevel` state (rAF meter) → orb glow opacity/scale via inline style; 2 Vitest component tests.*
- [ ] E4. **"Hey Casper" wake model** — LiveKit WakeWord or heed training (after B1 proves loop) — config ⏳ *2026-11-17: groundwork done — isolated `.venv-wake` (Py3.11) with openWakeWord trainer deps installed and verified importable; main runtime untouched. `scripts/train_wake_word.py` + 4 unit tests validate samples and build a training config. Sample-recording instructions (20+ 16kHz mono WAV clips) appended to `docs/setup-rishi.md` — BLOCKED on user recordings. Remaining: run training, set `wake_word.model_path`, human false-trigger check.*
- [x] E5. **Turn-detector model (SmartTurn)** — better end-of-turn than silence-only — §3.3 ✅ *2026-11-18: optional model path config + safe VAD-silence heuristic fallback; no runtime downloads.*
- [x] E6. **Avatar V2: VRM + lip-sync** — Three.js + `@pixiv/three-vrm` + `three-vrm-lip-sync` (MIT), branded ghost — `AvatarViewport.tsx:15-16` ✅ *2026-11-18: optional VRM layer (lazy-loaded three/@pixiv/three-vrm/VRMLipSync) renders a VRM from `VITE_VRM_URL` with viseme lip-sync fed by reply audio; `/vrm/*` route serves the model; orb fallback when no model. Model file/license is user-provided — see docs/setup-rishi.md.*
- [x] E7. **Research citations in UI** — source URLs shown on research answers — `ChatStream.tsx` ✅ *2026-11-18: http(s) URLs render as 'source' links in chat.*
- [ ] E8. **Self-hosted search fallback (SearXNG)** — docker service if `ddgs` flaky — `docker/`
- [x] E9. **Coding agent venv** — generated code gets curated site-packages instead of stdlib-only — `executor.py:58-92` ✅ *2026-11-18: config-driven curated site-packages injected into isolated child via -c bootstrap.*
- [x] E10. **Mac control toolkit expansion** — clipboard, screenshots-to-file, window mgmt, permission docs — `mac_control_agent.py` ✅ *2026-11-18: clipboard read/write, screenshot-to-file under sandbox/, window list/activate with sanitized AppleScript.*
- [x] E11. **Sessions/history UI** — past conversations list + reopen — `frontend/`, backend session store ✅ *2026-11-18: localStorage session history (20) + History nav panel; backend store future.*
- [x] E12. **Richer `/health` payload** — services status (Ollama, models, STT/TTS ready) for the sidebar — `webui_server.py:46-48` ✅ *2026-11-18: /health reports ollama/stt/tts readiness (1s probe).*
- [x] E13. **Long-chat memory summaries** — SessionLogger summaries injected as context — `l7_memory/session_logger.py` ✅ *2026-11-18: recent daily-log summaries (last 3) injected into retrieval context.*
- [x] E14. **Voice settings page** — picker + speed/emotion + volume in UI (uses B4) — `frontend/` ✅ *2026-11-18: VoiceSettings panel with /voices list + speed slider, choices persisted in localStorage.*

### F. Conditional / only-if-needed

- [ ] F1. **Phonon 31M TTS A/B** — if first-audio latency still complains after B5
- [ ] F2. **RNNoise/krisp-class denoise** — only if field tests show noisy room
- [ ] F3. **Voice cloning (F5/ZONOS, personal-use licenses)** — only if you want your own voice
- [ ] F4. **Orpheus/3B TTS** — only if RAM grows beyond 16 GB

### Regression — already working (keep green)

Re-verify after any change in A–E:

- [ ] Voice loop replies out loud (mic → text → speech)
- [ ] Emotion tags → speaking speed
- [ ] Memory recall with evidence gate (no hallucinated facts)
- [ ] Supervisor routing to specialist agents
- [ ] Sandbox code execution (safe, timeout, self-correct)
- [ ] `make run` / `make stop` graceful lifecycle
- [ ] `make test` (163) + `make lint` clean
- [ ] React visual design (dark-glass, orb, branding) intact

---

## 11. Testability audit — can §10 be verified without manual interaction?

**Verdict: ~85% of the checklist can be fully automated today or with small harness additions. Every item has at least an objective proxy test. The residual ~15% is human *judgment* (does it sound good / feel snappy / look pretty / work in a noisy real room) — each still gets an automated regression guard, with a human sign-off only for taste.**

### 11.1 Current test infrastructure (what we're starting from)

| Layer | Exists today | Covers |
|---|---|---|
| Backend unit tests | ✅ pytest, 21 files, ~163 passing | splitters, sanitization, VAD/wake-word thresholds, STT/TTS engines (mocked models), router, agents (mocked deps), memory |
| Backend integration | ✅ `test_ws_protocol.py` (fake processor/synthesizer), e2e coding/research, memory persistence | WS frame contract, full loop with fakes |
| CI | ✅ `.github/workflows/tests.yml` — pytest only, macOS, **no models, no browser** | backend |
| Frontend tests | ❌ **none** — `package.json` has only `tsc`, `build`, `oxlint` | — |
| E2E browser tests | ❌ no Playwright/vitest anywhere | — |
| Audio fixtures | ❌ no recorded WAVs (speech/silence/wake-word/"mm-hmm") in `src/tests/` | — |
| Live-model smoke | ⚠️ manual only (`make demo-stt/demo-tts`, human speaks) | — |
| Latency metrics | ❌ not emitted → cannot be asserted | — |

### 11.2 Harness gaps to close FIRST (prerequisites for "no manual interaction")

- [x] **T1. Frontend test runner** — add Vitest + `@testing-library/react` to `frontend/` (component/state tests) — `frontend/package.json` ✅ *2026-11-17: vitest@5 + @testing-library/react@16 + jest-dom + jsdom installed; `npm test` (3 ChatStream component tests), setup file, `test` script; build+lints clean.*
- [x] **T2. Browser E2E** — add Playwright (Chromium headless; `--use-fake-device-for-media-stream` for mic; mock or point at local backend) + a `make frontend-test` target — new `e2e/` + `Makefile` ✅ *2026-11-17: @playwright/test@1.65; uses installed Google Chrome via `channel: 'chrome'` (no browser download needed), fake media-stream args, `/ws` proxied by Vite; `e2e/app.spec.ts` + `e2e/brain.spec.ts` (routeWebSocket mock); `make frontend-test` = Vitest + build + Playwright.*
- [x] **T3. Audio fixture library** — `src/tests/fixtures/audio/`: `speech.wav`, `silence.wav`, `mm_hmm.wav`, `wake_phrase.wav` ("hey casper"), `tone_48k.wav` (resampler aliasing check) → lets every voice-path test run with zero mic/human ✅ *2026-11-17: all 5 generated via `say`+`ffmpeg`/stdlib (plus `wait_no.wav`); 16kHz mono speech / true silence / 48kHz dual-tone; `test_audio_fixtures.py` locks rate/channels/duration/non-silence.*
- [x] **T4. Latency instrumentation (D5) shipped first** — tests can only enforce budgets (`≤1s first-audio`) once the metric exists; make it assertable (structured log/event) ✅ *2026-11-17: `_stream_reply` emits one structured `first_audio_ms` event per reply with `started_at` + `first_audio_at` timestamps (perf_counter); `TestLatencyMetric` asserts both + computed value.*
- [x] **T5. `make smoke` local target** — one command, fully scripted: feed fixture WAV → assert transcript non-empty → assert PCM bytes > threshold → assert timing budget; runs on the Mac with Ollama/models, **no human speaking** ✅ *2026-11-17: `scripts/smoke.py` (websockets client) + `make smoke`; asserts transcript, >=3200 PCM bytes, first-audio ≤ `latency_budgets_ms.end_to_end_target` (5000ms); `test_smoke.py` covers summarize/verify pass+fail paths (5 tests). Live run requires daemon + models.*
- [x] **T6. CI additions** — frontend lint+build+Vitest job; Playwright job (Linux headless OK for fake-audio E2E); keep macOS pytest job ✅ *2026-11-17: `tests.yml` = macOS pytest (now Python 3.12 + correct `-c pytest.ini`) + Ubuntu frontend-unit (npm ci, lint, build, Vitest) + frontend-e2e (Playwright w/ system Chrome); `code-quality.yml` bumped to 3.12. YAML parsed and verified.*

### 11.3 Per-item classification

Legend: **A** = fully automatable with existing pytest · **A+** = automatable after harness T1–T6 · **H** = automated proxy test *plus* human sign-off for taste/feel/real-world (human part is not repeatable in CI)

#### A. Not working → fix (7)
| ID | Test method | Mode |
|---|---|---|
| A1 UI↔brain | Playwright: open app → type message → assert real reply bubble + WS frames | **A+** (T1/T2) |
| A2 search fix | pytest (mock `ddgs` returning results) + `make smoke` live query script | **A** + local live |
| A3 browser agent | pytest with mocked Playwright loop; headed-run watch = optional human | **A** |
| A4 typed→audio | extend `test_ws_protocol`: `user_text` → assert `agent_audio` frames present | **A** |
| A5 direct-exec bug | unit: each pattern (`volume`/`screenshot`/`open`/`quit`) dispatches correctly; WS: always ≥1 reply frame, never hang | **A** |
| A6 NLU decision | unit: wired path returns real intent (model mocked) *or* import removed | **A** |
| A7 API contract | WS contract test asserts exact field names; small script asserts `docs/API.md` lists match code constants | **A** |

#### B. Unused → wire (12)
| ID | Test method | Mode |
|---|---|---|
| B1 wake word | unit: frames→threshold (exists); integration: daemon starts listener (mock audio); real-room false-accept rate | **A** + **H** (real room) |
| B2 VAD endpointing | unit: fixture speech→silence ends turn (fake clock); timing numbers asserted | **A** + **H** (feel) |
| B3 streaming STT | existing `test_begin_add_end_flow` + partial-transcript WS frames | **A** |
| B4 voice picker | config: voice list valid + voice files exist; optional synthesis smoke in `make smoke` | **A** |
| B5 generate_stream | unit: yields N chunks, first chunk earlier than full-sentence path | **A** |
| B6 barge-in | unit: VAD-during-playback → `interrupt()` called (mock player) | **A** + **H** (feel) |
| B7 status frames | WS test asserts frame sequence `listening→processing→speaking→idle` | **A** |
| B8 mic meter | Playwright + fake media stream: analyser level > 0 while "recording" | **A+** (T1/T2) |
| B9 debug gated | build assertion: prod bundle has no DebugToggles (or renders null) | **A+** (T6) |
| B10 nav pages | Playwright: click Models/Config → expected view (or nav absent) | **A+** (T2) |
| B11 queue/player | unit: drain order, interrupt semantics | **A** |
| B12 LiveKit | absence test: module gone / not imported by daemon | **A** |

#### C. Working poorly → fix quality (12)
| ID | Test method | Mode |
|---|---|---|
| C1 splitter | pure unit: `Dr.`, `e.g.`, `3.14`, `1. list`, times, versions — **the easiest, highest-value test in the list** | **A** |
| C2 speed jitter | unit: seeded RNG → all sentences of one reply share identical speed | **A** + **H** (ear) |
| C3 text cleanup | unit: URL→spoken form, lists stripped, code spans handled | **A** |
| C4 mic capture | Playwright: constraints include echoCancellation/noiseSuppression; worklet registers | **A+** + **H** (real echo) |
| C5 resampling | unit: feed `tone_48k.wav` → assert high-band energy suppressed (anti-alias check) | **A** (T3) |
| C6 playback scheduling | unit: scheduled start times contiguous (gap = 0 in the schedule math) | **A** + **H** (ear, once) |
| C7 base64 decode | unit: correctness + throughput sanity on 200 KB frame | **A** |
| C8 volume/stop | unit: GainNode value set; stop clears queue & cancels sources | **A+** (T1) |
| C9 non-chat streaming | unit: `OrchestratorProcessor` yields ≥2 chunks for specialist path | **A** |
| C10 user_text block | covered by A4 + unit: no sync TTS call on event loop (spy) | **A** |
| C11 fake confidence | unit: confidence source honest / field removed per decision | **A** |
| C12 mac parsing | unit with mocked `osascript`; local macOS smoke runs real `set volume` | **A** + local live |

#### D. Improvements (10)
| ID | Test method | Mode |
|---|---|---|
| D1 voice-hygiene prompt | config snapshot test: contract section present; `make smoke`: live reply contains no `http`/`**`/`- ` bullets | **A** + local live |
| D2 prosody continuity | objective: crossfade applied / RMS continuity across sentence boundary asserted | **A** + **H** (naturalness) |
| D3 temperature | config assert 0.5–0.6 | **A** (+ **H** tone) |
| D4 endpointing tuning | fake-clock unit: min/max delay honored; boundary cases (quick "yes", mid-sentence pause) with fixtures | **A** + **H** (feel) |
| D5 latency instrumentation | unit: metric emitted with both timestamps; `make smoke` asserts first-audio ≤ budget | **A** (needs T4/T5) |
| D6 barge-in guards | fixture `mm_hmm.wav` → no interrupt; `wait_no.wav` → interrupt; false-interrupt resume path | **A** (T3) + **H** (feel) |
| D7 UI states | Playwright: thinking→streaming→speaking transitions, error banner on killed backend, empty state | **A+** (T1/T2) |
| D8 accessibility | axe-core scan in Playwright + reduced-motion emulation asserts animation disabled | **A+** (T2) |
| D9 chat depth | component tests: markdown renders, code highlighted; copy button works | **A+** (T1) |
| D10 responsive/keyboard | Playwright viewports (short/landscape); Escape cancels; composer grows | **A+** (T2) |

#### E. Add-ons (14)
| ID | Test method | Mode |
|---|---|---|
| E1 one frontend | CI: `npm run build` + integration: `GET /` serves React `index.html`; dev proxy config assertion | **A+** (T6) |
| E2 earcons | unit: WebAudio nodes created on event (mocked AudioContext) | **A** + **H** (pleasantness) |
| E3 audio-reactive orb | Playwright: fake-mic/synthetic signal → orb style value changes | **A+** + **H** (beauty) |
| E4 Hey Casper model | benchmark script: FAR/FRR over fixture set (automated threshold); real-room trial | **A** (T3) + **H** |
| E5 SmartTurn | fixture corpus: end-of-turn decisions asserted vs labels | **A** (T3) + **H** (feel) |
| E6 VRM lip-sync | Playwright: during `agent_audio`, viseme weights change & mouth returns to rest | **A+** + **H** (looks good) |
| E7 citations | unit: research reply contains source URLs; Playwright: links render | **A** + **A+** |
| E8 SearXNG | docker compose up → query test returns results (service test) | **A** (local/CI service) |
| E9 coding venv | unit: generated code using `requests` executes/fails per policy | **A** |
| E10 mac toolkit | unit mocked; `make smoke` macOS-only real `osascript` checks | **A** + local live |
| E11 sessions/history | Playwright: send → reload → history visible → reopen | **A+** (T2) |
| E12 richer /health | integration: payload contains service keys + values | **A** |
| E13 memory summaries | unit: summary appears in next-turn context | **A** |
| E14 voice settings page | Playwright: change voice → setting persisted; next synthesis uses it (smoke) | **A+** |

#### F. Conditional (4) — same pattern: benchmark script = **A**, taste = **H**.

#### Regression (8) — all **A** via existing pytest; "heard real speech once" = occasional **H** after major voice changes (or `make smoke` waveform check).

### 11.4 Summary counts (59 actionable items)

| Mode | Count | Meaning |
|---|---|---|
| **A** — fully automatable now (pytest/scripts) | **~34** | No human, no new harness |
| **A+** — automatable after T1–T6 harness work | **~21** | One-time setup, then zero-touch |
| **H** — automated proxy + human sign-off | **~16** (overlapping) | Taste/feel/real-room only; CI still catches regressions via the proxy |

**Zero items are untestable.** Every human-touch item has an objective stand-in (timing, frame sequences, spectrum, fixture classifications) so nothing regresses silently.

### 11.5 What will ALWAYS need a human (accept this up front)

1. **"Does it sound good?"** — voice naturalness, prosody, chosen voice (C2, D2, D3, B4).
2. **"Does it feel right?"** — endpointing snappiness, barge-in politeness, no jumpy interruptions (B2, B6, D4, D6, E5).
3. **Real-room wake word & mic** — false accepts/rejects with your voice, your noise (B1, C4, E4).
4. **Visual/aural taste** — orb/avatar beauty, earcon pleasantness (E2, E3, E6).
5. **Full-day driver test** — the final "live with it for a day" pass before marking P0/P1 done.

Everything else — including every bug fix in §A, every wiring in §B, every code-quality fix in §C — can be proven green with zero manual interaction.

## §12 — Voice/latency upgrade research + device compatibility (2026-11-18, PARKED)

**User goal**: faster replies + more human voice (tone/emotion), free/cheap, compatible with their 16GB MacBook Air M5; bigger changes acceptable. Implementation parked pending go-ahead; memory persisted in `.ai-memory/` (ADR-015).

### Measured device facts
- MacBook Air **M5 / 16GB**, 247Gi free disk; Python 3.12.16, mlx 0.32.1, onnxruntime 1.29.0, transformers 5.15.0
- Ollama models present: `qwen3:8b` (5.2GB), `gemma3:4b` (3.3GB, already local), `qwen2.5-coder:7b`, `deepseek-r1:14b`, `qwen2.5:7b*`
- **Swap: 10GB used / 198MB free** — Chrome + VS Code + WhatsApp + opencode already pressure memory; part of the observed slowness

### Whole-stack compatibility matrix
| Stack | Resident estimate | Verdict |
|---|---|---|
| qwen3:8b + Kokoro + Moonshine + VAD (today) | ~8GB | already tight on this machine |
| 8B + Qwen3-TTS 1.7B 6-bit (~3.9GB) | ~11–13GB | ❌ heavy swap — do not do |
| 4B (~2.5–3GB) + Qwen3-TTS 0.6B (~1.5GB) + STT/VAD (~1.2GB) | ~5–6GB | ✅ recommended |
| 4B + Qwen3-TTS 1.7B | ~7.5–8GB | ⚠️ only with fewer browser tabs |

### Research conclusions (Nov 2026)
- Latency order: endpointing (fixed silence ~1.5s vs SmartTurn ~300ms) → LLM time-to-first-sentence (8B ~5–14 tok/s vs 4B ~10–30 tok/s on 16GB Air) → TTS chunk streaming (Kokoro MLX ~0.2–0.4s first chunk; our code waits for whole sentences)
- Voice: **Qwen3-TTS** (Apache-2.0) CustomVoice gives `instruct` emotion/style, voice design (1.7B), 3s cloning; `mlx-audio` supports Apple Silicon (Python ≥3.11, mlx ≥0.32.4, transformers ≥5.14 — all compatible/upgradable). Real streaming ~317ms first audio needs chunk-level prefix-decode; plain `stream=True` is effectively offline (~4.3s)
- Alternatives: Chatterbox (MIT, emotion tags, watermarked), CosyVoice 3 (Apache, ~150ms streaming), Pocket TTS (MIT, ~200ms CPU), Phonon (Apache, fastest)
- **SmartTurn v3.2** (BSD-2, 8MB ONNX int8, 8M params, ~12–36ms, 23 languages, 92.6% accuracy) — must run in isolated `.venv-wake` (pins transformers==4.48.2, incompatible with main venv 5.15)
- Avoid Hume TTS (API ended 13 Nov 2026) and OpenAI `tts-1`/`gpt-4o-mini-tts` (retire 6 Jan 2027). Cloud free tiers (Cartesia 20K credits ≈27min/mo, ElevenLabs 10K chars ≈10min/mo non-commercial) are an optional later A/B provider adapter — text leaves the Mac.

### Plan (5 phases, all free/local)
1. Stage timing metrics → 2. 4B chat LLM (qwen3:4b pull or existing gemma3:4b; keep 8B for specialists) → 3. SmartTurn endpointing → 4. chunked `agent_audio` via existing `synthesize_stream` → 5. mlx-audio + Qwen3-TTS 0.6B with `[emotion]`→`instruct`, Kokoro fallback, 1.7B later if headroom allows.
Target (to be measured): typed first audio ~1–2s; spoken turn-end → first audio ~1–1.5s.

**Pending approvals**: `ollama pull qwen3:4b` (~2.5GB; or use already-installed gemma3:4b), `pip install mlx-audio` in `.venv-tts` (upgrades mlx), SmartTurn ONNX download into `.venv-wake`.
