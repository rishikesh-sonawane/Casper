# 03 — SmartTurn Learned Endpointing

**Status**: Implemented (2026-12-04) — see §17
**Complexity**: M
**Estimated effort**: 1–2 days
**Risk**: Medium (live voice-loop change, latency, model accuracy)
**Depends on**: SmartTurn v3.2 CPU ONNX model (~8 MB)
**Approval gates**: G6 (model download)

---

## 1. Problem

Casper currently ends a turn with a fixed VAD-silence heuristic: 30 frames (~960 ms) of silence after at least 5 speech frames (`config/settings.yaml:107-116`). Short transcripts get 60 frames (~1.92 s). This is predictable but wrong in both directions:

- A user who pauses mid-thought (“I want to book a flight … um …”) gets cut off.
- A user who finishes speaking waits ~1 s before Casper responds.

SmartTurn v3.2 is a small learned model that looks at the last 8 seconds of the user’s turn and predicts whether the thought is complete. It runs locally on CPU in roughly 10–65 ms and is designed to be paired with a VAD like Silero. This plan integrates it into `VoiceSession` while keeping the heuristic as a fallback.

## 2. Goals

- Detect end-of-turn with SmartTurn v3.2 instead of silence alone.
- Reduce the time between “user finished” and “Casper responds.”
- Avoid cutting off mid-sentence pauses.
- Keep the existing VAD, STT, WebSocket, and audio protocol unchanged.
- Keep the heuristic fallback when the model is missing or fails.
- Make the provider, model path, threshold, and timing config-driven.
- Measure end-of-turn latency and false-cutoff rate before/after.

## 3. Non-goals

- Replacing Silero VAD or Moonshine STT.
- Adopting the full Pipecat framework or its pipeline abstractions.
- Training or fine-tuning SmartTurn.
- Multi-language threshold tuning beyond English v1.
- Changing the browser’s mic uplink or the `agent_text`/`agent_audio` frames.
- Predicting turn start (VAD already does that).
- Semantic interruption/barge-in changes (existing `interrupt` path stays).

## 4. Current state (code references)

- `src/l2_speech/turn_detector.py:16` — `TurnDetector` heuristic: `end_of_turn(speech_prob, silence_ms)`; `silence_ms` default 800; optional `model_path` is stored but unused.
- `src/l2_speech/voice_session.py:20` — `VoiceSession` owns STT + VAD frame processing.
- `src/l2_speech/voice_session.py:60` — `add_pcm(pcm) -> (partial, final_result_or_None)`.
- `src/l2_speech/voice_session.py:72` — VAD works on 512-sample frames (32 ms @ 16 kHz).
- `src/l2_speech/voice_session.py:83` — `required_silence` uses `vad.silence_frames_end`; short utterances use `short_utterance_silence_frames`.
- `src/l2_speech/voice_session.py:88` — finalizes when `speech_frames >= min_speech_frames` and `quiet_frames >= required_silence`.
- `src/l1_frontend/webui_server.py:328-347` — streaming chunks create/use `VoiceSession`, send partials, and finalize on `result`.
- `src/l1_frontend/webui_server.py:348-358` — one-shot clip path.
- `src/l2_speech/vad_engine.py:18` — `FRAME_SAMPLES = 512`.
- `config/settings.yaml:280` — `turn_detector.model_path` and `silence_ms`.
- `config/settings.yaml:107` — `vad.threshold`, `min_speech_frames`, `silence_frames_end`, `short_utterance_*`.

SmartTurn facts verified from current docs/source:

- `LocalSmartTurnAnalyzerV3` uses a `smart-turn-v3.2-cpu` ONNX model bundled with Pipecat.
- Model input: 16 kHz mono PCM; up to 8 seconds; pad zeros **at the beginning** if shorter; truncate from the beginning if longer.
- Features: Whisper-style log-mel, input shape `(1, 80, 800)`.
- Run after VAD detects silence; use the entire current turn recording.
- If the model says incomplete and speech resumes, re-run on the entire turn including the new audio.
- Fallback: if silence continues beyond `stop_secs`, mark complete.
- CPU inference is fast (~65 ms on a standard instance; SmartTurn v3 is designed for CPU).
- Model: `huggingface.co/pipecat-ai/smart-turn-v3` (`smart-turn-v3.2-cpu.onnx`, ~8 MB).
- License: BSD-2-Clause.
- The upstream standalone training repo pins `transformers==4.48.2`; the inference path in Pipecat vendors the feature extraction and does **not** require Transformers. This plan uses the vendored path, so the main app venv is sufficient.

## 5. Requirements

### Functional

| ID | Requirement |
|---|---|
| S-F1 | Buffer the current turn’s 16 kHz mono PCM, capped at `turn_detector.max_audio_s` (8 s). |
| S-F2 | When VAD detects a pause of `vad_stop_ms`, run SmartTurn on the buffered turn. |
| S-F3 | If the model predicts complete (score >= `threshold`), finalize the turn. |
| S-F4 | If incomplete, continue listening; re-run on the full turn after the next speech + pause. |
| S-F5 | If silence continues beyond `max_wait_ms`, finalize as a fallback. |
| S-F6 | If the model is missing or inference fails, use the existing heuristic (`silence_frames_end`). |
| S-F7 | Short utterances (fewer than `vad.short_utterance_words`) keep a longer safety window. |
| S-F8 | `cancel()` / disconnect clears the turn buffer and detector state. |
| S-F9 | `turn_detector.provider: heuristic` disables SmartTurn without removing the model. |

### Non-functional

| ID | Requirement |
|---|---|
| S-N1 | Inference runs off the asyncio event loop (thread) so one session cannot stall others. |
| S-N2 | Model load is lazy and explicit; no implicit download at runtime. |
| S-N3 | No cloud calls; model is local and offline. |
| S-N4 | Model file is not committed; document the download and checksum. |
| S-N5 | End-of-turn latency is measured and documented; no regression for short utterances. |
| S-N6 | Unit tests do not require the real ONNX model. |
| S-N7 | The WebSocket/HTTP contract is unchanged. |

## 6. Design decisions

### D1 — New `SmartTurnDetector`, keep `TurnDetector` as fallback

Add `src/l2_speech/smart_turn_detector.py`:

```python
class SmartTurnDetector:
    def __init__(
        self,
        model_path: str | None = None,
        *,
        threshold: float = 0.5,
        sample_rate: int = 16000,
        max_audio_s: float = 8.0,
    ) -> None: ...

    @property
    def loaded(self) -> bool: ...

    def load_model(self) -> bool: ...

    def predict(self, pcm: bytes) -> float:
        """Return end-of-turn probability for the current turn audio."""
```

Keep `TurnDetector` unchanged for the heuristic path. `VoiceSession` chooses the detector from config:

- `turn_detector.provider: smart_turn` → `SmartTurnDetector` if loaded, else `TurnDetector`.
- `turn_detector.provider: heuristic` → `TurnDetector`.

**Why**: The existing heuristic is a proven fallback; do not delete it. A separate class keeps ONNX/numpy imports isolated.

### D2 — Vendor the Whisper log-mel feature extractor; do not depend on Pipecat or Transformers

Add `src/l2_speech/smart_turn_features.py` containing a vendored copy of Pipecat’s `compute_whisper_log_mel_features` (BSD-2-Clause, with attribution and license header). The function:

- takes a float32 mono waveform at 16 kHz;
- computes an 80-bin log-mel spectrogram;
- pads/truncates to 800 frames (8 s);
- normalizes as the model expects;
- returns shape `(80, 800)`.

Add a small test that asserts shape, dtype, determinism, and that a known sine/silence input produces finite values.

**Why**: Depending on the full `pipecat-ai` package would pull a large framework into Casper for one model. Depending on `transformers` would add a heavy dependency and a version conflict. Vendoring the reference feature extractor keeps the runtime small and reproducible.

**Attribution**: include the Pipecat BSD-2 license text and source URL in the file header and `docs/THIRD_PARTY.md` (create if missing).

### D3 — Model download is a separate, verified step

Add `scripts/fetch_smart_turn_model.py`:

- downloads `smart-turn-v3.2-cpu.onnx` from `huggingface.co/pipecat-ai/smart-turn-v3` to `models/smart_turn_v3.2_cpu.onnx`;
- verifies a pinned SHA-256;
- prints the path and size;
- refuses to overwrite unless `--force`.

Config:

```yaml
turn_detector:
  provider: "smart_turn"
  model_path: "models/smart_turn_v3.2_cpu.onnx"
  threshold: 0.5
  max_audio_s: 8
  vad_stop_ms: 200
  max_wait_ms: 3000
  fallback_silence_ms: 800
  short_utterance_max_wait_ms: 4000
```

**Why**: Reproducible, auditable, and no runtime surprise downloads. The model is small but still a side effect that needs approval.

### D4 — `VoiceSession` algorithm

State additions:

```python
self._turn_audio = bytearray()          # 16 kHz mono PCM16
self._pause_evaluated = False
self._last_speech_frame = 0
self._smart_turn_waiting_since = 0
```

On each `add_pcm`:

1. Append `pcm` to `_turn_audio`; trim to the last `max_audio_s * 16000 * 2` bytes.
2. Run STT and VAD as today.
3. On a speech frame:
   - increment `_speech_frames`, reset `_quiet_frames`;
   - set `_pause_evaluated = False`;
   - clear `_smart_turn_waiting_since`.
4. On a quiet frame:
   - increment `_quiet_frames`.
5. If `_speech_frames < min_speech_frames`, return no result.
6. Compute `quiet_ms = _quiet_frames * 32`.
7. If `quiet_ms < vad_stop_ms`, return no result.
8. If `not _pause_evaluated`:
   - run `SmartTurnDetector.predict(_turn_audio)` (or the heuristic);
   - set `_pause_evaluated = True`;
   - if complete → `finish()`;
   - if incomplete → record `_smart_turn_waiting_since = now`; continue.
9. If `_pause_evaluated` and `now - _smart_turn_waiting_since >= max_wait_ms`:
   - finalize as a fallback (log “SmartTurn incomplete; max wait reached”).
10. If the detector is unavailable, use the existing `required_silence` logic exactly as today.

Short utterances:

- If `len(partial.split()) < short_utterance_words`, use `max(short_utterance_max_wait_ms, max_wait_ms)` before the fallback finalize.
- Do not finalize solely because SmartTurn says incomplete before that window.
- If SmartTurn says complete, finalize immediately.

**Why**: This preserves the “don’t cut off ‘hey casper’” behavior while allowing SmartTurn to end longer thoughts promptly.

### D5 — Async execution in the WebSocket layer

`VoiceSession.add_pcm` stays synchronous for tests and internal callers. Add:

```python
async def add_pcm_async(self, pcm: bytes) -> tuple[str, STTResult | None]:
    return await asyncio.to_thread(self.add_pcm, pcm)
```

In `webui_server._process_frame`, replace `session.add_pcm(pcm)` with `await session.add_pcm_async(pcm)`.

**Why**: ONNX inference and STT can take tens of milliseconds; running them in a worker thread keeps the event loop responsive. Each session owns its detector/state, so the thread hop is safe.

**Caveat**: `VoiceSession` calls `self.pipe.stt` and `self.pipe.vad`, which may be shared. That sharing already exists; the thread hop does not add a new cross-session race beyond what the current code has. If a shared STT is not thread-safe, use a per-session STT or a lock; verify with the existing multi-session tests.

### D6 — Runtime environment: main app venv first, `.venv-wake` fallback

The app runs in `.venv-tts` (Python 3.12), which already has `onnxruntime 1.29.0` and `numpy 2.5.2`. Add `soxr` (small) to `requirements-tts.txt` if it is not already present.

The vendored feature extractor uses only `numpy`; the detector uses `onnxruntime`. No `transformers` or `pipecat-ai` is required.

If a future model requires the upstream Transformers feature extractor:

- create a tiny worker script run by `.venv-wake` (which already has `onnxruntime`, `numpy`, `soxr`);
- communicate over stdin/stdout with length-prefixed JSON/PCM;
- keep the parent-side interface unchanged.

**Why**: Avoid a subprocess/IPC layer unless necessary. The research note about `.venv-wake` was driven by the upstream training repo’s `transformers==4.48.2` pin; the inference path does not need it.

### D7 — Threshold and calibration (user-selected)

- Default `threshold: 0.5` (user-selected default).
- Calibrate on 10–20 real turns: complete thoughts, mid-sentence pauses, short commands (“hey casper”), and trailing-off speech.
- User can raise if A/B shows false cuts; keep `max_wait_ms` as the safety net.

**Why**: A model score is not meaningful without calibration on the user’s mic and speaking style.

### D8 — Fallback behavior is explicit

- Model missing → log once, use heuristic.
- ONNX error → log warning, use heuristic for the rest of the session.
- `provider: heuristic` → never load the model.
- `/health` can report `turn_detector: smart_turn|heuristic|fallback`.

**Why**: The voice loop must never hang or fail because an optional model is unavailable.

## 7. Configuration changes

`config/settings.yaml`:

```yaml
turn_detector:
  provider: "smart_turn"       # smart_turn | heuristic
  model_path: "models/smart_turn_v3.2_cpu.onnx"
  threshold: 0.5
  max_audio_s: 8
  vad_stop_ms: 200             # pause length before running the model
  max_wait_ms: 3000            # finalize even if the model says incomplete
  fallback_silence_ms: 800     # heuristic fallback
  short_utterance_max_wait_ms: 4000
```

Keep `vad.silence_frames_end`, `vad.short_utterance_*` for the heuristic fallback.

`requirements-tts.txt`:

```text
onnxruntime>=1.29
soxr>=0.5
```

(If `onnxruntime` is already pinned elsewhere, keep one pin.)

## 8. Data flow

```
browser mic PCM (16 kHz mono)
  -> /ws user_audio (final=false)
  -> VoiceSession.add_pcm_async
     -> STT.add_audio (partials)
     -> VAD frames (512 samples / 32 ms)
     -> turn audio buffer (last 8 s)
     -> pause detected (vad_stop_ms)
        -> SmartTurnDetector.predict(turn audio)
           -> features (80 x 800)
           -> ONNX -> probability
        -> complete?  -> finish() -> final STT result -> reply
        -> incomplete? -> keep listening
           -> max_wait_ms reached -> finish() fallback
  -> partial `agent_text` frames unchanged
  -> final `agent_text` + reply unchanged
```

## 9. Implementation phases

### Phase 0 — Model + inference spike (G6 approval)

- [ ] Download `smart-turn-v3.2-cpu.onnx`; verify SHA-256.
- [ ] Inspect the ONNX input/output names and shape.
- [ ] Vendor/implement the feature extractor.
- [ ] Run inference on:
  - a complete sentence;
  - a sentence with a mid-pause;
  - silence;
  - a short “hey casper” clip.
- [ ] Record scores and inference time; confirm the output is a probability (apply sigmoid only if needed).

### Phase 1 — Detector + feature tests

- [ ] Add `src/l2_speech/smart_turn_features.py` (BSD-2 attribution).
- [ ] Add `src/l2_speech/smart_turn_detector.py`.
- [ ] Unit tests with a fake ONNX session:
  - load missing file → `loaded == False`;
  - predict shape/range;
  - padding at the start for short audio;
  - truncation for >8 s;
  - inference error → fallback.
- [ ] `make test`, `make lint`.

### Phase 2 — VoiceSession integration

- [ ] Add the turn buffer and pause/incomplete/max-wait logic.
- [ ] Add `turn_detector` injection (constructor param, default from config).
- [ ] Keep heuristic behavior when the detector is unavailable.
- [ ] Add `add_pcm_async`; switch `webui_server` to it.
- [ ] Unit tests for:
  - complete at first pause;
  - incomplete then complete;
  - incomplete then max wait;
  - short utterance not cut off;
  - missing model → heuristic;
  - `cancel()` clears state;
  - buffer trim.

### Phase 3 — Integration and manual calibration

- [ ] WebSocket integration test with a fake detector.
- [ ] Live: scripted pauses, short commands, trailing-off speech.
- [ ] Measure:
  - pause → finalize latency (heuristic vs SmartTurn);
  - false cutoffs;
  - inference ms;
  - CPU/memory.
- [ ] Tune `threshold`, `vad_stop_ms`, `max_wait_ms`.
- [ ] Record numbers in `docs/setup-rishi.md`.

### Phase 4 — Docs and memory

- [ ] `docs/API.md`: `/health` turn-detector status if added; otherwise no contract change.
- [ ] `docs/setup-rishi.md`: model download, config, calibration, fallback.
- [ ] `docs/THIRD_PARTY.md`: Pipecat BSD-2 attribution.
- [ ] `CHANGELOG.md`.
- [ ] `.ai-memory`: active task, session log, system state, ADR for “vendored SmartTurn inference in the app venv.”
- [ ] `make test`, `make lint`; ask before commit.

## 10. Testing strategy

### Unit

- `src/tests/unit/test_smart_turn_features.py`
  - output shape `(80, 800)`;
  - finite values;
  - deterministic for the same input;
  - short audio is padded at the start;
  - long audio is truncated from the start.
- `src/tests/unit/test_smart_turn_detector.py`
  - missing model → not loaded;
  - fake session returns a probability;
  - threshold comparison;
  - inference exception → fallback flag.
- `src/tests/unit/test_voice_session.py` (extend)
  - complete/incomplete/max-wait;
  - short utterance;
  - heuristic fallback;
  - buffer trim;
  - cancel/reset.
- `src/tests/unit/test_turn_detector.py` (keep) — heuristic unchanged.

### Integration

- `src/tests/integration/test_ws_protocol.py` with a fake detector:
  - streaming chunks produce partials;
  - complete decision finalizes and replies;
  - incomplete does not finalize.
- Existing multi-session tests still pass.

### Live/manual

- [ ] “Book a flight … um … tomorrow” → not cut off at the pause.
- [ ] “What’s the weather?” → responds promptly after the final word.
- [ ] “Hey Casper” (short) → not cut off.
- [ ] Trailing off (“I was thinking about …”) → finalizes after `max_wait_ms`.
- [ ] Background noise/TV → no premature finalize.
- [ ] `provider: heuristic` → behavior matches today.
- [ ] Remove/rename the model → fallback works.
- [ ] Measure end-of-turn latency before/after; record.

## 11. Observability

- Log at DEBUG: pause ms, SmartTurn score, decision, inference ms, turn audio length.
- Log at INFO: finalize reason (`smart_turn_complete`, `max_wait`, `heuristic`).
- Log at WARNING: model missing, inference error, fallback activation.
- Optional metrics: `turn_end_latency_ms`, `smart_turn_inference_ms`, `smart_turn_score`, `turn_finalize_reason`.
- Do not log raw audio.

## 12. Rollback

- Set `turn_detector.provider: heuristic`; no model load.
- Or remove/rename the model file; the detector falls back automatically.
- The turn buffer and async wrapper are harmless without the model; keep or revert independently.
- No data migration; the WS protocol is unchanged.

## 13. Acceptance criteria

- [ ] SmartTurn runs locally on CPU with the vendored feature extractor.
- [ ] End-of-turn latency improves versus the fixed 960 ms heuristic (measured).
- [ ] Mid-sentence pauses are not cut off in the manual script.
- [ ] Short utterances are not cut off.
- [ ] Missing model/inference error falls back to the heuristic.
- [ ] Inference does not block the event loop.
- [ ] Unit/integration tests pass; `make test` and `make lint` pass.
- [ ] Model download is reproducible and checksum-verified.
- [ ] Docs, third-party attribution, CHANGELOG, and memory are updated.
- [ ] User approves the diff and commit.

## 14. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Model accuracy on the user’s mic/voice | User default 0.5; calibrate on real turns; keep max-wait fallback; heuristic fallback |
| Feature extractor mismatch | Use the reference implementation; assert shape/range; validate scores on known clips |
| ONNX runtime version incompatibility | Pin `onnxruntime`; test load/inference in the app venv |
| Inference blocks the event loop | `asyncio.to_thread` wrapper; measure |
| Premature cutoff of short commands | Short-utterance max-wait; threshold calibration |
| Trailing-off speech never finalizes | `max_wait_ms` fallback |
| Background noise looks like speech | VAD threshold unchanged; SmartTurn only runs after VAD silence |
| Model file missing after deploy | Explicit download script; health/fallback; docs |
| License/attribution | BSD-2 header + `docs/THIRD_PARTY.md` |
| `.venv-wake` vs main venv confusion | Document the vendored-inference decision; worker fallback only if needed |

## 15. Open questions (user decisions)

1. Run inference in the main app venv (recommended, vendored features) or a subprocess in `.venv-wake`?
2. Default threshold: 0.5 (user-selected); or higher if A/B shows fewer false cuts?
3. `max_wait_ms`: 3 s (recommended) or longer for slow speakers?
4. Apply SmartTurn to all turns, or only after `short_utterance_words`?
5. Should `/health` expose the turn-detector provider/status?
6. Is the ~8 MB model download approved (G6)?

## 16. End result

Casper waits through natural mid-sentence pauses and responds as soon as the user’s thought is complete. The fixed silence heuristic remains as a fallback. End-of-turn latency and false-cutoff behavior are measured, configurable, and documented.

## 17. Implementation record (2026-12-04)

G6 approved; Phases 0–4 done except live calibration on the user's own mic.

- **Model**: `models/smart_turn_v3.2_cpu.onnx`, 8 679 182 bytes, SHA-256
  `2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f`, fetched by
  `scripts/fetch_smart_turn_model.py` (refuses overwrite without `--force`).
  `models/` added to `.gitignore`.
- **ONNX contract (measured, Phase 0)**: input `input_features` `(1, 80, 800)`
  float32; output `logits` `(1, 1)` float32 that is **already a probability**
  (complete 0.92, mid-thought 0.136, "Hey Casper" 0.986, silence 0.987) — no
  sigmoid. Features 2–5 ms, inference 11–16 ms on CPU.
- **Files**: `src/l2_speech/smart_turn_features.py` (vendored Pipecat numpy
  Whisper log-mel, BSD-2/Apache-2 attribution), `src/l2_speech/smart_turn_detector.py`
  (`SmartTurnDetector` + `shared_detector()`), `src/l2_speech/voice_session.py`
  (turn buffer, pause scoring, max-wait, heuristic fallback, `add_pcm_async`),
  `src/l1_frontend/webui_server.py` (`await add_pcm_async`, `/health`
  `turn_detector`), `scripts/fetch_smart_turn_model.py`,
  `docs/THIRD_PARTY.md`.
- **Deviation from D5**: chose a process-wide shared detector instead of a
  per-session one, because the webui constructs a `VoiceSession` per turn and
  each new detector re-loaded the 8.7 MB ONNX session (~180 ms) on the first
  chunk of every turn. `InferenceSession.run` is thread-safe.
- **Config**: `turn_detector.provider/threshold/max_audio_s/vad_stop_ms/
  max_wait_ms/short_utterance_max_wait_ms` as planned; `vad_stop_ms` set to
  250 (not 200) to pair with the 100 ms client chunk size and avoid scoring the
  same pause twice.
- **Live measurement** (`/ws`, three `say` clips streamed at 100 ms/chunk,
  wall clock from the last speech chunk):

  | clip | heuristic | smart_turn | reason |
  |---|---|---|---|
  | "Can you tell me what the weather is going to be like tomorrow?" | 922 ms | 377 ms | `smart_turn_complete` |
  | "Hey Casper" | 1942 ms | 318 ms | `smart_turn_complete` |
  | "I was thinking about" | 929 ms (cut) | 3364 ms | `max_wait` |

  One `Smart Turn v3.2 loaded` line per daemon run (shared detector);
  `provider: heuristic` reproduced the old numbers exactly.
- **Checks**: `make test` 564 passed (20 new: features 5, detector 6, session 9);
  `make lint` ruff + mypy clean (159 files).
- **Calibration (2026-12-11)**: `threshold` 0.5 -> 0.7 using the 41 recorded
  turns in `data/artifacts/audio_audit/` (resampled 24 -> 16 kHz) and the 243
  internal pauses (>=250 ms) found in them, each clip cut 250 ms into the pause
  as the session does. At 0.5: 39/41 turns finalize on the first pause and
  13/243 pauses would end a turn; at 0.7: 37/41 and 5/243. Table in
  `docs/setup-rishi.md`. `max_wait_ms` remains 3 s / 4 s short-utterance (Q3);
  `/health` exposes `turn_detector` (Q5).
- **Open**: re-check the threshold after a mic/room change (§15 Q2); decide
  whether `/health` should report a runtime `fallback` state instead of
  config+file presence.
