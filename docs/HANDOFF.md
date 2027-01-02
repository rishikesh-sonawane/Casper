# Handoff: read this first

**Updated**: 2027-01-01, 21:45. The only branch is `main`, pushed to GitHub on 2027-01-02 (push only when asked). Its history was cut to 4 commits at the user's request; the full 145-commit history and an old stash are in `~/Code/Psnl-Projects/casper-history-backup.bundle` (on this Mac only). Restore with `git clone <bundle> -b main`. Commit hashes written in older docs no longer exist in the repository. The old Groq key in the old history has been revoked. When this page and the code disagree, the code wins.

To resume, say "continue the roadmap". The next step is under [Next steps](#next-steps).

## Goal

A Jarvis-like assistant at no cost, as useful as ChatGPT and as fluent to talk to as its voice chat. Work goes through `docs/plans/07-jarvis-roadmap.md` one item at a time; each is implemented, tested, and run live before it counts as done.

## Status

Casper works end to end on the Mac: talk or type, get a spoken or written reply. It was rated 66/100 early on 2026-12-31, before most of the fixes below, and has not been re-rated.

| Area | State |
|---|---|
| Talking | Works. First word about 0.9–1.3 s after you stop (goal under 1 s). Voice is Qwen3 `Aiden` (user's pick); Kokoro is the fallback |
| Interrupting | Works, including on open speakers. "mm-hmm" and "uh huh" do not stop it; "yes" over "shall I?" counts (logic tested, not by voice). A very quiet voice only sometimes works |
| Hearing | Quality voice cases 13/13 with computer voices, but **the user's real voice is often misheard** (open, see Next steps) |
| Conversation | Remembers earlier turns and knows today's date. "Sorry, I meant ..." is mostly understood on the small test model |
| Memory | Store, recall and forget work |
| Research | Works with cited sources; 35–50 s on an online model, nearly 4 min on the local one. SearXNG starts and stops by itself |
| Coding | Runs Python in a macOS sandbox with no network. Not yet scored on the normal model |
| Models | Google (`gemini-3.1-flash-lite`, 500 free a day), then Groq (`gpt-oss-120b`, 100 a day), then local Ollama (`qwen3:8b`: 12–27 s replies, weak). The user wants whichever scores better first: compare once the Groq score exists |
| "Hey Casper" | Works (`wake_word.engine: words`, no trained model). Woke twice live through the Mac's speakers and microphone, and from the user's recordings (`data/wake_samples/`, git-ignored). Not yet tried with the user speaking live or across the room. The question must be said after the chime, and follow-ups need no phrase until 8 s of quiet (roadmap 1.6, run live) |
| Daily features | History, Memory page, timers and reminders with Mac notifications, copy/edit/ask again, research progress and stop, light by time of day, attach PDF or text, morning briefing, menu bar app (`make menubar`). Images in attachments are postponed |
| Email, screen | Not built (roadmap section 3) |
| Docker | Existing image started and passed its health check with the new files mounted. Full rebuild not tested; the container cannot reach Ollama |

**Quality score** (Google): 43/48 at 20:43, before the voice-case fix (13/13 since). Details: `docs/quality/README.md`.

**Frontend**: `check.sh` runs no build; after frontend changes run `cd frontend && npx vite build`, or the server serves the old page.

**Last full checks**: 2027-01-01: 21:36 pytest (unit + integration), ruff and mypy passed on the latest code; 31 frontend tests, the build and 35 browser tests passed at 20:46 (no frontend change since).

**GitHub checks** (run on every push to `main`): on 2027-01-02 ruff passed and Code Quality failed at mypy, because CI installs no project dependencies. The fix pins ruff, mypy and black in the workflow and relaxes four mypy checks there only (`make lint` stays strict). Code Quality passed on `24a524f`. The exit crash (code 134) was onnxruntime's telemetry uploader; telemetry is now off in `src/__init__.py` (10 of 10 clean runs). Docker Build passes. The web page jobs pass. **The Tests workflow is off again.** It was turned on and failed 3 of 1166 on the pushed `32c8c6c`: a test needed a real Google key, torch 2.16 breaks Silero VAD, and `test_memory_bomb_is_stopped` got a non-zero exit with no message (cause unknown; the test now prints the exit code). The first two are fixed locally and not yet run on GitHub. The memory test does not fail on this Mac (macOS 26.6.2; the runner had 26.7.3). To prove a fix: push a branch, enable the workflow, then open a pull request (a disabled workflow does not run on one); merge if green, otherwise disable it again and read the printed exit code.

**Open from the 2027-01-02 testing**:
- A broken `config/settings.local.yaml` stops Casper starting (bad YAML, or a plain string); a wrong type such as `ui: 5` makes `/settings` answer 500.
- "close the deal" and "quit smoking tips" are routed to Mac control.
- Sandboxed code can read files outside the home and project folders (for example `/tmp`); home, the project, network and writes are blocked.
- A reload starts a new chat; the old one is in History.

**Memory use**: the server alone is 3.7 GB, peak 4.2 GB (`footprint -p`, Qwen3 loaded), without browser, Docker or Ollama.

**Every ability checked live (2027-01-01)** on an isolated copy with Google's model: chat, time, weather, timers, reminders, memory, apps, volume, browser, code, attached file, notes, research. Research can leave a section empty: SearXNG was not running, and the model sometimes omits source numbers. The copy does **not** isolate Apple Notes; fake `NotesService._call` in live runs. Two test notes ("Casper Test that says buy milk", "Casper Test Two") are in the real iCloud Notes; the user is keeping them.

**Two jobs in one request** (roadmap 2.1) is built: `src/l5_orchestration/chain.py`. Reading runs at once; changes wait for a "yes".

## Done on 2027-01-01

Untrusted text from web pages and notes is ignored; live weather; two jobs in one request (`src/l5_orchestration/chain.py`, changes wait for a "yes"); only one open page speaks a reminder; "yes"/"uh huh" over a reply; "Hey Casper". Details are in `CHANGELOG.md` and the roadmap.

## LinkedIn and Reddit posts: this is done when

The user asked to be told to post once all of these are true, and not before.

- [x] ruff, mypy, black and the unit tests pass locally (2027-01-02)
- [x] README rewritten (2027-01-02)
- [x] Committed and pushed (2027-01-02, `89963d1`); the user will filter what stays public later
- [x] Code Quality passes on GitHub (2027-01-02, `24a524f`)
- [ ] The README's setup steps work on a fresh clone
- [ ] The user has recorded a 60-90 s demo video

## Next steps

**Full live test (2027-01-02 afternoon, isolated copy, stand-in `osascript`)**: quality 44/48 on `gpt-oss-20b`; every feature driven on Google; the real page driven in Chrome with the user's recording as the microphone. Still open:
- "Hey Casper, <question>" in one breath loses the question (wait for the chime). The README says "Say Hey Casper, ask".
- "Hey Casper" said over the opening greeting was missed once.
- "What is my X called?" is answered only from stored memory, not from earlier turns of the chat.
- Groq `gpt-oss-20b` failed the one coding case ("Tool choice is none, but model called a tool").
- Research sections often open mid-thought ("Additionally, the mission…"); uncited first sentences may be getting dropped.
- Local research would load `deepseek-r1:14b` (9 GB); not tried.
- Not tested: live human voice, distance, real speakers, menu bar app, real Notes, calendar and app permissions.

**Recording (2027-01-02 14:15, `data/wake_samples/raw/2027-01-02-script.m4a`)**: Moonshine transcribed it almost perfectly from the file, no words invented in silence, so the transcriber is not the main cause. A real browser downsampling bug is fixed (speech sped up at 44.1 or 24 kHz, e.g. Bluetooth headsets); it is NOT shown to be the cause, since this Mac's mic runs at 48 kHz. Ask whether a headset was used on 2027-01-01, and retest live. Commands about 2 s apart were merged into one turn (Smart Turn waits 3 s). A voice profile from today scored 0.80-0.82 on unseen lines, computer voices 0.19 or less, but the 1 January recording scored 0.44 and a short piece of it 0.30 (limit 0.3): do not enrol until tried through the browser mic.

**Google check (2027-01-02 afternoon)**: "keep me posted" no longer promises to watch; research returned cited sections; with "sir" set, 3 of 3 chat replies used it.

**Order (user, 2027-01-02)**: the voice recording comes last, when the user says they are ready. Do not ask for it before then. Personal choices now live in `config/settings.local.yaml` (git-ignored). The Settings page is built and committed. The test entries in the vault were removed on 2027-01-02.

**Incident (2027-01-02 13:43)**: a new test fixture undid storage isolation for two test runs, which wrote test entries into the real vault. Fixed and verified by checksums. A copy of the vault as the tests left it is in `~/Code/Psnl-Projects/casper-vault-copy-2027-01-02-after-tests`. Removed on the user's yes: two "My cat is Miso." lines in `Casper Memory.md`, `Family.md` (created by the test), their entries in `data/.obsidian_vault.fact-notes.json`, and a "history bicycle" research thread, which may have pushed one old thread out (limit 6). The two canvases hold no test entries. No sign of a lost note was found, but it is not ruled out: Obsidian's File recovery can still be checked.

**Start here (2027-01-02):** the user ran a live voice test at 21:13–21:26 and wants it improved. Reminders, false promises and the research topic are fixed (`140ee29`). Still open, in order:

1. **Mishearing** ("Another space bag", "that's a person", and "He's got plans for the spirit of God" that the user never said). Audio is not saved, so the cause is unknown; no "Wake phrase heard" in the log suggests the mic was in open mode, so nearby sound became a turn. Do **not** tune on `say` voices. Once the user's recording exists: compare Moonshine (with the 0.8 s tail) and Whisper base on it, and show the numbers before changing anything (Whisper's role was the user's choice: only when nothing is heard). Enrol the voice from the same recording, then offer to drop open-mic turns that are clearly not the user.
2. **Confirm the fixes with a model**: repeat the transcript's research and "keep me posted" requests once Google has quota (about 14:00 IST).
3. **Smaller things seen in that test**: every reply said "sir" and ended in a question (2027-01-02: not reproduced on Groq `gpt-oss-20b`, 1 and 2 of 12 replies, so the prompt is unchanged; check it on the model that showed it); research on the local model takes 4 minutes (a quick path when only Ollama is left would help).

Then the roadmap: 1.3 (speculative reply start is the untried idea), 1.5 (real-room try), 1.9 (a day of real use, across the room), then section 2 starting at 2.2. Section 1's other rows and 5.1 are done.

**Quota**: Google's 500 a day ran out on 2027-01-01, mostly from test runs. Check before running `make quality` or LLM live tests; on Ollama the scores mislead.

A Groq full-score job from an earlier session waits for requests (about 2027-01-02 morning) and will use about half of that day's Groq allowance. The user was asked whether to cancel it and has not answered. It scores an old copy with the old prompt, so compare it with Google's 40/48 of 16:10 (a gap of about 3 is chance).

## Waiting for the user

- Record about a minute of natural speech, including "another space fact", "surprise me" and "remind me to drink water at 9:21 p.m.". Then `.venv-tts/bin/python scripts/enroll_voice.py <file>` (needs 15 s of speech; voice matching is off until then).
- `unset GEMINI_API_KEY` and remove it from the shell profile: the old key overrides `.env` and fails with 401. Casper was started with `env -u GEMINI_API_KEY make run` and was left running.
- History cleanup (including the fake entry in `Research Threads.md`): at the very end, after all development and testing.
- Roadmap items marked 🙋 need recordings, installs, keys, permissions or downloads.

## Rules the user set

- **Never read or write `.ai-memory/`**: it uses too many tokens. This overrides `AGENTS.md` section 1.
- **Keep RAM low**: one heavy process at a time, stopped straight after use.
- **Ask before every commit**. No AI credit in commit messages. Leave out `sandbox/artifacts/`, `data/` and `.env`.
- After each item: full tests plus a live run.
- **Before any download or install**: check device fit and memory alongside the whole Casper suite, then ask (`AGENTS.md` section 2).
- Live runs use an isolated copy, never the real vault or databases. `scripts/quality.py` does this by itself. Copy `src/` rather than linking it, because paths resolve back to the real repo.
- Do not use up the normal model's daily requests: test with `--provider groq --model openai/gpt-oss-20b`.

## Commands

```bash
make run                 # start Casper, http://localhost:8000
make stop
make quality             # full score, about 9 min
make quality ARGS="--only follow_up,style --provider groq --model openai/gpt-oss-20b"
make lint
.venv-tts/bin/pytest src/tests/unit -c src/tests/pytest.ini -q -p no:cacheprovider
.venv-tts/bin/pytest src/tests/integration -c src/tests/pytest.ini -q -p no:cacheprovider
cd frontend && npm test && npx tsc -b && npx vite build && npx playwright test --workers=1
```

Live test scripts from 2027-01-01 (later session): `serve.py <folder>` (isolated copy without the stale key; `serve_failover.py` for Google→Groq), `say.py <port> "..."`, `mic2.py` + `run2.mjs <port> <wav>` (interruption by another voice), `tail.py` (transcriber), `spk2.py` (voice match). `hello.py` and `remind.py` talk to the **running** Casper and write to real history. Older scripts from an earlier session are kept on this Mac, outside the repo, in `~/.claude/projects/-Users-rishi-Code-Psnl-Projects-casper/live-tests/`: `room.mjs` (real speakers and mic, a `say` voice as the user), `ui3.mjs` (real browser, recorded mic), `live1.py` (interruption), `live2.py` (follow-ups), `live5.py` (spoken latency). They contain paths to a temporary Casper copy that may be gone: recreate it with `src/` and `config/` copied, `models` and `.env` linked, an empty `data/`, and a built `frontend/dist`.

## Known limits

- After an interruption, research, browser or notes work may still finish in the background, and Casper may think you heard slightly more than you did.
- Echo cancellation chops a voice into bursts while Casper talks. Clean recorded audio hides this; only a real speaker-and-mic run shows it.
- `gpt-oss-20b` fails coding requests because Groq rejects its tool call. That is the model, not Casper.
- Not tested: Ollama from inside Docker, a full Docker rebuild.
- Unit tests write their log lines into the real `sandbox/logs/casper.log`; filter by time or skip temp paths when reading it.
