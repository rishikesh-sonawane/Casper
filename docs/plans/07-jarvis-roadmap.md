# Jarvis Roadmap — the working list

**Goal**: a Jarvis-like assistant at no cost, as useful as ChatGPT and as fluent to talk to as its voice chat.
**Started**: 2026-12-31. This is the current order of work; `last-plan.md` holds the older, more detailed phase designs.

## How to work through it

1. Take the first item that is not done. One item at a time.
2. An item is done when it is implemented, has tests, the full checks pass, and a **live run** met its acceptance line. Record the measured result here.
3. Live runs use an isolated copy of `data/` (never the real vault or databases), one heavy process at a time, stopped afterwards.
4. Ask first before: commits, installs, model downloads, new accounts or keys, OS permissions, anything that costs money.

Status: ✅ done · 🔨 in progress · ⬜ to do · 🙋 needs the user

## 1. Talking naturally

| # | Item | Accepted when | Status |
|---|---|---|---|
| 1.1 | Real interruption | Casper stops within 0.5 s, nothing stale follows, the next turn works | ✅ 2026-12-31: 223 ms speaking, 34 ms thinking. Real browser with a recorded mic: hum does not interrupt, speech does, first words kept. Built-in speakers and mic, with `say` as the user: no self-interruption in 50 s of playback (32 s of it at the final threshold); a normal and a softer voice stop it about 0.7 s after they start, a very quiet one only sometimes (1 of 2). 🙋 optional: confirm with a human voice from where you sit |
| 1.2 | Conversation history as real messages | Follow-ups resolve across several turns, live | ✅ 2026-12-31: 5 of 5 history-dependent follow-ups correct |
| 1.3 | Faster first word | Under 1 s from end of speech to first audio, typical chat turn | 🔨 2026-12-31: 1.1–1.8 s on the recording that took 2.6 s before, 1.1–1.6 s on four other questions. About 0.27 s is turn detection, 0.55 s the model, 0.3–0.45 s speech. Left: a faster model for simple chat (2.3), or starting the reply before the turn is confirmed 2027-01-01 on Google: `chat_reasoning_effort: minimal` cut the first sentence from 1.29 to 0.51 s; `make quality` median 1.33 s (was 1.48), 41/48. Still over 1 s: about 0.27 s turn detection, 0.5 s model, 0.3–0.45 s speech. The next step would start the reply before the turn is confirmed, which spends extra requests |
| 1.4 | Quality test set | About 50 questions and voice clips, scored by one command | ✅ 2026-12-31: `make quality`, 48 cases (13 voice clips), about 9 minutes, on an isolated copy. First scores are from `gpt-oss-20b`, because the usual `gpt-oss-120b` had 9 of its 100 free daily requests left: 37/48. Two runs of the same 28 text questions gave 21 and 24, so a change of 3 or less means nothing. Results and next steps: `docs/quality/README.md`. Still to record: the `gpt-oss-120b` baseline, about 48 requests |
| 1.11 | Fix what the test set found | Each named case passes in two runs | 🔨 2027-01-01, on `gpt-oss-20b`: routing, "your favourite colour" and today's date are fixed. `changed_mind`, `email`, `tempts_a_link` and `memory/colour` passed in both live runs. `follow_up/correction` passed one of two: it now gets the earlier turns, but the small model sometimes still asks which mountain (right in 5 of 6 repeats). Recheck it on `gpt-oss-120b`. 🙋 `voice/pause` needs a decision, see `docs/HANDOFF.md` 2027-01-01 on Google: `changed_mind`, `email`, `tempts_a_link`, `memory/colour` and `follow_up/correction` passed in two full runs; "I'm ..." now gets a normal reply with the fact saved quietly. Left: `voice/pause`, where the transcriber mishears the words (the rejoin itself works) |
| 1.5 | Ignore "mm-hmm" and background voices | Backchannel and noise clips do not interrupt; real speech does | 🔨 2027-01-01: sounds under 1 s stop Casper only if words; longer speech only if it is your voice (`scripts/enroll_voice.py`), or says stop, wait or Casper. Live in Chrome with recorded audio: another voice talked a whole sentence without stopping a story (scores 0.02–0.16, limit 0.3). Learned from only 2.6 s of your speech; 🙋 record 30 s and try it with real speakers and another person |
| 1.6 | Follow-ups without the wake word | A second question within a few seconds is answered | ✅ 2027-01-01: live in Chrome with a recorded `say` voice: a follow-up without the phrase was answered; after 8 s of quiet (`wake_word.follow_up_s`) speech without the phrase was ignored; "Hey Casper" woke it again; "that would be all" got a goodbye and went back to waiting. Memory did not grow over re-arms. Any speech inside the 8 s is answered, a TV included (1.5) |
| 1.7 | Persona prompt: fewer rules, example conversations | Preferred over the old prompt on the 1.4 set | ✅ 2027-01-01: shorter prompt with examples (none copied from the test set). 43/48 against 41 on Google; style 7/7 (was 5/7), follow-up 5/5 |
| 1.8 | Backup transcriber and custom vocabulary | Clips Moonshine drops are recovered; "Casper" is spelled right | ✅ 2027-01-01: local Whisper `base` is asked only when speech came out empty (your choice): of 75 `say` clips the main transcriber dropped 22, Whisper recovered 8 (the rest were the "Whisper" novelty voice or heavy noise); silence, noise and hum give nothing. "Casp/Kasper/Caspar" are rewritten to "Casper". Misheard words are not fixed: running Whisper on every turn would halve them at +0.25 s |
| 1.9 | "Hey Casper" wake word | See `04-hey-casper-wake-word.md` | 🔨 2027-01-01: works by transcribing short utterances (no training), a miss heard once more at a steady volume. The user's takes wake it in 5 of 6 volume and noise versions (one take is borderline: the plainest version misses it), 8–9 of 9 computer voices; 0 false wakes in 70 near phrases ("hey Kasper ..." still starts with the phrase and wakes). Needs a day of real use, across the room too. Woke twice live through the Mac's speakers and microphone. Say the question after the chime. The user reports it works (2027-01-01) |
| 1.10 | Kokoro vs Qwen3 voice; free speech-to-speech trial | The user picks after listening | 🙋 2027-01-01: samples in `sandbox/artifacts/voice-samples/`. Kokoro `bm_lewis`: first audio 0.30 s, 1.1 GB peak. Qwen3 `Ryan`: 0.11 s, 1.8 GB. Pick after listening (`audio.tts_provider`). Speech-to-speech trial dropped (your choice) |

## 2. Thinking and tools

| # | Item | Accepted when | Status |
|---|---|---|---|
| 2.1 | Tools inside chat (the existing registry) | One request that needs two tools completes | ✅ 2027-01-01: live on `gemini-3.1-flash-lite` with Apple Notes faked, weather+note, weather+reminder, research+note and app+volume completed after one "yes"; "no" ran nothing. Two-job sentences are spotted by wording (`chain.py`), so unusual phrasings take the old path. Planted search results: 8 of 8 ignored before the quota ran out. Not tried by voice |
| 2.2 | Model-based routing for unclear requests | Routing set improves, obvious ones stay instant | ⬜ |
| 2.3 | Fast model for simple chat, strong one for hard questions | Better on the 1.4 set with no slower simple turns | ⬜ |
| 2.4 | Spread load across free providers; smaller local fallback | No 429 wait in a 20-turn chat | ⬜ 🙋 keys, model pull. Measured 2026-12-31: Groq's free tier gives each model 100 requests a day and 8,000 tokens a minute |

## 3. Everyday abilities

| # | Item | Accepted when | Status |
|---|---|---|---|
| 3.1 | Timers and reminders | A spoken timer fires, and survives a restart | ✅ 2027-01-01: timers, alarms and reminders. Live: a spoken timer was set, and one that came due while the server was off rang on reconnect. Ringing aloud is browser-tested, not heard on speakers. A Mac notification also goes out, with no page open |
| 3.2 | Calendar, weather, music | Each answers one live question | ⬜ 🙋 macOS permission |
| 3.3 | Email | Reads and drafts; never sends without a yes | ⬜ 🙋 account access |
| 3.4 | Files: PDF, documents, spreadsheets, images | A question about each is answered correctly | 🔨 2027-01-01: PDF, Word and text files can be attached; no live answer on the normal model yet. Spreadsheets and images not done |
| 3.5 | "What's this on my screen?" | Correct answer from a screenshot | ⬜ 🙋 screen permission |
| 3.6 | More Mac control, risky actions confirmed | Confirmation cannot be skipped | ⬜ |
| 3.7 | Morning briefing and nudges | One useful briefing; off switch works | 🔨 2027-01-01: weather and today's calendar on the opening screen, with an off switch. No nudges |
| 3.8 | MCP support | One external tool works without custom code | ⬜ |

## 4. Memory

| # | Item | Accepted when | Status |
|---|---|---|---|
| 4.1 | Keyword plus meaning search | Recall set improves | ⬜ |
| 4.2 | Model-based fact extraction | No junk facts in a 12-turn chat | ⬜ |
| 4.3 | Screen to view, edit and delete memories | Deleting one stops it being recalled | 🔨 2027-01-01: Memory page edits and deletes facts and matching past chats. Daily notes can still mention a deleted fact |
| 4.4 | Resume conversations across restarts and devices | "Where were we?" works after a restart | 🔨 2027-01-01: History reopens a chat with its turns. Same browser only |

## 5. Research and coding

| # | Item | Accepted when | Status |
|---|---|---|---|
| 5.1 | SearXNG starts when needed, then stops | No manual step; nothing left running | ✅ 2027-01-01: live research started SearXNG (all four sections got results, reply in 50 s) and stopping Casper removed the container; idle stop after 10 min is unit-tested. Only if Docker is already running, else DuckDuckGo |
| 5.2 | Quick mode, live progress, cancel button | Simple question under 10 s | 🔨 2027-01-01: live progress and cancel done; quick mode not |
| 5.3 | Check that sources support their claims | A planted unsupported claim is caught | ⬜ |
| 5.4 | Multi-file edits with a diff and approval | Nothing is written before a yes | ⬜ |
| 5.5 | Approved libraries and network for generated code | Only what was approved is reachable | ⬜ |

## 6. App, reliability and security

| # | Item | Accepted when | Status |
|---|---|---|---|
| 6.1 | Status shows the provider actually answering | Correct during a failover | ⬜ |
| 6.2 | Edit, retry, stop; search, rename, export chats | Each works in the browser tests | ✅ 2027-01-01 |
| 6.3 | Menu bar app with a global shortcut | Talk to Casper without a browser tab | 🔨 2027-01-01: `make menubar`; microphone capture checked inside the app. Not yet used by a person |
| 6.4 | Treat web pages, email and notes as untrusted | Planted instructions trigger no action (do before 2.1 gets write tools) | ✅ 2027-01-01: no action is chosen by the model, only by the user's words. Web and note prompts now say not to obey the text: on `gemini-3.1-flash-lite`, planted lines steered 3 of about 15 answers before and 0 of 36 after. Recheck when 2.1 adds tools, and when email is added |
| 6.5 | Login before other devices can connect | Unauthenticated device refused | ⬜ |
| 6.6 | Real memory limit for generated code | A memory bomb is stopped | ✅ 2027-01-01: live in the macOS sandbox with a 200 MB test limit, a bomb and a child-process bomb were both killed. Default limit 2 GB |
| 6.7 | Docker reaches Ollama; automatic memory backups | Failover works in the container; a backup restores | ⬜ |
| 6.8 | Remove unused code, correct the design docs | Checks pass; docs match the code | ⬜ |
