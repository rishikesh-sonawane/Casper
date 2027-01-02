# Casper

A voice and text assistant for an Apple Silicon Mac (16 GB), built to cost nothing to run. Say "Hey Casper", ask, and it answers aloud.

It is a personal project and still a work in progress.

## What it does

- **Talks with you**: follow-ups without repeating the wake phrase, and you can interrupt it mid-reply.
- **Timers, alarms and reminders**, with Mac notifications.
- **Memory**: remembers what you ask it to, with a page to edit or delete it.
- **Research** with cited sources.
- **Writes and runs Python** in a macOS sandbox with no network.
- **Mac control**: apps, volume, browser and Apple Notes.
- **Two jobs in one request** ("look up the weather and save it in a note"); it asks before changing anything.
- **Attach a PDF, Word or text file** and ask about it.

## What stays on your Mac

Speech recognition, speech synthesis, your stored memory and code execution run locally.

**It is not fully offline.** Replies normally come from Google's free tier, then Groq's, then a local Ollama model. What you say, as text, and any memory or file content needed for the answer is sent to whichever cloud model replies. Weather and web research also go online. To keep the model local, set every `provider` under `llm` to `ollama` and `llm.fallback_chain` to `[ollama]` in `config/settings.local.yaml`; replies are then much slower and weaker.

## Where it stands

- The first word of a reply starts about 0.9–1.3 s after you stop speaking.
- A real voice is still often misheard. This is the biggest open problem.
- "Hey Casper" has not had a full day of use or a test from across a room.
- Research takes 35–50 s with a cloud model, and about 4 minutes locally.
- No email or screen reading yet.

## Quick start

You need macOS on Apple Silicon, Homebrew, Python 3.12 and Node.js. Setup takes about 10 minutes plus downloads, and about 6 GB of disk.

```bash
brew install python@3.12 portaudio ffmpeg
cp .env.example .env        # add GEMINI_API_KEY and/or GROQ_API_KEY (both have free tiers)
make setup
.venv-tts/bin/pip install -r requirements-tts.txt
.venv-tts/bin/python -m spacy download en_core_web_sm
.venv-tts/bin/python scripts/fetch_smart_turn_model.py
.venv-tts/bin/hf download mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-6bit   # the voice, 1.7 GB
(cd frontend && npm install && npm run build)
make run                    # then open http://localhost:8000
```

The first question takes about a minute longer, while the smaller speech models download. Optional extras (voice matching, the backup transcriber, Ollama) are in [`docs/SETUP.md`](docs/SETUP.md). `make menubar` builds a menu bar app.

## Make it yours

Use the Settings page, or copy `config/settings.local.example.yaml` to `config/settings.local.yaml`; restart after either. It sets how Casper addresses you (no title by default), your city for weather, the voice, and which model does chat, coding and research. The file is never committed.

## How it works

```
Voice → wake phrase → voice detection → Moonshine (speech to text) → router → agents / model → Qwen3 TTS → speakers
```

![Architecture](docs/CASPER.drawio.png)

Code is in `src/`, split into nine layers (`l1_frontend` to `l9_infrastructure`). All prompts, model names and limits are in `config/`.

## Development

```bash
make lint       # ruff and mypy
make test       # pytest
make quality    # scores 48 questions and voice clips; uses real model requests
make stop
```

## Documentation

- [Roadmap](docs/plans/07-jarvis-roadmap.md)
- [Quality scores](docs/quality/README.md)
- [Setup](docs/SETUP.md)
- [API](docs/API.md)

## License

[MIT](LICENSE)
