# Handoff: read this first

**Updated**: 2027-01-02, evening. Everything is merged into `main` and passes on GitHub. When this page and the code disagree, the code wins.

To resume, say "continue from the handoff". The next step is under [Start here](#start-here).

## Goal

A Jarvis-like assistant at no cost, as useful as ChatGPT and as fluent to talk to as its voice chat. Work goes through `docs/plans/07-jarvis-roadmap.md` one item at a time; each is implemented, tested, and run live before it counts as done.

## Start here

**1. Ready to post on LinkedIn and Reddit?** The user asked to be told once all of these are true, and not before:

- [x] ruff, mypy, black and the tests pass locally and on GitHub
- [x] README rewritten
- [x] The README's setup steps work on a fresh clone (2027-01-02: same Mac, empty home folder, no caches, Homebrew packages already there; not tried on another Mac)
- [ ] The user has tried "Hey Casper" with their own voice since the 2027-01-02 changes
- [ ] The user has recorded a 60-90 s demo video. **It comes last, when the user says they are ready; do not ask for it before.**

The user will decide later what stays public in the repository.

**2. Mishearing the user's real voice (open since the live test of 2027-01-01).** It wrote "Another space bag", "that's a person" and a sentence nobody said. Known so far:
- From the user's recording (`data/wake_samples/raw/2027-01-02-script.m4a`) the transcriber is almost perfect, so it is not the main cause.
- A browser bug that sped speech up at 44.1 or 24 kHz (Bluetooth headsets) is fixed. It is not shown to be the cause: this Mac's mic runs at 48 kHz. Ask whether a headset was used that day.
- The page was probably in open-mic mode, so nearby sound became a turn.
- Next: a live try by the user. Do not tune on `say` voices. Do not enrol a voice profile yet: the 1 January recording scored 0.44, and a short piece 0.30, against a limit of 0.3.

**3. Smaller open problems**
- "Hey Casper" said over the opening greeting was missed once.
- "What is my X called?" is answered only from stored memory, not from earlier turns of the chat.
- Research sections often open mid-thought ("Additionally, ..."); uncited first sentences may be getting dropped.
- Research on the local model takes about 4 minutes; `deepseek-r1:14b` (9 GB) was not tried.
- One unknown word after "open" or "quit" is still taken as an app, so "open Photoshop" is tried even if it is not installed.
- A reload starts a new chat; the old one is in History.
- Sandboxed code can read files outside the home and project folders (for example `/tmp`). Home, the project, the network and all writes outside its folder are blocked.

**4. Then the roadmap**: 1.3 (start the reply before the turn is confirmed), 1.5 and 1.9 (real-room use), then section 2 from 2.2.

**Never tested**: a live human voice across the room since the changes, the menu bar app in use, real Notes, calendar and app permissions, another Mac, Ollama from inside Docker.

## Status

| Area | State |
|---|---|
| Talking | Works. First word about 1 s after you stop (goal under 1 s). Voice is Qwen3 `Aiden` (user's pick); Kokoro is the fallback |
| "Hey Casper" | Works, also with the question in the same breath. 32 of 32 with four computer voices, no false wakes in 16 tries. Follow-ups need no phrase until 8 s of quiet |
| Interrupting | Works, including on open speakers. "mm-hmm" does not stop it. A very quiet voice only sometimes works |
| Memory | Store, recall, edit and forget work |
| Research | Works with cited sources, 35–50 s online. SearXNG starts and stops by itself; without Docker it uses DuckDuckGo |
| Coding | Runs Python in a macOS sandbox: no network, 2 GB memory, 120 s |
| Settings | Page and `config/settings.local.yaml` (git-ignored). A mistake in the file is ignored and named on the page; if the file mentions Ollama, only local models are used until it is fixed |
| Models | Google `gemini-3.1-flash-lite` (500 free a day), Groq `gpt-oss-120b` (100 a day), then local `qwen3:8b` (slow, weak). Resets about 14:00 IST |
| Daily features | History, Memory page, timers, reminders, morning briefing, PDF/Word/text files, menu bar app |
| Not built | Email, screen reading, images in attachments |
| Memory use | Server 3.6–3.8 GB, peak 4.2 GB, steady over 40 turns; without browser, Docker or Ollama |

**Last full checks (2027-01-02)**: 1219 unit and 49 integration tests, lint, 36 web and 37 browser tests. **Quality**: 43/48 on Google (2027-01-01), 44/48 on `gpt-oss-20b` (2027-01-02). See `docs/quality/README.md`.

**GitHub**: Tests, Code Quality and Docker Build run on every push to `main` and, except Docker Build, on pull requests. Tests has no API keys, so a test that needs one must set a fake. Packages install fresh there: that is how torch 2.16 breaking the voice detector was found (held below 2.14).

**The sandbox's two memory limits**: macOS counts about 415 GB of reserved addresses in every process and refuses a limit below that, so the old cap ended up at 512 GB. `_CAP_MEMORY` in `executor.py` now sets it from inside the script's process, 2 GB above that floor. The parent's monitor separately stops the whole group at 2 GB.

## Waiting for the user

- A live try of "Hey Casper", then the demo video.
- `unset GEMINI_API_KEY` and remove it from the shell profile if it is still there: the old key overrides `.env` and fails with 401. Until then start with `env -u GEMINI_API_KEY make run`.
- History cleanup (including the fake entry in `Research Threads.md`): at the very end, after all development and testing.
- Two test notes ("Casper Test that says buy milk", "Casper Test Two") are in the real Notes; the user is keeping them.
- Roadmap items marked 🙋 need recordings, installs, keys, permissions or downloads.

## Rules the user set

- **Never read or write `.ai-memory/`**: it uses too many tokens. This overrides `AGENTS.md` section 1.
- **Keep RAM low**: one heavy process at a time, stopped straight after use.
- **Ask before every commit**. No AI credit in commit messages. Leave out `sandbox/artifacts/`, `data/` and `.env`.
- **This Mac's safety comes first.** Never loosen a memory, time or file limit to make a test pass; find out why it fails.
- After each item: full tests plus a live run.
- **Before any download or install**: check device fit and memory alongside the whole Casper suite, then ask (`AGENTS.md` section 2).
- Live runs use an isolated copy, never the real vault or databases. `scripts/quality.py` does this by itself. Copy `src/` rather than linking it, because paths resolve back to the real repo.
- Do not use up the normal model's daily requests: test with `--provider groq --model openai/gpt-oss-20b`.

## Commands

```bash
make run                 # start Casper, http://localhost:8000
make stop
make menubar             # build the menu bar app
make quality             # full score, about 9 min
make quality ARGS="--only follow_up,style --provider groq --model openai/gpt-oss-20b"
make lint
.venv-tts/bin/pytest src/tests/unit -c src/tests/pytest.ini -q -p no:cacheprovider
.venv-tts/bin/pytest src/tests/integration -c src/tests/pytest.ini -q -p no:cacheprovider
GEMINI_API_KEY= GROQ_API_KEY= .venv-tts/bin/pytest src/tests/unit -c src/tests/pytest.ini -q -p no:cacheprovider   # as on GitHub: run before pushing
cd frontend && npm test && npx tsc -b && npx vite build && npx playwright test --workers=1
```

**Live test scripts** are on this Mac, outside the repo, in `~/.claude/projects/-Users-rishi-Code-Psnl-Projects-casper/live-tests/`. The newest are in `2027-01-02/`; copy that folder somewhere temporary, run `mkdir live` in it, and use `.venv-tts/bin/python`:
- `features.py <section>`: an isolated copy of Casper with a stand-in `osascript`; its sections cover every feature. It uses Google: set `PACE=7`.
- `known.py` (wake word in one breath, broken settings files), `wakerate.py` (wake rate by voice; run `known.py` first), `escape.py` and `cap2.py` (sandbox), `abuse.py` (hostile requests), `soak.py` (memory), `ui2.mjs` (the real page).
- `fresh.sh <folder>` then `freshrun.py`: the README's setup on a fresh clone. Downloads about 3 GB; ask first.
- `snap.sh`: checksums of the real notes and databases. Run it before and after live tests and compare.

A faked `osascript` is what keeps live runs out of the real Notes, apps and volume.

## Backups on this Mac

- `~/Code/Psnl-Projects/casper-history-backup.bundle`: the full 145-commit history from before it was cut. Restore with `git clone <bundle> -b main`.
- `~/Code/Psnl-Projects/casper-vault-copy-2027-01-02-after-tests`: the notes as a faulty test left them that day. The test entries were then removed with the user's yes; one old research thread may have been pushed out.

## Known limits

- After an interruption, research, browser or notes work may still finish in the background, and Casper may think you heard slightly more than you did.
- Echo cancellation chops a voice into bursts while Casper talks. Clean recorded audio hides this; only a real speaker-and-mic run shows it.
- `gpt-oss-20b` fails coding requests now and then, because Groq rejects its tool call. That is the model, not Casper.
- After frontend changes run `npx vite build` in `frontend/`, or the server serves the old page.
- Unit tests write their log lines into the real `sandbox/logs/casper.log`; filter by time when reading it.
