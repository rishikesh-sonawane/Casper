# Phase 2 — The Voice Pipeline (STT + TTS)

> **Last updated**: 2026-08-19
>
> **Reading level**: plain English, written for a non-technical person.
> For each step you'll find: **What we're building · Why it matters · What I
> changed · How to see it working**.

---

## The big picture — what is Phase 2?

Casper is a voice assistant. Phase 2 builds the part that gives it **ears and
a mouth**:

- **Ears** = *Speech-to-Text (STT)*: it listens to your voice and turns the
  sound into written words.
- **Mouth** = *Text-to-Speech (TTS)*: it takes its written reply and turns it
  into natural-sounding human speech.

But your instruction adds one more requirement that shapes **everything** in
this phase:

> *"The voice must be the best — and smart enough to understand what task
> should be delegated to what agent."*

That means Phase 2 is not just "record → text → play back". It's building a
pipeline where every link is high quality, so the **right** words reach the
**right** agent at the **right** time. Garbage in → garbage out: if the voice
is misheard or the text is garbled, no agent can do its job. So the voice
pipeline is the quality gate for the entire system.

### The journey of your voice (one picture)

```
 YOU SPEAK
    │
    ▼
 (1) MICROPHONE + WAKE WORD   — hears "Hey Casper", starts listening
    │
    ▼
 (2) VOICE DETECTOR (VAD)    — detects when you start/stop talking
    │
    ▼
 (3) SPEECH-TO-TEXT (STT)    — sound ──► written words
    │
    ▼
 (4) UNDERSTAND (NLU)        — what do you mean? which agent?
    │                           (Phase 3 wiring, but designed now)
    ▼
 (5) AGENTS                  — coder / research / mac / browser
    │
    ▼
 (6) TEXT-TO-SPEECH (TTS)    — written reply ──► natural voice
    │
    ▼
 (7) SPEAKER + AUDIO QUEUE   — you hear Casper; you may interrupt (barge-in)
```

Phase 2 delivers steps **1, 2, 3, 6, 7** as working, tested code, plus the
data plumbing (config loading) so steps 4–5 can plug in cleanly later.

---

## The 6 steps and what each one does

### Step 1 — Wire up configuration loading (fixes deferred item **D1**)

**What**: Up until now, the speech modules had their settings *hardcoded* in
the code (sample rates, file paths, voice name, ports). But the real settings
already live in `config/settings.yaml` and the `.env` file — the "single
source of truth". D1 is the known debt that no code actually *reads* those
files. We fix that now.

**Why it matters**: If the settings are written in two places, they can drift
apart (e.g. TTS thinks the voice is `af_sky` but config says `am_michael`).
Reading from one source means every module is consistent and you only ever
change one file.

**What I'll change**: The five speech modules (`stt_engine`, `vad_engine`,
`wake_word_detector`, `tts_engine`, `audio_player`) will load their defaults
from `config/settings.yaml` + `.env` via the existing helpers in
`src/shared/utils.py` (small, minimal — no big framework).

**How to see it working**: run `make test`; new tests prove a module reads the
config value instead of a hardcoded one.

### Step 2 — Make Speech-to-Text (STT) solid

**What**: Complete `stt_engine.py` using the **Moonshine** model (fast, runs
on this Mac's M-series chip). The current stub is a rough first pass.

**Why it matters**: STT is the *ears*. If it mangles words, everything
downstream is wrong. "Email Rishi about the budget" must come out exactly that,
not "Mabel Risby about the bucket". Low latency matters too — you shouldn't
wait 3 seconds to see your words turn into text.

**What I'll change**: correct model loading, chunked/streaming transcription,
proper confidence reporting, graceful fallback when the model isn't installed.

**How to see it working**: unit tests with a fake audio stream + a manual test
that transcribes a real audio clip if the model is installed.

### Step 3 — Voice Activity Detection (VAD) + Wake word

**What**: Complete `vad_engine.py` (Silero VAD — tells the difference between
speech and silence/background noise) and `wake_word_detector.py`
(openWakeWord — hears "Hey Casper").

**Why it matters**: Without VAD, Casper transcribes silence and background
noise. Without a wake word, it can't know *when* to start listening. These
decide "now is a good moment to listen" and "the user has stopped talking".

**What I'll change**: threshold handling, sample-rate handling, and the
"talking started / talking ended" events that drive the pipeline.

### Step 4 — Text-to-Speech (TTS) that sounds human

**What**: Complete `tts_engine.py` using **Kokoro** (a high-quality small TTS)
running in its own Python 3.12 environment (`.venv-tts`) because Kokoro needs
Python <3.13.

**Why it matters**: TTS is the *mouth*. This is where "best voice" matters
most to your ear. Kokoro gives natural, expressive speech on-device — and a
small model keeps the 16GB RAM budget intact. The reply should start sounding
quickly (≤300ms) and flow naturally.

**What I'll change**: voice loading from config, streaming synthesis (speak
sentence by sentence as the reply is generated, not all at once), and clean
PCM output for the speaker.

**How to see it working**: unit tests + a manual "say this text" test.

### Step 5 — Audio buffer + player with barge-in

**What**: Complete `audio_buffer.py` (short memory of recent sound) and
`audio_player.py` (plays the reply through your speakers, and lets you
interrupt Casper mid-sentence — *barge-in*).

**Why it matters**: The buffer is what lets the wake word work even while
Casper "wasn't listening". Barge-in is what makes conversation feel real —
when you talk over Casper, it should shut up and listen.

### Step 6 — Integrate into the backend and test end-to-end

**What**: Hook the finished pipeline into the running backend (`/ws`), so a
voice message can flow in, get transcribed, and a spoken reply can flow out.
Run the full test suite.

**Why it matters**: This is the "it's actually alive" moment — the pieces
become a system.

---

## What I will NOT do in Phase 2 (on purpose)

- **The "smart delegation" itself** (step 4–5 above) is Phase 3 (LangGraph
  router + memory). But Phase 2 designs the pipeline so that wiring is clean
  and the STT output is clean enough for the router to trust. The
  `VoicePipeline.processor` hook is the exact place Phase 3 will plug the
  orchestrator into the voice loop.
- **Wake-word as a 24/7 background listener** is Phase 6 (always-on). Here we
  make the detector work when called.

---

## Progress log

| Step | Status | Notes |
|------|--------|-------|
| 1. Config loading (D1) | ✅ done | `settings()` + `get_setting()` added to `src/shared/utils.py`; STT/VAD/wake-word/TTS/player/queue now read `config/settings.yaml` (added `vad.threshold`, `wake_word.threshold`). 11 new tests → 38 passing |
| 2. STT (Moonshine) | ✅ done | Streaming mode added (`begin`/`add_audio`/`end`) + one-shot `transcribe`; language from `STT_LANGUAGE` env; robust no-model fallback. 5 tests |
| 3. VAD + wake word | ✅ done | VAD: frame-level `process_frame` (512-sample) + threshold gate; wake word: configurable model path for future custom "hey casper" model. 12 tests |
| 4. TTS (Kokoro) | ✅ done | Fixed real bug: stub imported `Kokoro`, API is `KokoroTTS.from_pretrained`; added `split_sentences` + per-sentence `synthesize_chunk`; streaming synthesizer now emits audio per sentence (lower TTS latency). 12 tests |
| 5. Audio buffer + player | ✅ done | Buffer rewritten vectorized (was a slow per-sample loop), correct wrap/evict; player now plays in 100ms chunks so barge-in stops within ~100ms (was whole-utterance). 9 tests |
| 6. Backend integration + E2E | ✅ done | New `VoicePipeline` coordinator (STT+TTS+VAD+queue+player, pluggable `processor` hook for Phase 3 orchestrator); `/ws` now speaks the JSON protocol (user_text→agent_text, user_audio→transcript, unknown→error). 11 integration/unit tests + live E2E verify on the wire |
| **Verify** | ✅ done | `make lint` clean (106 files), `make test` **88 passed**. Speech README (`src/l2_speech/README.md`) with verified manual test scripts; **live TTS verified** — `.venv-tts` shared-deps gap fixed, real Kokoro synthesis produced 108KB PCM |
| **Run & try it** | ✅ done | **Complete voice loop live**: `make run` → browser at `http://localhost:8000` → press mic → speak → Casper hears you (Moonshine STT) and replies out loud (Kokoro TTS). Verified end-to-end on the wire (heard "Hello Casper, how are you today?", replied with 129KB of real speech). App consolidated onto Python 3.12 (`.venv-tts`) so the daemon can speak |

*This table gets filled in as each step completes — read it to see where we are.*
