# 04 — Custom “Hey Casper” Wake Word

**Status**: Phases 0–1 implemented (2026-12-12 / 2026-12-25); Phases 2–4 pending (G7–G9)
**Interim (2027-01-01)**: `wake_word.engine: words` wakes on the transcriber's text, so the phrase works without this training. Keep this plan for lower CPU use or if that proves unreliable.
**Complexity**: L (blocked on recordings, multi-GB training data, and a trainer repair)
**Estimated effort**: 3–5 days (mostly data/training, not code)
**Risk**: High (data volume, synthetic-vs-real mismatch, false accepts, trainer gaps)
**Depends on**: user recordings; Piper sample generator; RIR/background/negative-feature datasets
**Approval gates**: G7 (recordings), G8 (piper + training-data downloads), G9 (training run + activation)

---

## 1. Problem

Casper’s always-on listener currently uses openWakeWord’s built-in placeholder models (“hey jarvis” / “alexa”). The custom “hey casper” path is documented but **not functional**:

- `scripts/train_wake_word.py` emits a config that is incompatible with openWakeWord 0.6.0.
- It points at asset directories that do not exist in the installed package.
- It points `piper_sample_generator_path` at the openWakeWord package instead of the Piper sample generator.
- It runs a TFLite conversion that requires `tensorflow`/`onnx-tf`, which are not installed.
- It looks for the ONNX model in the wrong directory.
- `WakeWordDetector` passes `model_paths=`, which openWakeWord silently ignores, and uses the default TFLite framework.
- The feature models (`melspectrogram.onnx`, `embedding_model.onnx`) are not downloaded; `Model()` fails to load built-ins.
- `process_frame` converts PCM to float32, but openWakeWord requires int16 PCM.

So even if a model were trained, the app would not load or run it correctly.

## 2. Goals

- Train a local “hey casper” openWakeWord model from synthetic Piper speech plus augmentation.
- Use the user’s real recordings for **held-out evaluation**; optionally mix real clips into training later (not default).
- Run inference fully offline on CPU in `.venv-tts`.
- Hot-swap the custom model via config after training.
- Make the custom model a config path; fall back to a built-in ONNX model if missing.
- Fix the detector API usage and PCM dtype.
- Measure true-positive rate, false accepts, and CPU cost.
- Keep the existing `WakeSession`/WebSocket/browser protocol unchanged.
- Do not commit model binaries or user recordings.

## 3. Non-goals

- Training on cloud GPUs or uploading voice data.
- A custom acoustic model beyond openWakeWord’s DNN.
- Multi-phrase wake words.
- Always-on audio recording/telemetry.
- Replacing the browser’s mic capture.
- Speaker verification (openWakeWord’s optional verifier is out of scope for v1).
- Delete in v1; user scope is evaluation-only, no destructive edits.
- Training in `.venv-tts` (training stays in `.venv-wake`).

## 4. Current state and defects

### Code

> **Fixed:** Phase 0 (2026-12-12) fixed the `WakeWordDetector` items listed below
> (`wakeword_models=`, `inference_framework="onnx"`, int16 PCM, feature/fallback
> paths, load-failure handling); Phase 1 (2026-12-25) repaired the
> `train_wake_word.py` items. No training run or data download has happened yet.

- `scripts/train_wake_word.py:44` — `build_config` emits:
  `positive_train_path`, `rir_paths`, `background_paths`, `background_paths_duplication_rate`, `piper_sample_generator_path`, `max_per_model_class`, `num_models_to_use`, `n_cpu`.
- `scripts/train_wake_word.py:73` — runs `python -m openwakeword.train ... --generate_clips --augment_clips --train_model`.
- `scripts/train_wake_word.py:81` — expects `output_dir/model_name/model_name.onnx`.
- `src/l2_speech/wake_word_detector.py:36` — `Model(model_paths=[...])`; `model_paths` is not an openWakeWord parameter.
- `src/l2_speech/wake_word_detector.py:40` — `Model()` defaults to TFLite.
- `src/l2_speech/wake_word_detector.py:54` — converts PCM to float32 before `predict`.
- `src/l2_speech/wake_session.py:44` — 1280-sample (80 ms) frames; correct.
- `config/settings.yaml:118` — `wake_word.threshold`, `model_path: ""`.
- `src/tests/unit/test_train_wake_word.py:41` — asserts `positive_train_path` and `piper_sample_generator_path` contains “openwakeword”; both are wrong.
- `src/tests/unit/test_wake_word_detector.py` — fakes `openwakeword`; does not catch the API/dtype bugs.

### openWakeWord 0.6.0 trainer requirements (verified from installed source)

`train.py` requires these config keys:

`target_phrase`, `n_samples`, `n_samples_val`, `tts_batch_size`, `augmentation_rounds`, `augmentation_batch_size`, `background_paths`, `background_paths_duplication_rate`, `rir_paths`, `feature_data_files`, `false_positive_validation_data_path`, `model_type`, `layer_size`, `steps`, `max_negative_weight`, `target_false_positives_per_hour`, `batch_n_per_class`, `custom_negative_phrases`, `total_length`, `piper_sample_generator_path`, `output_dir`, `model_name`.

The current config supplies only 8 keys; the trainer will fail immediately on missing keys.

Other verified facts:

- `train.py` exports ONNX to `output_dir/model_name.onnx` (not nested).
- After export it calls `convert_onnx_to_tflite`, which imports `onnx_tf` and `tensorflow`; neither is installed.
- `openwakeword` does **not** bundle RIR/background data; the package has no `data/` directory.
- `openwakeword` does **not** bundle model files; `resources/models` is absent until `openwakeword.utils.download_models()` runs.
- `Model.__init__` signature: `Model(wakeword_models=[...], inference_framework="onnx", melspec_model_path=..., embedding_model_path=...)`.
- `Model.predict` requires int16 PCM (`AudioFeatures` raises `ValueError` for float32).
- `.venv-wake` has openWakeWord 0.6.0, `onnxruntime`, `torch`, `torchaudio`, `librosa`, `scipy`, `soundfile`, `soxr`, `acoustics`, `audiomentations`; it does **not** have `transformers`, `piper-sample-generator`, `tensorflow`, or `onnx-tf`.
- The app runtime `.venv-tts` (Python 3.12) has openWakeWord and `onnxruntime 1.29.0`; it is the inference environment. The legacy `.venv` (Python 3.14) also has them, but the web UI runs in `.venv-tts`.
- `data/wake_samples/` exists but is empty.

## 5. Requirements

### Functional

| ID | Requirement |
|---|---|
| W-F1 | Validate 20–100 real “hey casper” WAV clips (0.4–3.0 s, 16 kHz mono 16-bit). |
| W-F2 | Build a complete openWakeWord 0.6.0 training config from `config/wake_training.yaml`. |
| W-F3 | Generate synthetic positives/negatives with Piper, augment with RIR/background, train, and export ONNX. |
| W-F4 | Skip TFLite export cleanly; Casper only uses ONNX. |
| W-F5 | Copy the trained model to `models/hey_casper.onnx`; never commit it. |
| W-F6 | Evaluate on held-out real clips and background audio; report TPR/FPR/FP-per-hour. |
| W-F7 | Load the custom model with `wakeword_models=[path]` and `inference_framework="onnx"`. |
| W-F8 | Fall back to a built-in ONNX model if the custom model is missing. |
| W-F9 | Pass int16 PCM to openWakeWord. |
| W-F10 | Keep the `WakeSession` latch/reset and WebSocket behavior unchanged. |

### Non-functional

| ID | Requirement |
|---|---|
| W-N1 | Training is offline and local; no voice data leaves the machine. |
| W-N2 | Inference is CPU-only and low-latency (≤10 ms per 80 ms frame target). |
| W-N3 | Training assets and models are git-ignored. |
| W-N4 | The trainer is reproducible from a pinned openWakeWord version and documented data files. |
| W-N5 | Missing assets produce actionable errors, not silent fallbacks. |
| W-N6 | Unit tests do not require training data, Piper, or the real model. |
| W-N7 | The user can re-run training without editing code. |

## 6. Design decisions

### D1 — Repair the trainer config; move it to `config/`

Add `config/wake_training.yaml` (no secrets, no absolute paths):

```yaml
model_name: hey_casper
output_dir: models/wake
target_phrase:
  - "hey casper"
n_samples: 2000
n_samples_val: 500
tts_batch_size: 16
augmentation_rounds: 1
augmentation_batch_size: 16
background_paths:
  - data/wake_training/background
background_paths_duplication_rate:
  - 1
rir_paths:
  - data/wake_training/rir
feature_data_files:
  ACAV100M_sample: data/wake_training/openwakeword_features_ACAV100M_2000_hrs_16bit.npy
false_positive_validation_data_path: data/wake_training/validation_set_features.npy
model_type: dnn
layer_size: 32
steps: 10000
max_negative_weight: 1500
target_false_positives_per_hour: 0.2
batch_n_per_class:
  ACAV100M_sample: 1024
  positive: 50
  adversarial_negative: 50
custom_negative_phrases:
  - "hey capture"
  - "hey caster"
  - "hey caspar"
  - "a casper"
  - "hey jasper"
total_length: 32000
piper_sample_generator_path: vendor/piper-sample-generator
```

`scripts/train_wake_word.py`:

- loads this file;
- resolves paths relative to the repo;
- validates required assets exist;
- validates recordings;
- runs the pipeline and exports `output_dir/model_name.onnx` (the Phase 3 evaluation
  script owns the metrics file).

**Why**: The config is the contract with the upstream trainer. Keeping it in `config/` follows the repo rule and makes re-runs reproducible.

### D2 — ONNX-only training

The upstream `train.py` always calls `convert_onnx_to_tflite` after exporting ONNX. Casper only needs ONNX.

Recommended approach: **port the upstream `__main__` orchestration into `scripts/train_wake_word.py`** and omit the TFLite step. Import the upstream helpers:

```python
from openwakeword.data import (
    generate_adversarial_texts, augment_clips, mmap_batch_generator,
)
from openwakeword.utils import compute_features_from_generator, AudioFeatures
from openwakeword.train import Model
```

The ported function follows the upstream order:

1. create output dirs;
2. generate positive/adversarial train/test clips with Piper;
3. compute `total_length` from the generated test clips;
4. augment and compute feature `.npy` files;
5. build the `Model`, data loaders, and validation loaders;
6. `auto_train(...)`;
7. `export_model(...)` → `output_dir/model_name.onnx`;
8. **stop** (no TFLite).

Keep the upstream Apache-2.0 attribution and record the openWakeWord version in the file header.

The `.venv-wake` environment needs the ONNX exporter dependency (`onnx`; add `onnxscript` only if the installed PyTorch exporter requires it). Verify with the smoke run before the full training run.

Alternative (minimal but brittle): run the upstream CLI with `check=False`, then accept the known TFLite failure if the ONNX exists. Do **not** choose this unless the port is rejected; it hides real errors and prints a traceback.

**Why**: A clean ONNX-only path avoids installing TensorFlow/onnx-tf (large, fragile on macOS/Python 3.11) and avoids depending on an exception.

### D3 — Training assets: explicit downloads, not package-relative guesses

Required layout:

```
data/wake_training/
  rir/                                  # MIT RIR WAVs
  background/                           # AudioSet/FMA background WAVs
  openwakeword_features_ACAV100M_2000_hrs_16bit.npy
  validation_set_features.npy
vendor/piper-sample-generator/          # git clone
  generate_samples.py
  en_US-libritts_r-medium.pt            # Piper voice
```

Sources (use the official openWakeWord `automatic_model_training` notebook cells):

- Piper sample generator: `https://github.com/dscripka/piper-sample-generator`; voice model from its releases.
- RIRs: MIT impulse responses (the notebook downloads a small set).
- Background audio: AudioSet/FMA 16 kHz samples (the notebook downloads a small set).
- Negative features: `openwakeword_features_ACAV100M_2000_hrs_16bit.npy`.
- Validation features: `validation_set_features.npy`.

Add `scripts/fetch_wake_training_data.py` that:

- checks free disk space before downloading;
- downloads the pinned URLs (or prints exact manual commands if a URL is unavailable);
- verifies SHA-256 for the two `.npy` files;
- creates the directory layout;
- refuses to overwrite without `--force`.

**Why**: The current config points at `site-packages/openwakeword/data`, which does not exist. Downloads are multi-GB and must be an explicit, approved step.

**Disk warning**: the negative-feature file is large (multi-GB). Confirm free space before starting; do not run this on a nearly full disk.

### D4 — Real recordings: evaluation first, optional training mix

The upstream trainer generates positives with Piper TTS. It does **not** ingest `data/wake_samples/` automatically. The current script’s `positive_train_path` is unused.

Decision:

- **v1 (recommended)**: use real recordings as a **held-out evaluation set**. Train on synthetic positives + augmentation. This avoids overfitting to 20–100 clips and keeps the pipeline upstream-compatible.
- **v2 (optional)**: if the synthetic model misses the user’s voice, compute features for the real clips (padded to `total_length`, optionally augmented) and append them to `positive_features_train.npy`. Keep a separate held-out split for evaluation.

Ask the user which mode they want before training.

**Why**: Training on 20–100 clips alone is too little; mixing them without a held-out split gives misleading metrics.

### D5 — Detector integration fixes

`src/l2_speech/wake_word_detector.py`:

```python
def load_model(self) -> None:
    from openwakeword import Model

    kwargs = {"inference_framework": "onnx"}
    if self.feature_models_dir:
        feature_dir = Path(self.feature_models_dir)
        kwargs["melspec_model_path"] = str(feature_dir / "melspectrogram.onnx")
        kwargs["embedding_model_path"] = str(feature_dir / "embedding_model.onnx")

    custom = Path(self.model_path) if self.model_path else None
    fallback = Path(self.fallback_model_path) if self.fallback_model_path else None

    if custom and custom.is_file():
        models = [str(custom)]
    elif fallback and fallback.is_file():
        models = [str(fallback)]
    else:
        logger.error("No wake-word ONNX model found; run scripts/fetch_wake_models.py")
        return

    self._detector = Model(wakeword_models=models, **kwargs)
```

`process_frame`:

```python
audio = np.frombuffer(pcm, dtype=np.int16)
predictions = self._detector.predict(audio)
```

Do **not** convert to float32.

Config:

```yaml
wake_word:
  threshold: 0.5                 # user-selected default
  model_path: "models/hey_casper.onnx"
  fallback_model_path: "models/openwakeword/hey_jarvis_v0.1.onnx"
  feature_models_dir: "models/openwakeword"
  inference_framework: "onnx"
  auto_reload: true
```

**Why**: `model_paths=` is silently ignored; the default TFLite framework fails without `tflite-runtime`; float32 PCM raises in `AudioFeatures`; and feature models must exist before `Model` can run.

### D6 — Feature/fallback model download

Add `scripts/fetch_wake_models.py`:

- calls `openwakeword.utils.download_models(model_names=["hey_jarvis_v0.1"], target_directory="models/openwakeword")`;
- verifies `melspectrogram.onnx`, `embedding_model.onnx`, and `hey_jarvis_v0.1.onnx`;
- prints the paths for `config/settings.yaml`.

Run it once in `.venv-tts` (inference) and, if desired, `.venv-wake` (evaluation). Do **not** download at runtime inside `load_model`.

**Why**: Reproducible, no site-packages mutation, and the app fails with an actionable message instead of a stack trace.

### D7 — Training pipeline stages and smoke run

Stages:

```bash
# 0. one-time setup
.venv-wake/bin/pip install -r vendor/piper-sample-generator/requirements.txt
.venv-wake/bin/pip install onnx
.venv-wake/bin/python scripts/fetch_wake_training_data.py

# 1. smoke run (small, CPU)
.venv-wake/bin/python scripts/train_wake_word.py \
  --samples data/wake_samples \
  --config config/wake_training.yaml \
  --smoke

# 2. full run
.venv-wake/bin/python scripts/train_wake_word.py \
  --samples data/wake_samples \
  --config config/wake_training.yaml
```

`--smoke` overrides `n_samples: 200`, `n_samples_val: 50`, `steps: 1000` to prove the pipeline end-to-end before the multi-hour run.

Training is CPU-only on macOS. Measure the smoke run and extrapolate; do not assume a GPU. Run it while the machine can be busy for a few hours.

**Why**: A smoke run catches config/asset/Piper errors before a long CPU job.

### D8 — Evaluation

Add `scripts/eval_wake_word.py`:

```bash
.venv-wake/bin/python scripts/eval_wake_word.py \
  --model models/hey_casper.onnx \
  --positives data/wake_samples \
  --negatives data/wake_negatives \
  --background data/wake_training/background/long_room.wav \
  --feature-models models/openwakeword
```

Reports:

- per-clip max score for positives and negatives;
- threshold sweep (0.3–0.9): TPR, FPR;
- false activations per hour on the background file;
- inference time per 80 ms frame.

Add `data/wake_negatives/` for similar phrases (“hey capture”, “hey caster”, “hey caspar”, “hey jasper”, “a casper”) and silence. These are evaluation-only.

**Why**: A model that scores well on synthetic clips can still fail in a real room. The user’s recordings are the ground truth.

### D9 — Runtime placement

- **Inference**: `.venv-tts` (Python 3.12, the app runtime) with `openwakeword` + `onnxruntime`; already present.
- **Training**: `.venv-wake` (Python 3.11) with `openwakeword`, `torch`, `torchaudio`, Piper, and training helpers.
- Do not move inference into `.venv-wake`; the web UI runs in `.venv-tts`.

**Why**: Avoids a cross-venv subprocess for every 80 ms frame.

### D7 — Hot swap via config

- `WakeWordDetector` stores `model_path`, `fallback_model_path`, and `feature_models_dir`.
- Add `wake_word.auto_reload: true`: when the custom model file changes, the next inference interval reloads it.
- If reload fails, log a warning and keep the previous in-memory model running.
- If the custom model is missing at startup, load `fallback_model_path` (e.g., `hey_jarvis_v0.1`).
- Provide a status endpoint value for `/health`; disabled by default.

**Why**: After training, the user wants the model live without a process restart; accidental removal should not disable wake-up.

### D10 — Threshold and debounce (user-selected)

- Start at `0.5` (user-selected default).
- `WakeSession` already latches on the first trigger; no debounce needed.
- If false accepts persist, raise to `0.6` and re-evaluate.
- If misses persist, lower and re-evaluate.

**Why**: “Hey Casper” is short and phonetically close to common phrases; threshold tuning is expected.

## 7. Data flow

```
training (offline, .venv-wake)
  config/wake_training.yaml
    -> Piper generates "hey casper" positives + adversarial negatives
    -> RIR/background augmentation
    -> openWakeWord features + ACAV100M negative features
    -> DNN auto_train
    -> models/wake/hey_casper.onnx
    -> copy to models/hey_casper.onnx

inference (.venv-tts)
  browser mic -> /ws user_audio (always-on)
    -> WakeSession (1280-sample frames)
       -> WakeWordDetector.process_frame(int16 PCM)
          -> openWakeWord Model (ONNX, custom path)
          -> score > threshold -> trigger
    -> wake frame -> client starts a normal voice turn
```

## 8. Implementation phases

### Phase 0 — Fix inference path (no training needed)

- [x] Add `scripts/fetch_wake_models.py`; download feature + fallback models to `models/openwakeword/`. (Script added; the download has not been run yet.)
- [x] Fix `WakeWordDetector` (`wakeword_models`, `inference_framework`, int16, fallback).
- [x] Add config keys; keep `model_path: ""` until a custom model exists.
- [x] Update unit tests:
  - custom path → `wakeword_models=[path]`, `inference_framework="onnx"`;
  - missing custom → fallback path;
  - int16 dtype passed to `predict`;
  - no model → no crash.
- [ ] Manual: always-on with `hey jarvis` fallback works; no TFLite errors.
- [x] `make test`, `make lint`.

### Phase 1 — Trainer repair (no long run)

- [x] Add `config/wake_training.yaml` with all required keys.
- [x] Rewrite `build_config`/`main` to load it, resolve paths, validate assets.
- [x] Port the upstream orchestration; stop after ONNX export.
- [x] Fix the output path to `output_dir/model_name.onnx`.
- [x] Update `test_train_wake_word.py`:
  - required keys present;
  - piper path points to `vendor/piper-sample-generator`;
  - RIR/background paths exist in the test fixture;
  - output path is correct.
- [x] `make test`, `make lint`.

Implemented 2026-12-25; `--smoke` overrides (`n_samples=200`, `n_samples_val=50`,
`steps=1000`) are wired for Phase 2. The trainer and smoke run have not been executed
(assets/recordings are still missing; G7–G9 open).

### Phase 2 — Data + smoke run (G7/G8 for data; G9 for the smoke run)

- [ ] Clone Piper sample generator; download voice model.
- [ ] Install `onnx` (and `onnxscript` if required); verify `torch.onnx.export`.
- [ ] Download RIR/background/negative-feature/validation files; verify SHA-256.
- [ ] Record 20–100 clips (user task) + negatives.
- [ ] `--smoke` run; fix pipeline errors.
- [ ] Record disk usage and smoke-run time.

### Phase 3 — Full training + evaluation (G9)

- [ ] Full run; monitor CPU/time.
- [ ] `eval_wake_word.py`; threshold sweep.
- [ ] Tune `threshold` and, if needed, `custom_negative_phrases`.
- [ ] Real-room manual test: 20 true attempts, 20 similar phrases, 10 min background.
- [ ] Record TPR/FPR/latency in `docs/setup-rishi.md`.

### Phase 4 — Activation + docs

- [ ] Set `wake_word.model_path: models/hey_casper.onnx`, `threshold: 0.5`, `auto_reload: true`.
- [ ] Confirm fallback still works when the model is renamed.
- [ ] Update `docs/setup-rishi.md`, `docs/API.md` (if `/health` reports wake status), `CHANGELOG.md`.
- [ ] Add `models/*.onnx`, `data/wake_samples/`, `data/wake_training/`, `data/wake_negatives/`, `vendor/` to `.gitignore` if not already ignored.
- [ ] `.ai-memory`: active task, session log, system state, ADR for ONNX-only training and real-clips-as-evaluation.
- [ ] `make test`, `make lint`; ask before commit.

## 9. Testing strategy

### Unit

- `src/tests/unit/test_train_wake_word.py`
  - config contains every required key;
  - `target_phrase` is `["hey casper"]`;
  - `piper_sample_generator_path` ends with `vendor/piper-sample-generator`;
  - RIR/background paths resolve;
  - `output_dir/model_name.onnx` is the expected path;
  - missing asset → actionable `ValueError`.
- `src/tests/unit/test_wake_word_detector.py`
  - `Model` called with `wakeword_models`, `inference_framework="onnx"`;
  - feature model paths passed;
  - custom model preferred; fallback used when missing;
  - `predict` receives `np.int16`;
  - threshold behavior;
  - `Model` exception → detector stays unloaded, no crash.
- `src/tests/unit/test_wake_session.py` — unchanged; re-run.
- `src/tests/unit/test_webui_frames.py` — unchanged; re-run.

### Integration/manual

- [ ] Always-on with fallback model triggers on “hey jarvis”.
- [ ] Custom model triggers on “hey casper” 20/20.
- [ ] Similar phrases do not trigger 20/20.
- [ ] 10-minute background audio: 0 false activations (target).
- [ ] Rename custom model → fallback works.
- [ ] Remove all models → clear error, no crash.
- [ ] CPU: inference time per frame; no audio glitches.

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Trainer config mismatch | Use the verified 0.6.0 key list; unit test all keys |
| TFLite dependency | ONNX-only pipeline; no TensorFlow/onnx-tf |
| Missing RIR/background/feature data | Explicit fetch script + disk check + checksums |
| Multi-GB downloads | Approval gate; check free space; document sizes |
| Synthetic-only model misses the user | Evaluate on real clips; optional real-clip fine-tune |
| False accepts from TV/similar phrases | Adversarial negatives; threshold tuning; real-room eval |
| False rejects | Lower threshold; add more Piper voices/length scales |
| Piper mispronounces “Casper” | Listen to samples; try alternate Piper voices; add real clips |
| CPU training time | Smoke run first; estimate; run when idle |
| Piper/phonemizer or `onnx` export dependency fails on macOS ARM | Install in `.venv-wake` and smoke-test; fallback to a Linux/Docker trainer or pre-generated clips; do not proceed without a working export |
| openWakeWord API drift | Pin version; unit tests assert call signature |
| Feature models missing | `fetch_wake_models.py`; actionable error |
| Model committed accidentally | `.gitignore`; check `git status` before commit |
| `.venv-tts` (3.12) inference vs `.venv-wake` (3.11) trainer | Inference in `.venv-tts`; training in `.venv-wake`; document |
| License/attribution | openWakeWord Apache-2.0; Piper license; record in `docs/THIRD_PARTY.md` |

## 11. Rollback

- Set `wake_word.model_path: ""` → fallback model.
- Set `fallback_model_path: ""` and `model_path: ""` → always-on logs a clear error and stays idle; normal push-to-talk is unaffected.
- Delete `models/hey_casper.onnx`; no code change.
- Training assets can be deleted independently; they are git-ignored.
- No data migration; the WebSocket protocol is unchanged.

## 12. Acceptance criteria

- [ ] `scripts/train_wake_word.py` runs end-to-end on macOS CPU and exports ONNX without TensorFlow.
- [ ] The config contains every openWakeWord 0.6.0 key.
- [ ] The custom model is loaded via `wakeword_models` + `inference_framework="onnx"`.
- [ ] int16 PCM is passed to `predict`.
- [ ] Custom model triggers 20/20 on real “hey casper” attempts.
- [ ] Similar phrases trigger 0/20; 10-minute background triggers 0 times.
- [ ] Inference is ≤10 ms per 80 ms frame (measured).
- [ ] Fallback works when the custom model is missing.
- [ ] Models/recordings/training data are git-ignored.
- [ ] Tests/lint pass; docs/CHANGELOG/memory updated.
- [ ] User approves the diff and commit.

## 13. Open questions (user decisions)

1. Recordings are for **held-out evaluation only** (user-selected).
2. Approve multi-GB training-data downloads and the disk space they need (G8).
3. Approve a CPU training run that may take hours (G9).
4. Recordings are for held-out evaluation only (user-selected).
5. ACAV100M 2k public feature sample is the standard negative-feature source (user-selected).
6. ONNX-only pipeline: port the orchestration (recommended) or accept the upstream TFLite crash as non-fatal?
7. Hot swap via config is enabled (user-selected).
8. Which Piper voice(s) should be used for synthetic positives?

## 14. End result

“Hey Casper” wakes the assistant locally, offline, in under a second, with a measured false-accept rate and a built-in fallback. Training uses evaluation-first real clips; training itself is synthetic+augmented and reproducible from `config/wake_training.yaml`. The model is a config path, hot-swappable, and the app never depends on TFLite or cloud services.
