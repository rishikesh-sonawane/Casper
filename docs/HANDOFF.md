# Handoff: read this first

**Updated**: 2027-01-01, 19:25. The only branch is `main`, level with GitHub. Its history was cut to 4 commits at the user's request; the full 145-commit history and an old stash are in `~/Code/Psnl-Projects/casper-history-backup.bundle` (on this Mac only). Restore with `git clone <bundle> -b main`. Commit hashes written in older docs no longer exist in the repository. The old Groq key in the old history has been revoked. When this page and the code disagree, the code wins.

To resume, say "continue the roadmap". The next step is under [Next steps](#next-steps).

## Goal

A Jarvis-like assistant at no cost, as useful as ChatGPT and as fluent to talk to as its voice chat. Work goes through `docs/plans/07-jarvis-roadmap.md` one item at a time; each is implemented, tested, and run live before it counts as done.

## Status

Casper works end to end on the Mac: talk or type, get a spoken or written reply. It was rated 66/100 early on 2026-12-31, before most of the fixes below, and has not been re-rated.

| Area | State |
|---|---|
| Talking | Works. Reply starts about 1.0–1.8 s after you stop; goal is under 1 s |
| Interrupting | Works, including on open speakers. "mm-hmm" and "uh huh" do not stop it; "yes" over "shall I?" counts (logic tested, not by voice). A very quiet voice only sometimes works |
| Hearing | 11 of 13 test clips. A 0.9 s pause splits a question; very quiet speech is misheard |
| Conversation | Remembers earlier turns and knows today's date. "Sorry, I meant ..." is mostly understood on the small test model |
| Memory | Store, recall and forget work |
| Research | Works with cited sources; slow (about 35 s). SearXNG starts by itself when Docker is running |
| Coding | Runs Python in a macOS sandbox with no network. Not yet scored on the normal model |
| Models | Google (`gemini-3.1-flash-lite`, 500 free a day), then Groq (`gpt-oss-120b`, 100 a day), then local Ollama. A provider out of requests or with a bad key is skipped. The user wants whichever scores better first: compare once the Groq score exists |
| "Hey Casper" | Works (`wake_word.engine: words`, no trained model). Woke twice live through the Mac's speakers and microphone, and from the user's recordings (`data/wake_samples/`, git-ignored). Not yet tried with the user speaking live or across the room. The question must be said after the chime, and follow-ups need no phrase until 8 s of quiet (roadmap 1.6, run live) |
| Daily features | History, Memory page, timers and reminders with Mac notifications, copy/edit/ask again, research progress and stop, light by time of day, attach PDF or text, morning briefing, menu bar app (`make menubar`). Images in attachments are postponed |
| Email, screen | Not built (roadmap section 3) |
| Docker | Existing image started and passed its health check with the new files mounted. Full rebuild not tested; the container cannot reach Ollama |

**Quality score**: 37 of 48 on `gpt-oss-20b` before the 1.11 fixes; 19 of the 20 text cases re-run after them. The normal model is not scored yet. Details: `docs/quality/README.md`.

**Frontend**: `check.sh` runs no build; after frontend changes run `cd frontend && npx vite build`, or the server serves the old page.

**Known display gap**: replies show Markdown headings and links as raw text.

**Last full checks**: 2027-01-01: pytest 1152 (unit + integration), ruff (0.16.3) and mypy passed. 31 frontend tests, the build and all 34 browser tests passed (the mic-frames test in `brain.spec.ts` failed earlier on 2027-01-01, passed in the latest run).

**GitHub checks** (run on every push to `main`): Code Quality fails because CI installs the latest ruff (0.17.8), which flags 5 unused `noqa` comments in `chain.py`, `reminders.py` and `test_reminders.py`; `black --check` runs after it and has not been reached. Docker Build passes. The web page jobs pass. **The Tests workflow is switched off** (2027-01-01, the user's choice): its Python job appeared to hang on macOS (one earlier run also failed on a PyPI 403). Turn it back on with `gh workflow enable tests.yml`, then read the log. Until then run the checks locally.

**Every ability checked live (2027-01-01)** on an isolated copy with Google's model: chat, time, weather, timers, reminders, memory, apps, volume, browser, code, attached file, notes, research. Research can leave a section empty: SearXNG was not running, and the model sometimes omits source numbers. The copy does **not** isolate Apple Notes; fake `NotesService._call` in live runs. Two test notes ("Casper Test that says buy milk", "Casper Test Two") are in the real iCloud Notes; the user is keeping them.

**Two jobs in one request** (roadmap 2.1) is built: `src/l5_orchestration/chain.py`. Reading runs at once; changes wait for a "yes".

## Done on 2027-01-01

Untrusted text from web pages and notes is ignored; live weather; two jobs in one request (`src/l5_orchestration/chain.py`, changes wait for a "yes"); only one open page speaks a reminder; "yes"/"uh huh" over a reply; "Hey Casper". Details are in `CHANGELOG.md` and the roadmap.

## Next steps

Asked 2027-01-01: finish roadmap section 1 and 5.1, in this order (5.1 done): 1.3, 1.5, 1.8, 1.11, 1.7, 1.10. Commit each after its tests and live run (approved; no push).

Decisions: SearXNG starts only if Docker is already running, else DuckDuckGo. Backup transcriber is local Whisper. 1.5 recognises the user's voice (speaker model download: confirm name and size first). 1.10 is Qwen3 samples against Kokoro only. "I'm ..." sentences get a normal reply, and clear personal facts are saved quietly.

A Groq full-score job from an earlier session is waiting for requests (about 2027-01-02 morning); do not run other heavy work on top of it.

## Waiting for the user

- The user's shell exports an old `GEMINI_API_KEY` that overrides `.env` and fails with 401. Until they `unset` it, start Casper with `env -u GEMINI_API_KEY`.
- History cleanup (including the fake "history bicycle" entry in the Obsidian note `Research Threads.md`): the user will do it at the very end, after all development and testing.
- Roadmap items marked 🙋 need recordings, installs, keys, permissions or downloads.

Settled 2027-01-01: "Hey Casper" works for the user, a notification click opens Casper, the two test notes stay, the old Groq key is revoked.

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
