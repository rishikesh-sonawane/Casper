# Setup

The basic install is the [Quick start in the README](../README.md#quick-start). This page covers what is optional. Run commands from the repository folder.

## Your settings

- **Keys**: `GEMINI_API_KEY` and `GROQ_API_KEY` in `.env`. A key already exported in your shell takes priority over the one in `.env`.
- **Everything personal** goes in `config/settings.local.yaml` (copy `config/settings.local.example.yaml`): form of address, city, voice and models. It overrides `config/settings.yaml` and is never committed. With no city, there is no weather card, and Casper only knows the weather for places you name.
- **Memory**: notes are written to `data/obsidian_vault`. To use an Obsidian vault, make that path a link to it before the first run: `mkdir -p data && ln -s "/path/to/your/vault" data/obsidian_vault`.

## Local models (Ollama)

Used when the cloud providers are out of requests, or if you set every `provider` to `ollama`. Replies are much slower and weaker than the cloud ones.

```bash
brew install ollama
ollama serve &
ollama pull qwen3:8b             # chat
ollama pull qwen2.5-coder:7b     # only if the coding agent uses ollama
ollama pull deepseek-r1:14b      # only if the research agent uses ollama
```

Run Ollama directly on the Mac; inside Docker it cannot use the GPU.

## Browser agent

```bash
.venv-tts/bin/playwright install chromium
```

## Better web research

If Docker is running, research starts a local SearXNG by itself and stops it when idle. Without it, DuckDuckGo is used and finds less.

## Backup transcriber

Tries again when speech was heard but no words came out.

```bash
.venv-tts/bin/hf download Systran/faster-whisper-base
```

## Only your voice interrupts it

Download `wespeaker_en_voxceleb_resnet34_LM.onnx` from the [sherpa-onnx speaker recognition models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) into `models/speaker/`, then:

```bash
.venv-tts/bin/python scripts/enroll_voice.py recording.wav   # about 30 s of your speech
```

## Menu bar app

Needs the Xcode command line tools (`xcode-select --install`).

```bash
make menubar      # builds build/Casper.app; keep `make run` going
```

## If something fails

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
