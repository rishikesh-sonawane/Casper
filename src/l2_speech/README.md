# Casper Speech Component

Everything that lets Casper **hear you** and **talk back**. This covers two
layers of the codebase:

- `src/l2_speech/` — the "listening" side: turning your microphone audio into
  text, detecting your voice, and spotting the wake phrase.
- `src/l8_output/` — the "talking" side: turning text into speech and playing
  it through your speakers.

All config lives in `config/settings.yaml` under the `audio`, `vad`, and
`wake_word` sections. There are **no hardcoded values** in the code — every
number (sample rate, threshold, voice) comes from that file. The backend port
also comes from `config/settings.yaml` (`ports.backend`, default 8000), so
changing it is a one-line edit and `make run` uses the same value.

Everything runs on **Python 3.12** (`.venv-tts`) because Kokoro needs Python
<3.13 — that venv is now the single app runtime.

---

## 0. Try it right now (the live voice loop)

The complete loop works in your browser:

```bash
make run
```

Then open **http://localhost:8000** — you'll see a page with one button.
Press it, speak, and Casper hears you (Moonshine STT) and replies out loud
(Kokoro TTS). First run downloads the model weights (~1–2 min each).

That's the real system: mic → `/ws` → STT → reply → TTS → speaker.

---

## 1. What each file does (plain English)

### Listening side — `src/l2_speech/`

| File | What it does |
|------|--------------|
| `stt_engine.py` | **Speech-To-Text.** Converts microphone PCM audio into text using the Moonshine model. Supports two modes: one-shot (`transcribe` a whole chunk at once) and **streaming** (`begin` / `add_audio` / `end`) where partial text appears as you talk, for low latency. Language comes from the `STT_LANGUAGE` env var (default `en`). |
| `vad_engine.py` | **Voice Activity Detection.** Tells us *when someone is actually speaking* vs. silence/noise. Silero VAD works on small 512-sample frames (32ms @ 16kHz); `process_frame` returns a 0.0–1.0 speech probability, and the configurable `vad.threshold` decides the cutoff. This is also the foundation for barge-in (talking over Casper). |
| `wake_word_detector.py` | **Wake phrase.** Listens for a phrase (e.g. "hey casper") before starting to process a command. Ships with openWakeWord's built-in generic models; you can drop in a custom "hey casper" model later by setting `wake_word.model_path` in config. |
| `audio_buffer.py` | **Circular buffer.** Keeps a rolling ~2 seconds of the most recent audio so that a command spoken *right after* the wake phrase isn't lost. Vectorized (numpy), with correct wrap/evict/tail-keep behaviour. |
| `voice_pipeline.py` | **The conductor.** Ties STT + TTS + VAD + queue + player into one voice conversation loop. The `processor` hook is the single plug-in point where Phase 3 will attach the LLM orchestrator/router — until then it echoes your text back so the pipeline is testable on its own. |
| `livekit_handler.py` | LiveKit room/session handling (browser → server audio transport). Lower priority for now. |

### Talking side — `src/l8_output/`

| File | What it does |
|------|--------------|
| `tts_engine.py` | **Text-To-Speech.** Synthesizes speech with Kokoro-82M via `kokoro-mlx` (default voice `af_sky`, 24kHz output). Splits text into complete sentences first so we can speak as soon as a sentence finishes. Runs in the **`.venv-tts`** venv (Python 3.12) because kokoro-mlx needs Python <3.13. |
| `streaming_synthesizer.py` | **Low-latency synthesis loop.** Feeds tokens into TTS and emits PCM audio **per sentence** — the first audio starts playing long before the full reply is written. |
| `audio_queue.py` | **Buffer between TTS and playback.** An asyncio queue that smooths audio chunks so playback and synthesis don't need to be perfectly in sync. |
| `audio_player.py` | **Speaker output.** Plays PCM in small 100ms chunks, so an `interrupt()` (barge-in) stops playback within ~100ms instead of waiting for the whole reply. |

---

## 2. How it all fits together

```
  You speak
     │
     │ 16kHz PCM frames
     ▼
  [WakeWordDetector] ── wake phrase? ──no──► (keep listening)
     │ yes
     ▼
  [AudioBuffer]  (keeps last ~2s of audio so the command isn't lost)
     │
     ▼
  [VADEngine]  ── is someone speaking? ──no──► (keep listening)
     │ yes
     ▼
  [STTEngine]  ── audio ──► text
     │
     ▼
  [VoicePipeline.processor]  ◄── Phase 3 plugs the LLM orchestrator here
     │                           (for now: echoes text back)
     │ reply text
     ▼
  [StreamingSynthesizer] ── sentence by sentence ──► [TTSEngine] ── PCM
     │
     ▼
  [AudioQueue] ──► [AudioPlayer]  (100ms chunks, interruptible)
     │
     ▼
  You hear Casper
```

### Over the network (WebSocket)

The backend `/ws` endpoint (in `src/l1_frontend/webui_server.py`) speaks a
JSON message protocol. The audio wire format is defined in
`src/l1_frontend/audio_stream.py` (16kHz, 16-bit, mono PCM, base64-encoded).

| You send | Casper replies |
|----------|----------------|
| `{"type": "user_text", "text": "hello"}` | `{"type": "agent_text", "text": "hello"}` (echo until Phase 3) |
| `{"type": "user_audio", "timestamp_ms": 0, "sample_rate": 16000, "pcm": "<base64>"}` | `{"type": "agent_text", "text": "<transcript>", "confidence": ..., "is_final": true}` |
| anything else | `{"type": "error", "text": "unknown type: ..."}` |

---

## 3. How to manually test it

All tests run through `make lint` and `make test` (currently **85 passing**).
For hands-on checks, use the small scripts below — they exercise the real
code paths.

### The two-command way to *try* it (recommended)

These use the **real** models (Moonshine for STT, Kokoro for TTS). First run
downloads the model weights (~1–2 min each); after that they're instant.

```bash
make demo-tts                          # Casper speaks: "Hello, I am Casper..."
make demo-tts "tell me a joke"         # ...or you choose the words
make demo-stt                          # records 5s of your voice, prints the transcript
make demo-stt 10                       # record longer (10s)
```

- **`demo-tts`** runs in `.venv-tts` (Python 3.12) and plays the audio
  through your speakers.
- **`demo-stt`** runs in the main `.venv` and needs your microphone — speak
  clearly after it says "Recording".

### Quick sanity check (no models needed)

```bash
.venv/bin/python - <<'PY'
from src.l2_speech.voice_pipeline import VoicePipeline
import asyncio

async def main():
    pipe = VoicePipeline()
    reply = await pipe.run_utterance("hello casper")  # echo (no models loaded)
    print("reply:", reply)

asyncio.run(main())
PY
```

Expected: `reply: hello casper`. This proves the pipeline, queue, and
synthesizer wiring all work with zero model downloads.

### Test the WebSocket protocol end-to-end

Start the backend on a scratch port, then connect and send each message type:

```bash
.venv/bin/python -m src.main &            # your dev server on :8000
```

```python
import asyncio, json, base64
import websockets

async def check():
    async with websockets.connect("ws://127.0.0.1:8000/ws") as ws:
        await ws.send(json.dumps({"type": "user_text", "text": "hello casper"}))
        print("text reply:", await ws.recv())

        await ws.send(json.dumps({"type": "user_audio", "timestamp_ms": 0,
            "sample_rate": 16000,
            "pcm": base64.b64encode(b"\x00" * 3200).decode("ascii")}))
        print("audio reply:", await ws.recv())

        await ws.send(json.dumps({"type": "bogus"}))
        print("error reply:", await ws.recv())

asyncio.run(check())
```

Expected output:
```
text reply: {"type": "agent_text", "text": "hello casper"}
audio reply: {"type": "agent_text", "text": "", "confidence": 0.0, "is_final": true}
error reply: {"type": "error", "text": "unknown type: bogus"}
```
(The audio transcript is empty because the STT model isn't loaded yet — see
"real models" below. The empty string is the graceful no-model fallback.)

### Real models (requires model weights)

The STT, VAD, and wake-word engines fall back gracefully when their packages
aren't installed. To exercise the *real* models:

```bash
.venv/bin/pip install moonshine-voice silero-vad openwakeword
```

then a real transcription test:

```bash
.venv/bin/python - <<'PY'
from src.l2_speech.stt_engine import STTEngine
import numpy as np, soundfile as sf

stt = STTEngine()
stt.load_model()
print("model loaded:", stt.loaded)

# load a 16kHz mono wav file
pcm, sr = sf.read("/path/to/your.wav", dtype="int16")
stt_result = stt.transcribe(pcm.tobytes(), final=True)
print("transcript:", stt_result.text)
PY
```

> Requires a 16kHz mono WAV. You can make one from any audio with
> `ffmpeg -i in.mp3 -ar 16000 -ac 1 out.wav`.

### Real TTS (Kokoro, via `.venv-tts`)

Kokoro-mlx needs Python 3.12 — the dedicated venv already has it installed
plus the shared deps (python-json-logger, numpy, pyyaml) needed to import
Casper's `src.shared` module:

```bash
.venv-tts/bin/python - <<'PY'
from src.l8_output.tts_engine import TTSEngine

tts = TTSEngine()          # voice + sample rate come from config/settings.yaml
tts.load_model()           # first run downloads Kokoro weights (~2 min)
print("model loaded:", tts.loaded)
pcm = tts.synthesize("Hello, I am Casper.")
print("got", len(pcm) if pcm else 0, "bytes of PCM")
PY
```

Expected: `model loaded: True` then a PCM byte count (a short phrase ≈ 100KB at
24kHz). To actually hear it, save the PCM to a WAV and play it, or use the
`AudioPlayer`.

> **Note:** the whole app now runs on Python 3.12 (`.venv-tts`), so TTS and
> the player share one runtime — the browser page at http://localhost:8000
> is the easiest way to hear it end-to-end.

### Barge-in / interrupt

```bash
.venv/bin/python - <<'PY'
from src.l8_output.audio_player import AudioPlayer
import time, threading

player = AudioPlayer()
t = threading.Thread(target=lambda: player.play_blocking(b"\x00" * 96000))
t.start()
time.sleep(0.5)   # let it start "playing"
player.interrupt()  # should stop within ~100ms
t.join(timeout=5)
print("interrupted cleanly:", not t.is_alive())
PY
```

Expected: `interrupted cleanly: True` (and no port-audio errors if
`sounddevice` is installed; otherwise it logs a warning and skips playback).

> **Note on timing:** the *first* playback call in a process pays audio-device
> initialization latency (can take a second or two) before chunks start. On a
> warm device the interrupt lands ~100ms after `interrupt()`. Use the longer
> `join(timeout=5)` above so a cold first start doesn't false-fail.

---

## 4. Current status (Phase 2 — done, runnable)

- ✅ STT: Moonshine, streaming + one-shot, config-driven, graceful fallback
- ✅ VAD: Silero frame-level with configurable threshold
- ✅ Wake word: built-in models + custom model path support
- ✅ TTS: Kokoro via kokoro-mlx, per-sentence streaming synthesis — **live-verified**
- ✅ Audio buffer vectorized; player barge-in within ~100ms
- ✅ `VoicePipeline` conductor + `/ws` JSON protocol, **complete voice loop**
  (audio in → STT → reply → TTS → audio out) **live-verified end-to-end**
- ✅ **Complete voice UI**: `make run` → http://localhost:8000 → press mic → talk → hear Casper
- ✅ App runs on Python 3.12 (`.venv-tts`) — one runtime for STT + TTS
- ✅ **88 tests passing**, lint + mypy clean
- 🔜 **Phase 3:** the LLM orchestrator/router plugs into
  `VoicePipeline.processor` — until then `handle_text` echoes input.
