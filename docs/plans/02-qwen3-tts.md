# 02 — Qwen3-TTS 0.6B Voice Upgrade

**Status**: Implemented (2026-11-29) and merged to `main` (2026-12-04); Kokoro is still the default. Phase 0 ran with G3/G4 approved, so the only open item is G5 — the A/B listening verdict before `audio.tts_provider` becomes `qwen3`.
**Complexity**: M
**Estimated effort**: 1–2 days
**Risk**: Medium (dependency upgrade, ~2 GB download, latency/memory)
**Depends on**: `mlx-audio`, Qwen3-TTS model download
**Approval gates**: G3 (install), G4 (model download), G5 (default switch)

---

## 1. Problem

Casper currently speaks with Kokoro-82M (`af_sky`) through `kokoro-mlx`. The voice is serviceable but flat: Kokoro’s preset voices have no emotion/style control, and the user wants a more human, expressive voice. Qwen3-TTS 0.6B CustomVoice is a local, Apache-2.0 model with nine preset voices, multilingual support, and strong quality for its size. It runs on Apple Silicon through `mlx-audio`.

This plan upgrades TTS behind the existing `TTSEngine` contract, keeps Kokoro as a fallback, and measures the real latency/memory cost before making Qwen3 the default.

## 2. Goals

- Add an optional Qwen3-TTS 0.6B CustomVoice 6-bit backend (user-selected); Kokoro fallback.
- Select the provider through `config/settings.yaml` (`audio.tts_provider`).
- Preserve the existing PCM contract: 16-bit mono PCM at `audio.tts_sample_rate` (24 kHz).
- Preserve `synthesize`, `synthesize_stream`, `synthesize_chunk`, `list_voices`, and `split_sentences`.
- Keep Kokoro as a working fallback when `mlx-audio` or the model is unavailable.
- Expose provider/model/voice through `/health` and `/voices`.
- Measure and document first-audio latency, total synthesis time, RTF, and memory.
- A/B voices with the user before switching the default; user selected Ryan (Aiden still available).

## 3. Non-goals

- Qwen3-TTS 1.7B (defer until memory headroom is measured).
- Voice cloning / Base models (`ref_audio` + `ref_text`).
- VoiceDesign models.
- Cloud TTS providers (Cartesia/ElevenLabs/etc.).
- Real-time chunk-level prefix-decode streaming (only pursue if measured first-audio is unacceptable).
- Changing the WebSocket protocol or the frontend audio player.
- Emotion/style instructions on 0.6B if the checkpoint ignores `instruct` (verify first).

## 4. Current state (code references)

- `src/l8_output/tts_engine.py:79` — `TTSEngine` is Kokoro-specific.
- `src/l8_output/tts_engine.py:82` — reads `audio.tts_voice` and `audio.tts_sample_rate`.
- `src/l8_output/tts_engine.py:89` — `load_model()` defaults to `mlx-community/Kokoro-82M-bf16` and imports `kokoro_mlx.KokoroTTS`.
- `src/l8_output/tts_engine.py:100` — `synthesize()` returns PCM16 bytes at 24 kHz.
- `src/l8_output/tts_engine.py:117` — `list_voices()` delegates to Kokoro.
- `src/l8_output/tts_engine.py:123` — `synthesize_stream()` delegates to Kokoro’s `generate_stream`.
- `src/l8_output/tts_engine.py:140` — `synthesize_chunk()` calls `synthesize()`.
- `src/l8_output/tts_engine.py:144` — `split_sentences()` delegates to the shared splitter.
- `src/l2_speech/voice_pipeline.py:55` — `TTSProvider` protocol (`load_model`, `split_sentences`, `synthesize_chunk`, `synthesize`).
- `src/l2_speech/voice_pipeline.py:234` — `synthesize_stream_async()` uses `synthesize_stream` when available.
- `src/l8_output/streaming_synthesizer.py` — sentence-level streaming into the audio queue.
- `src/l1_frontend/webui_server.py:58` — `/voices` returns the curated Kokoro shortlist.
- `src/l1_frontend/webui_server.py:66` — `/health` reports `tts: ready|cold`.
- `src/l1_frontend/webui_server.py:91` — `/tts` synthesizes the startup greeting.
- `config/settings.yaml:86` — `audio` section: `tts_sample_rate: 24000`, `tts_voice: af_sky`, `voice_shortlist`, `emotion_speed`.
- `requirements-tts.txt:12` — `kokoro-mlx==0.1.2`.
- Runtime `.venv-tts`: Python 3.12.16, `transformers 5.15.0`, `onnxruntime 1.29.0`, `kokoro-mlx 0.1.2`, `mlx 0.32.1`, `torch 2.13.0`, `numpy 2.5.2`.

Qwen3-TTS facts verified from current docs:

- Model: `mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-6bit` (~1.83 GB; user-selected 6-bit).
- Size: 6-bit is ~1.83 GB (user-selected); 8-bit is ~1.97 GB; 4-bit is ~1.69 GB.
- Sample rate: 24,000 Hz.
- English preset voices: `Ryan` (energetic male), `Aiden` (clear American male).
- Other voices: `Vivian`, `Serena`, `Uncle_Fu`, `Dylan`, `Eric` (Chinese), `Ono_Anna` (Japanese), `Sohee` (Korean).
- Python API:
  ```python
  from mlx_audio.tts.utils import load_model

  model = load_model("mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit")
  for result in model.generate_custom_voice(
      text="Hello from Casper.",
      speaker="Ryan",
      language="English",
      stream=True,
      streaming_interval=0.32,
  ):
      audio = result.audio  # mx.array
      sample_rate = result.sample_rate
  ```
- `model.get_supported_speakers()` lists voices.
- `mlx-audio` is MIT; Qwen3-TTS is Apache-2.0.
- Plain `stream=True` for Qwen3-TTS may be effectively offline (first audio can be several seconds). Real chunk-level streaming requires a prefix-decode approach. Do not promise low latency until measured.

## 5. Requirements

### Functional

| ID | Requirement |
|---|---|
| T-F1 | `audio.tts_provider: qwen3` loads the Qwen3 model and synthesizes speech. |
| T-F2 | `audio.tts_provider: kokoro` keeps the existing behavior unchanged. |
| T-F3 | If the selected provider fails to load, fall back to `audio.tts_fallback_provider` and log a warning. |
| T-F4 | `synthesize()` returns PCM16 bytes at 24 kHz. |
| T-F5 | `synthesize_stream()` yields PCM chunks; if the backend cannot stream, yield one full chunk. |
| T-F6 | `list_voices()` returns the selected provider’s voices. |
| T-F7 | `/voices` returns a provider-aware shortlist. |
| T-F8 | `/health` reports `tts`, `tts_provider`, `tts_model`, and `tts_voice`. |
| T-F9 | The startup greeting `/tts` uses the selected provider. |
| T-F10 | Emotion tags continue to work for Kokoro; Qwen3 uses `instruct` only if supported. |

### Non-functional

| ID | Requirement |
|---|---|
| T-N1 | No cloud calls; model runs locally after download. |
| T-N2 | No secrets; no model weights committed. |
| T-N3 | Kokoro remains installable and usable in the same environment, or a documented fallback environment exists. |
| T-N4 | First-audio latency is measured and documented; no regression beyond the agreed budget. |
| T-N5 | Peak memory is measured; the app stays within the 16 GB machine’s headroom. |
| T-N6 | Unit tests do not require the real model or a GPU. |
| T-N7 | The WebSocket/audio protocol is unchanged. |

## 6. Design decisions

### D1 — Keep `TTSEngine` as the facade; add small backends

Refactor `src/l8_output/tts_engine.py` into:

```
src/l8_output/tts/
  __init__.py
  engine.py          # TTSEngine facade + provider selection
  kokoro_backend.py  # current Kokoro logic
  qwen3_backend.py   # Qwen3-TTS logic
  sanitize.py        # sanitize_for_speech (unchanged)
```

Or, if a smaller diff is preferred, keep `tts_engine.py` and add two private classes in the same file. The facade keeps the public contract:

```python
class TTSEngine:
    def load_model(self) -> None: ...
    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None: ...
    def synthesize_stream(self, text: str, *, speed: float = 1.0) -> Iterator[bytes]: ...
    def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes | None: ...
    def list_voices(self) -> list[str]: ...
    def split_sentences(self, text: str) -> list[str]: ...
    @property
    def loaded(self) -> bool: ...
```

**Why**: `VoicePipeline` and the WebSocket layer depend on this contract; changing it would ripple through tests and the frontend.

### D2 — Provider selection is config-driven

```yaml
audio:
  tts_provider: "kokoro"          # kokoro | qwen3 (switch after A/B)
  tts_fallback_provider: "kokoro" # kokoro | none
  tts_sample_rate: 24000
  tts_voice: "af_sky"             # Kokoro voice; ignored by qwen3
  qwen3:
    model: "mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-6bit"
    voice: "Ryan"                 # Ryan (user choice; Aiden still available)
    language: "English"
    streaming_interval: 0.32
    instruct: ""                  # only if the checkpoint supports it
  voice_shortlist:
    kokoro: [af_sky, af_heart, af_bella, am_michael, bf_emma, bm_george]
    qwen3: [Ryan, Aiden, Vivian, Serena]
```

Keep the old flat keys working for one release: if `audio.tts_voice` exists and `audio.qwen3.voice` is empty, use `tts_voice`. If `audio.voice_shortlist` is a list, treat it as the Kokoro shortlist.

**Why**: The user can A/B without code changes; the default stays Kokoro until Qwen3 is verified.

### D3 — Lazy imports and graceful fallback

- `qwen3_backend.py` imports `mlx_audio` inside `load_model()`.
- If the import fails, log a warning and return `False`; `TTSEngine` then tries the fallback provider.
- If the model download/load fails, same fallback.
- `loaded` is true only when the selected backend has a model.
- Never download implicitly at import time; `load_model()` is the explicit point.

**Why**: The app must still boot and speak with Kokoro if `mlx-audio` is missing or the model cache is empty.

### D4 — PCM conversion

`result.audio` is an `mx.array` (float waveform). Convert:

```python
import numpy as np
audio = np.asarray(result.audio, dtype=np.float32)
pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
```

Use `result.sample_rate` if present; assert it equals `audio.tts_sample_rate` (24 kHz). If it differs, resample with `soxr` (already available in `.venv-wake`; add to `.venv-tts` if needed) or reject with a clear error. Do not silently send the wrong rate to the browser.

**Why**: The frontend/player expects 24 kHz PCM16. A mismatch would play at the wrong speed/pitch.

### D5 — Streaming strategy: sentence-level first, `stream=True` only if measured

- `synthesize_stream(text)`:
  - If the backend’s `generate_custom_voice(..., stream=True)` yields multiple chunks and the first chunk arrives quickly, yield them.
  - Otherwise, call `synthesize(text)` and yield one chunk.
- Keep `StreamingSynthesizer`’s sentence-level pipeline unchanged: the LLM reply is split into sentences, each sentence is synthesized, and chunks are queued.
- Do not add the prefix-decode streaming hack in v1. Measure first; if first-audio is unacceptable, open a separate plan.

**Why**: Qwen3-TTS’s `stream=True` may not provide real-time first audio; pretending it does would complicate the code without a latency win. Sentence-level streaming is already implemented and predictable.

### D6 — Emotion handling

Current behavior: the LLM emits a leading `[emotion]` tag; `VoicePipeline` strips it, sets `current_emotion`, and `emotion_speed()` maps it to a speed multiplier with jitter.

- **Kokoro**: keep `speed` mapping unchanged.
- **Qwen3 0.6B CustomVoice**: verified 2026-11-29 — `generate_custom_voice` does accept `instruct`. It is exposed as the optional `audio.qwen3.instruct` config string (empty default, forwarded only when set) for style/accent direction; it is **not** wired to the `[emotion]` tags yet. Per-emotion mapping would either:
  - pass `speed` if the API supports it, or
  - synthesize at neutral speed and document that emotion is text-only for Qwen3 0.6B.
- **Qwen3 1.7B CustomVoice** (future): map `[joy]`, `[calm]`, `[sympathy]`, etc. to `instruct` strings.

**Why**: Do not send unsupported parameters; the model may ignore them or error. Keep the emotion contract stable for the caller.

### D7 — Environment compatibility spike before committing to the install

`mlx-audio` may require a newer `mlx` than `kokoro-mlx 0.1.2` tolerates. Current `.venv-tts` has `mlx 0.32.1`; `mlx-audio` may require `mlx >= 0.32.4`.

Plan:

1. Record `pip freeze` for `.venv-tts`.
2. In a **throwaway venv** (or after explicit approval, in `.venv-tts`), install the pinned `mlx-audio` and inspect the resolver output.
3. Run:
   - Kokoro load + synthesize a short line.
   - Qwen3 load + synthesize a short line.
   - `make test` (TTS tests mock the models; the real check is import/load).
4. If both work: add `mlx-audio==<pin>` to `requirements-tts.txt`.
5. If they conflict: create `.venv-tts-qwen` with only Qwen3 deps and a subprocess worker. The worker protocol:
   - Parent sends JSON `{text, voice, language, speed}` over stdin.
   - Child returns length-prefixed PCM16 chunks over stdout.
   - Parent `TTSEngine` spawns the worker lazily and restarts it on crash.
   - This is more complex; only do it if the single-venv path fails.

**Why**: A failed dependency upgrade could break the current voice. Prove compatibility first.

### D8 — Provider-aware `/voices` and `/health`

`/voices`:

```python
provider = get_setting("audio", "tts_provider", default="kokoro")
available = pipe.tts.list_voices()
shortlist = get_setting("audio", "voice_shortlist", default={}).get(provider, [])
return {"voices": [v for v in shortlist if v in available] or available}
```

`/health` adds:

```json
{
  "services": {
    "tts": "ready",
    "tts_provider": "qwen3",
    "tts_model": "mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-6bit",
    "tts_voice": "Ryan"
  }
}
```

Keep the existing `tts` key for backward compatibility.

**Why**: The sidebar and settings picker need to know which provider/voice is active; tests can assert the new keys without breaking old clients.

## 7. Configuration changes

`config/settings.yaml`:

```yaml
audio:
  tts_provider: "kokoro"
  tts_fallback_provider: "kokoro"
  tts_sample_rate: 24000
  tts_voice: "af_sky"
  qwen3:
    model: "mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-6bit"
    voice: "Ryan"
    language: "English"
    streaming_interval: 0.32
    instruct: ""
  voice_shortlist:
    kokoro: [af_sky, af_heart, af_bella, am_michael, bf_emma, bm_george]
    qwen3: [Ryan, Aiden, Vivian, Serena]
  emotion_speed:
    joy: 1.08
    excited: 1.1
    calm: 0.92
    sympathy: 0.9
    neutral: 1.0
  emotion_jitter: 0.03
```

`requirements-tts.txt`:

```text
kokoro-mlx==0.1.2
mlx-audio==<verified-pin>
# existing shared deps
```

If a separate Qwen3 venv is required, add `requirements-tts-qwen.txt` and document it in `docs/SETUP.md`/`docs/setup-rishi.md`.

## 8. Data flow

```
LLM reply
  -> VoicePipeline.stream_reply (sentence split)
  -> StreamingSynthesizer
  -> TTSEngine.synthesize_chunk(sentence)
  -> backend.synthesize()
  -> PCM16 24 kHz
  -> /ws agent_audio frame
  -> browser audio queue
```

Startup greeting:

```
/health -> greeting text
browser -> POST /tts {text}
  -> TTSEngine.load_model()
  -> backend.synthesize()
  -> base64 PCM + sample_rate
```

## 9. Implementation phases

### Phase 0 — Compatibility spike (approval required)

- [x] Record `.venv-tts` `pip freeze` (saved to `/tmp/venv-tts-freeze-before-qwen3.txt`).
- [x] Install the pinned `mlx-audio` in a throwaway venv or `.venv-tts` (G3).
- [x] Download the model (G4).
- [x] Verify Kokoro still loads and synthesizes.
- [x] Verify Qwen3 loads, lists voices, and synthesizes a 5-second line.
- [x] Measure load time, first-audio time, total synthesis time, RTF, peak RSS.
- [x] Decide: single venv vs separate worker venv.

**Phase 0 result (2026-11-29, Apple Silicon / 16 GB)**: single venv works.
`mlx-audio 0.6.8` + `mlx 0.32.5`; Kokoro loads (0.8 s) and synthesizes the same
line in 0.23 s steady-state (RTF 0.06, one chunk, first audio 0.22 s). Qwen3 6-bit
`Ryan` loads in 6.7 s, lists 9 speakers, and synthesizes 5.36 s of audio in 4.05 s
(RTF 0.76); `stream=True` really does chunk — 13 chunks, first audio 0.2 s, 1.55 s
total. Peak RSS ≈ 1.0 GB for either backend. A/B WAVs: `/tmp/casper-tts-kokoro.wav`
and `/tmp/casper-tts-qwen3-ryan.wav` (not committed).

**Read-only findings (2026-11-29)**: `pip install --dry-run mlx-audio` inside
`.venv-tts` resolves to `mlx-audio 0.6.8`, bumps `mlx`/`mlx-metal` 0.32.1 →
0.32.5, and adds `miniaudio` + `sentencepiece`; `transformers 5.15.0`, `numpy
2.5.2`, `torch 2.13.0`, and `kokoro-mlx 0.1.2` are left untouched. No Qwen3 model
is in the Hugging Face cache yet. The single-venv path looks viable; Kokoro still
has to be smoke-tested after the real install (G3) before we rely on it.

### Phase 1 — Backend abstraction (no behavior change)

- [x] Extract Kokoro logic into `KokoroBackend`.
- [x] Add `TTSEngine` provider selection with `kokoro` as the default.
- [x] Keep all existing tests passing.
- [x] Add tests for provider selection and fallback.

### Phase 2 — Qwen3 backend

- [x] Implement `Qwen3Backend.load_model()`, `synthesize()`, `synthesize_stream()`, `list_voices()`.
- [x] Convert `mx.array` to PCM16 safely.
- [x] Add config keys.
- [x] Unit tests with a fake `mlx_audio` module:
  - load success/failure;
  - voice list;
  - PCM conversion;
  - sample-rate mismatch;
  - streaming fallback;
  - fallback to Kokoro.

### Phase 3 — Wire `/voices`, `/health`, `/tts`

- [x] Provider-aware shortlist.
- [x] Add health fields.
- [x] Ensure `/tts` uses the selected provider.
- [x] Update `test_webui_frames.py` / `test_ws_protocol.py` expectations if needed.

> Implemented in `src/l8_output/tts_engine.py` (single module: `_KokoroBackend`,
> `_Qwen3Backend`, `TTSEngine` facade — the smaller-diff D1 option) rather than
> splitting into a package, to keep import paths and the public contract stable.

### Phase 4 — A/B and default switch

- [ ] Live A/B with the user: 10 representative lines (greeting, research answer, coding summary, emotional line).
- [x] Measure first-audio and total time for Kokoro vs Qwen3 (numbers in Phase 0 result and `docs/setup-rishi.md`).
- [ ] Choose the default voice (`Ryan`; user selected Ryan) and A/B Aiden.
- [ ] Switch `audio.tts_provider: qwen3` only with G5 approval.
- [ ] Keep `tts_fallback_provider: kokoro`.

### Phase 5 — Docs and memory

- [x] `docs/API.md`: `/health` fields, `/voices` behavior.
- [x] `docs/SETUP.md` + `docs/setup-rishi.md`: install/download/verify/fallback.
- [x] `CHANGELOG.md`: Added/Changed.
- [x] `.ai-memory`: active task, session log, system state, ADR-023 for the provider/fallback decision.
- [x] `make test`, `make lint`; ask before commit.

## 10. Testing strategy

### Unit (no real model)

- `src/tests/unit/test_tts_engine.py`
  - provider selection from config;
  - fallback when import/load fails;
  - `list_voices` provider-aware;
  - `synthesize` PCM conversion and length;
  - `synthesize_stream` yields chunks / falls back to one chunk;
  - sample-rate mismatch handling;
  - `sanitize_for_speech` unchanged.
- Fake `mlx_audio` module via `monkeypatch`/`sys.modules`.
- Fake Kokoro backend for fallback tests.

### Integration

- `/tts` with a fake `TTSEngine` returns base64 PCM + 24 kHz.
- `/voices` returns the provider shortlist.
- `/health` includes provider/model/voice.
- WebSocket `agent_audio` path unchanged (existing tests).

### Live/manual

- [ ] Startup greeting speaks with Qwen3.
- [ ] Typed reply speaks with Qwen3.
- [ ] Spoken turn speaks with Qwen3.
- [ ] A/B Kokoro vs Qwen3 on the same 10 lines.
- [ ] Measure first-audio and total time; record numbers.
- [ ] Measure peak memory (`ps`/Activity Monitor).
- [ ] Force fallback (rename the model cache or set `tts_provider: qwen3` with `mlx-audio` hidden) → Kokoro still speaks.
- [ ] Long reply (multiple sentences) does not stall or overlap.
- [ ] Emotion tags do not error on Qwen3 0.6B.

## 11. Observability

- Log at INFO: provider, model, voice, load duration, synthesis duration, first-chunk duration, text length.
- Log at WARNING: fallback activation and the reason (import error, load error, unsupported voice).
- `/health`: `tts_provider`, `tts_model`, `tts_voice`.
- Optional metrics: `tts_load_ms`, `tts_first_chunk_ms`, `tts_total_ms`, `tts_fallback_total`.
- Never log full reply text at INFO (it may contain personal data); log length.

## 12. Rollback

- Set `audio.tts_provider: kokoro` (no reinstall needed).
- If `mlx-audio` caused a dependency problem, restore `.venv-tts` from the recorded `pip freeze` or recreate the venv from `requirements-tts.txt`.
- The Qwen3 model cache can remain on disk; it is not loaded unless selected.
- No data migration; the WS protocol is unchanged.

## 13. Acceptance criteria

- [ ] `audio.tts_provider: qwen3` speaks all reply paths with Qwen3-TTS.
- [ ] `audio.tts_provider: kokoro` still works unchanged.
- [ ] Missing `mlx-audio`/model falls back to Kokoro with a clear warning.
- [ ] `/health` and `/voices` report the active provider/model/voice.
- [ ] PCM is 24 kHz PCM16 and plays at the correct speed/pitch.
- [ ] First-audio latency and memory are measured and documented.
- [ ] Unit tests cover provider selection, fallback, conversion, and voice listing.
- [ ] `make test` and `make lint` pass.
- [ ] Docs, CHANGELOG, and memory are updated.
- [ ] User approves the default switch and commit.

## 14. Risks and mitigations

| Risk | Mitigation |
|---|---|
| `mlx-audio` upgrades `mlx`/`transformers` and breaks Kokoro | Compatibility spike; pin versions; fallback venv/worker; keep Kokoro tests |
| Model download is large/slow | Explicit G4 approval; resumeable Hugging Face cache; document size |
| First-audio latency is worse than Kokoro | Measure; keep sentence-level streaming; do not promise `stream=True`; A/B before default switch |
| Memory pressure on 16 GB | Measure RSS; 8-bit ~2 GB; consider 6-bit/4-bit if needed; keep Kokoro fallback |
| 0.6B ignores `instruct` | Verify; do not send unsupported args; document text-only emotion for 0.6B |
| Voice quality is subjective | A/B with the user; `Ryan`/`Aiden` shortlist; easy config switch |
| `mx.array` conversion artifacts | Clip to [-1, 1]; use int16; test with known waveform |
| Wrong sample rate | Assert 24 kHz; resample or fail loudly |
| License confusion | `mlx-audio` MIT; Qwen3-TTS Apache-2.0; record in ADR |

## 15. Open questions (user decisions)

1. Default English voice: `Ryan` (user-selected; Aiden still A/B).
2. Model precision: 6-bit (user-selected); can switch to 8-bit if A/B reveals quality/memory tradeoff.
3. Switch `tts_provider` to `qwen3` after functional A/B (user decision).
4. Is a separate Qwen3 venv acceptable if the single-venv install conflicts?
5. Should the 1.7B model be reconsidered later if memory headroom is good?
6. Should emotion tags map to `instruct` only on 1.7B, or should 0.6B use speed changes?

## 16. End result

Casper speaks with a noticeably more natural voice through Qwen3-TTS 0.6B CustomVoice (6-bit, `Ryan`), selected by config. Kokoro remains a one-key fallback. The user can A/B voices, and the measured latency/memory numbers are recorded before Qwen3 becomes the default.
