# Casper Known Limitations

**Purpose**: the live list of things Casper does not do, or does only partly, that
are *not* bugs in flight. Each item says what the limit is, what it costs in
practice, and what closing it would take. When an item is fixed, delete it here
and record the fix in `CHANGELOG.md` and the relevant plan.

**Last reviewed**: 2026-12-06, after the session and research-length fixes
(L1, L3, L4, L5 closed — identifiers are stable, so gaps in the numbering mean
fixed, not missing).

**Rule**: revisit this file before starting a feature that touches the affected
area, and before claiming in docs or demos that Casper "handles" it.

See also `docs/DEFERRED_ISSUES.md` — that file tracks deferred code debt from the
design docs (packaging, coverage, LLD mismatches); this one tracks behaviour.

---

## L2 — "Casper" can be misheard as "guys" by STT

**Since 2027-01-01** "Hey Casper" wakes from the transcriber's text (`wake_word.phrases`), so a
misheard name means no wake. The question said in the same breath is not answered, and after waking
the page listens until the wake button is switched off.

**Status**: Blocked on recordings · **Area**: L2 speech, wake word

**What**: Moonshine transcribes the assistant's own name unreliably
("Casper" → "guys"). Nothing downstream can recover a phrase it never received.

**Impact**: The wake phrase is unreliable for people who don't enunciate; the
name also leaks into transcripts of commands that mention Casper by name.

**Closing it**: the custom "hey casper" wake-word model
(`docs/plans/04-hey-casper-wake-word.md`). That needs 20–100 recordings in
`data/wake_samples/` (currently empty), plus the trainer repair and a training
run. A cheap interim is phonetic fuzzy-matching of the name in the router — not
done, because it can misfire on "guys"/"guests" in normal speech.

---

## L6 — Notes delete and content policy

**Status**: By design · **Area**: L6 Apple Notes

**What**: Deletion is refused outright, and notes are read back through a
summariser with secret redaction rather than returned verbatim.

**Impact**: Casper cannot remove or move a note, and cannot show exact note text
when asked; it summarises instead.

**Closing it**: an explicit confirm-then-delete flow (destructive, needs
approval and an undo story). Deliberately out of scope for voice control.

---

## L7 — Qwen3-TTS is installed but not the default voice

**Status**: Parked by the user (2026-12-06); gate G5 still open · **Area**: L2 TTS

**What**: Both backends work behind the `TTSEngine` facade and `/voices` lists
Qwen3 speakers, but `audio.tts_provider` is still `kokoro` (`bm_lewis`).

**Impact**: Voice quality stays at Kokoro's ceiling; the Qwen3 voices available
in `audio.qwen3.voices` are unused in the live loop.

**Closing it**: listen to `/tmp/casper-tts-kokoro.wav` vs
`/tmp/casper-tts-qwen3-ryan.wav`, then set `audio.tts_provider: qwen3` and keep
`tts_fallback_provider: kokoro`. One config line plus a restart.

---

## L8 — Audit notes stay in the vault by design

**Status**: By design · **Area**: environment

Audit runs leave their daily log and week/month rollup notes in the vault
(`2026-12-04.md` and rollups are real memory, not test data). Test *facts* are
always removed; the notes are kept. Nothing to fix.

The other half of this item — 5.6 GB of stale `.incomplete` Hugging Face blobs
(abandoned OmniVoice and Qwen3 downloads) — was deleted on 2026-12-06 with the
user's approval; the cache went from 9.1 GB to 3.5 GB and no snapshot link was
broken.

---

## L9 — End-of-turn tuning is still on synthetic clips

**Status**: Parked by the user (2026-12-06); calibration still pending · **Area**: voice

Smart Turn v3.2 (`turn_detector.provider: smart_turn`) is live and measured on
recorded `say` clips (complete question 922 → 377 ms, "Hey Casper" 1942 →
318 ms, trailing-off held to 3364 ms), but `threshold: 0.5` has not been
calibrated on the user's own mic and speaking style. If it cuts you off, raise
`threshold`; if it dawdles, lower `vad_stop_ms` / `max_wait_ms`. Costs one
config edit plus a restart, and `provider: heuristic` restores the old 960 ms
rule exactly. The model file must also be fetched once per checkout
(`scripts/fetch_smart_turn_model.py`, git-ignored).

---

## Deferred features (not limitations)

These are planned work, tracked in `docs/plans/` rather than here: the
"hey casper" wake word (`04`), the restricted macOS terminal (`05`),
stage-latency instrumentation, browser/Mac-control hardening, and the VRM
avatar (blocked on a licensed `.vrm`). SmartTurn endpointing (`03`) is
implemented as of 2026-12-04 (plan §17, ADR-031).
