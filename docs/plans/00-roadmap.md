# Casper Feature Roadmap — Next Five Features

**Date**: 2026-11-20
**Status**: Proposed — planning only. No installs, downloads, OS changes, or code changes are approved by this document.
**Scope**: five feature plans, ordered easiest quick win → most complex.

These files are implementation-ready design plans, not commitments. Every plan follows the same structure: problem, goals/non-goals, current state, requirements, decisions, phases, tests, rollout/rollback, acceptance criteria, risks, and open questions. Read the plan for a feature before starting it.

---

## 1. Execution order (easiest → most complex)

| # | Feature | Plan file | Complexity | Effort | Risk | Primary blocker |
|---|---|---|---|---|---|---|
| 1 | Apple Notes integration | `01-apple-notes.md` | S | 0.5–1 day | Medium | macOS Automation (TCC) permission; write scope |
| 2 | Qwen3-TTS 0.6B upgrade | `02-qwen3-tts.md` | M | 1–2 days | Medium | `mlx-audio` install + ~2 GB model download |
| 3 | SmartTurn endpointing | `03-smartturn-endpointing.md` | M | 1–2 days | Medium | ONNX model + live voice-loop change |
| 4 | Custom “hey casper” wake word | `04-hey-casper-wake-word.md` | L | 3–5 days + recordings | High | Trainer repaired; recordings; training/eval |
| 5 | Restricted macOS terminal | `05-restricted-terminal.md` | XL | 4–6 days | High | Separate OS user, sudoers, root-owned wrapper, Seatbelt |

**Status note (2026-12-25):** 01 Notes is implemented and committed (`4ae7347`, G1/G2 approved); 02 is implemented except the G5 listening verdict (`audio.tts_provider` still `kokoro`); 03 SmartTurn is shipped (threshold calibrated to 0.7); 04 wake word has Phases 0–1 (ONNX inference + fallback fetch, trainer repair) done, Phases 2–4 pending G7–G9; 05 terminal is not started (G10–G12 open); 06 is complete.

**Why this order**

1. **Notes** is the only feature that adds no dependency and no model. It is a contained agent + AppleScript/JXA addition. Do it first to bank a quick win.
2. **Qwen3-TTS** is a backend swap behind an existing `TTSEngine` contract. The install/model download is the only real gate; Kokoro stays as fallback.
3. **SmartTurn** changes the live endpointing path, but has a deterministic fallback and a small model. It is lower risk than repairing a training pipeline.
4. **Wake word** looks like “record clips and run a script,” but the current trainer config is incompatible with openWakeWord 0.6.0 and `piper-sample-generator` is missing. Treat it as a training-pipeline repair plus a data/evaluation task, not a one-command job.
5. **Restricted terminal** touches OS accounts, sudoers, a root-owned wrapper, Seatbelt, audit logging, and the supervisor tool surface. It is last because a mistake can affect the whole Mac.

If the user records wake-word clips in parallel, feature 4 can start earlier; it is not technically dependent on 1–3.

---

## 2. Dependency graph

```
01 Notes ──────────────── independent (no new deps)
02 Qwen3-TTS ──────────── independent (mlx-audio + model download)
03 SmartTurn ──────────── independent (ONNX model; audio path)
04 Wake word ──────────── recordings + trainer repair + piper/data downloads
05 Terminal ───────────── OS user + sudoers + wrapper + Seatbelt (highest risk)
```

Shared surfaces:

- **Config**: every feature is configured in `config/settings.yaml`; no hardcoded model names, paths, thresholds, or user names in source.
- **Supervisor tools**: Notes and Terminal add tools to `src/l5_orchestration/supervisor_agent.py` (`TOOL_TO_NODE`, `SUPERVISOR_TOOLS`, keyword map).
- **Voice loop**: Qwen3-TTS, SmartTurn, and wake word all touch audio timing; measure stage latency after each change.
- **Docs**: each feature updates `docs/API.md`, `docs/setup-rishi.md`, and `CHANGELOG.md`; new operational docs where noted.
- **Memory**: each completed step updates `.ai-memory/active_task.md`, appends `.ai-memory/session_log.md`, ticks `.ai-memory/system_state.md`, and adds an ADR for significant decisions.

---

## 3. Approval gates (do not cross without explicit user approval)

| Gate | Feature | What it allows | Why it needs approval |
|---|---|---|---|
| G1 | Notes | macOS Automation permission for the terminal/app to control Notes | TCC prompt; grants control of personal notes |
| G2 | Notes | Enabling write/create/append | Can create or modify personal data |
| G3 | Qwen3-TTS | `pip install mlx-audio` in `.venv-tts` | Package install may upgrade `mlx`/`transformers`/`numpy` |
| G4 | Qwen3-TTS | Download ~1.97 GB model | Disk/network; Hugging Face cache |
| G5 | Qwen3-TTS | Switching default provider to `qwen3` | Changes live voice quality/latency |
| G6 | SmartTurn | Download ~8 MB ONNX model | Model download; new runtime path |
| G7 | Wake word | Recording 20–100 WAV clips | Personal voice data; microphone permission |
| G8 | Wake word | Install `piper-sample-generator` + training data | Disk/network; multi-GB datasets |
| G9 | Wake word | Running training + activating the model | CPU/time; writes model files; changes the live wake phrase |
| G10 | Terminal | Create the `casper-sandbox` user (`dscl`) | Creates a macOS account; requires sudo |
| G11 | Terminal | Installing root-owned wrapper + sudoers entry | Privilege boundary; security-sensitive |
| G12 | Terminal | Enabling `terminal.enabled: true` | Allows command execution on the Mac |

---

## 4. Shared definition of done

A feature is done only when all of these are true:

- [ ] Behavior is config-driven and documented in `config/settings.yaml` comments.
- [ ] Unit tests cover the new logic and failure paths; relevant integration/E2E tests pass.
- [ ] `make test` passes.
- [ ] `make lint` passes (`ruff` + `mypy`).
- [ ] Live/manual verification completed and recorded in `docs/setup-rishi.md`.
- [ ] `docs/API.md` updated if the WebSocket/HTTP contract changes.
- [ ] `CHANGELOG.md` updated.
- [ ] `.ai-memory/active_task.md`, `session_log.md`, `system_state.md` updated.
- [ ] ADR written for any significant architecture/security decision.
- [ ] Rollback path verified or explicitly documented.
- [ ] No secrets, personal data, model weights, or generated audio committed.
- [ ] User approved the final diff and commit (commits are never automatic).

---

## 5. Cross-cutting conventions

- **No assumptions**: if a choice is not settled in the plan, stop and ask. The “Open questions” section of each plan is the decision queue.
- **Minimal diffs**: do not refactor unrelated code while implementing a feature.
- **Config stays in `config/`**: models, voices, thresholds, paths, user names, allowlists, and prompts live in YAML/JSON, not source.
- **Sandbox rule**: generated code runs only under `sandbox/`; the terminal feature must not let generated code write to `src/`.
- **Privacy**: Notes content, recorded wake clips, and terminal output are personal data. Do not log full content by default; never commit it.
- **Security**: no new root path unless the plan explicitly requires it and the user approves. Prefer dropping to an unprivileged user over running as root.
- **Measure, don’t assume**: Qwen3-TTS and SmartTurn both change latency; capture first-audio, end-of-turn, and memory numbers before/after.

---

## 6. Plan file index

| File | Contents |
|---|---|
| `01-apple-notes.md` | Safe Notes read/search/create/append via JXA; TCC; write opt-in |
| `02-qwen3-tts.md` | Qwen3-TTS 0.6B CustomVoice backend, Kokoro fallback, voice/latency plan |
| `03-smartturn-endpointing.md` | SmartTurn v3.2 ONNX, turn-audio buffer, fallback endpointing |
| `04-hey-casper-wake-word.md` | Trainer repair, piper/data setup, recordings, evaluation, model integration |
| `05-restricted-terminal.md` | Separate macOS user, root-owned wrapper, sudoers, Seatbelt, audit, allowlist |
| `06-conversation-audit-fixes.md` | Live-conversation audit: store confirmation, research title resolution, silent stream failures, follow-up cues (complete) |

---

## 6b. In-flight work outside the five features

`06-conversation-audit-fixes.md` tracks the fixes found by a real 23-turn conversation against the live stack (2026-11-29). It ran *before* features 03–05 because two of its findings (a false store confirmation, silent empty replies) make the assistant look unreliable, and its scope is a handful of small, test-backed changes rather than a new feature. All its items are complete.

---

## 7. Decisions the user still owns

These are intentionally not decided by the plans; each plan recommends an option.

1. **Notes**: default account/folder (`iCloud` / `Notes`), whether Casper writes into a dedicated `Casper` folder, and whether create/append are enabled immediately or after a read-only phase.
2. **Qwen3-TTS**: default English voice (`Ryan` vs `Aiden`), 8-bit vs 6-bit model, and whether `qwen3` becomes the default before or after an A/B listening test.
3. **SmartTurn**: run inference in the main app venv (recommended, vendored features) vs a subprocess in `.venv-wake`; threshold and maximum wait.
4. **Wake word**: synthetic-only training vs real-clip injection; target false-accept rate; how many recordings the user will provide.
5. **Terminal**: OS user name, workspace path, command allowlist, network policy, whether write/destructive commands are ever allowed, and whether a VM/container is preferred over a separate user.

---

## 8. Suggested working cadence

For each feature:

1. Read its plan end-to-end; resolve open questions with the user.
2. Get approval for the feature’s gates (section 3).
3. Implement in the phases listed in the plan; run `make test`/`make lint` after each phase.
4. Do the live/manual checks; record results.
5. Update docs + memory; ask before committing.
6. Move to the next feature only when the current one’s acceptance criteria are met or the user explicitly parks it.
