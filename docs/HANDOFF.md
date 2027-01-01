# Handoff: read this first

**Updated**: 2027-01-01. Branch `main` (`feature/production-assistant` was merged into it by fast-forward on 2027-01-01). The 2027-01-01 work is committed and pushed, including "Hey Casper", tested live through the Mac's microphone. The old Groq key was stripped from history first; it still works, so revoke it when the console allows. The local branch `backup-before-key-removal` still holds it: never push that branch. The pause fix had its live run on the normal model (5 of 6; all split questions rejoined). The full 48-question Groq score is queued for about 20:09 on 2027-01-01 (`docs/quality/README.md`); a background script of that session runs it. When this page and the code disagree, the code wins.

To resume, say "continue the roadmap". The next step is under [Next steps](#next-steps).

## Goal

A Jarvis-like assistant at no cost, as useful as ChatGPT and as fluent to talk to as its voice chat. Work goes through `docs/plans/07-jarvis-roadmap.md` one item at a time; each is implemented, tested, and run live before it counts as done.

## Status

Casper works end to end on the Mac: talk or type, get a spoken or written reply. It was rated 66/100 early on 2026-12-31, before most of the fixes below, and has not been re-rated.

| Area | State |
|---|---|
| Talking | Works. Reply starts about 1.0–1.8 s after you stop; goal is under 1 s |
| Interrupting | Works, including on open speakers. A very quiet voice only sometimes works. Tested with a synthetic voice, not yet with a person |
| Hearing | 11 of 13 test clips. A 0.9 s pause splits a question; very quiet speech is misheard |
| Conversation | Remembers earlier turns and knows today's date. "Sorry, I meant ..." is mostly understood on the small test model |
| Memory | Store, recall and forget work |
| Research | Works with cited sources; slow (about 35 s). SearXNG must be started by hand |
| Coding | Runs Python in a macOS sandbox with no network. Not yet scored on the normal model |
| Models | Groq (`gpt-oss-120b`), then Google (`gemini-3.1-flash-lite`, 500 a day), then local Ollama. Groq is free for 100 requests a day per model and refills gradually. The user may move off Groq as primary |
| "Hey Casper" | Works from the transcriber's text, tested with the user's 4 recorded takes (`data/wake_samples/`, git-ignored). No trained model |
| Daily features | History, Memory page, timers and reminders with Mac notifications, copy/edit/ask again, research progress and stop, light by time of day, attach PDF or text, morning briefing, menu bar app (`make menubar`). Images in attachments are postponed |
| Email, screen | Not built (roadmap section 3) |
| Docker | Existing image started and passed its health check with the new files mounted. Full rebuild not tested; the container cannot reach Ollama |

**Quality score**: 37 of 48 on `gpt-oss-20b` before the 1.11 fixes; 19 of the 20 text cases re-run after them. The normal model is not scored yet. Details: `docs/quality/README.md`.

**Frontend**: `check.sh` runs no build; after frontend changes run `cd frontend && npx vite build`, or the server serves the old page.

**Known display gap**: replies show Markdown headings and links as raw text.

**Last full checks**: 2027-01-01 17:20: pytest 1135 (unit + integration), 31 frontend and 32 browser tests, ruff, mypy and the frontend build passed.

**Every ability checked live (2027-01-01)** on an isolated copy with Google's model: chat, time, weather, timers, reminders, memory, apps, volume, browser, code, attached file, notes, research. Research can leave a section empty: SearXNG was not running, and the model sometimes omits source numbers. The copy does **not** isolate Apple Notes; fake `NotesService._call` in live runs. Two test notes ("Casper Test that says buy milk", "Casper Test Two") are in the real iCloud Notes, not yet removed.

**Two jobs in one request** (roadmap 2.1) is built: `src/l5_orchestration/chain.py`. Reading runs at once; changes wait for a "yes".

## Done this session

| Commit | What |
|---|---|
| `a7e31dc` | Real interruption, faster speech, real conversation history, provider failover, sandboxed code, 8 GB speech memory leak, Docker startup, tests isolated from real data |
| `ed71ab3` | Speech can interrupt Casper on open speakers (`frontend/src/audio/bargein.ts`) |
| `196e1e0` | `make quality` test set and first results |

Details are in `CHANGELOG.md`.

## Next steps

1. **Wait for the user to say "run it". Do not start it on a timer.** Then run `make quality` on `groq/openai/gpt-oss-120b` (about 48 requests, approved) and the pause check, from a copy holding only the pause fix. Patch: `data/artifacts/pause-fix.patch` against `57e8cd0`. Edit/ask again and research progress with Stop passed in Chrome on Google's model (2027-01-01). Record the score, decide whether Groq or Google goes first.
2. **Record the result.** The work is already committed, at the user's request, before that run. History+Memory and the five features after them share a commit each; split them only if the user asks.
3. Try 2.1 by voice; a very short "yeah" said while Casper is still asking may be taken as a "mm-hmm".
4. Roadmap 1.11 needs two passing runs; the pause case still fails when a word is misheard (roadmap 1.8). Then 1.3 (first word under 1 s) and 1.5 onwards.

## Waiting for the user

- "Run it" for the step above.
- Allow notifications for Casper in System Settings, Notifications. Until then reminders use the old notification, which opens Script Editor when clicked. Then test a click with the menu bar app open and quit.
- Restart Casper from a new terminal to load the new backend.
- Optional: talk over a long story from your usual seat. If Casper ignores you, lower or rethink `MIN_SPEECH_LEVEL` in `bargein.ts`.
- The Obsidian note `Research Threads.md` has a fake "history bicycle" entry written by an old test. Safe to delete.
- Roadmap items marked 🙋 need recordings, installs, keys, permissions or downloads.

## Rules the user set

- **Never read or write `.ai-memory/`**: it uses too many tokens. This overrides `AGENTS.md` section 1.
- **Keep RAM low**: one heavy process at a time, stopped straight after use.
- **Ask before every commit**. No AI credit in commit messages. Leave out `sandbox/artifacts/`, `data/` and `.env`.
- After each item: full tests plus a live run.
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

Live test scripts from this session are kept on this Mac, outside the repo, in `~/.claude/projects/-Users-rishi-Code-Psnl-Projects-casper/live-tests/`: `room.mjs` (real speakers and mic, a `say` voice as the user), `ui3.mjs` (real browser, recorded mic), `live1.py` (interruption), `live2.py` (follow-ups), `live5.py` (spoken latency). They contain paths to a temporary Casper copy that may be gone: recreate it with `src/` and `config/` copied, `models` and `.env` linked, an empty `data/`, and a built `frontend/dist`.

## Known limits

- After an interruption, research, browser or notes work may still finish in the background, and Casper may think you heard slightly more than you did.
- Echo cancellation chops a voice into bursts while Casper talks. Clean recorded audio hides this; only a real speaker-and-mic run shows it.
- `gpt-oss-20b` fails coding requests because Groq rejects its tool call. That is the model, not Casper.
- Not tested: Ollama from inside Docker, the Qwen3 voice, a full Docker rebuild.
