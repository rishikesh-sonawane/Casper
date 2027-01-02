# Casper Troubleshooting

Common issues and debugging strategies.

## First start

- **"No model key is set"**: put `GEMINI_API_KEY` or `GROQ_API_KEY` in `.env` and restart. A key exported in your shell overrides `.env`.
- **The first spoken reply takes minutes**: the 1.7 GB voice is downloading. Run the `hf download` line from the README's quick start to see its progress.
- **Your settings are ignored**: `config/settings.local.yaml` has a mistake. The Settings page and the terminal name it; saving on the page repairs the file and keeps the old one as `settings.local.yaml.broken`.

## Model / Ollama

### `INFRA_OLLAMA_001` — Ollama server offline
```bash
ollama serve
curl http://localhost:11434/api/tags   # should return JSON
```
- If the port is busy, check `lsof -i :11434`.
- Ollama runs natively on the host (not in Docker) — verify with `curl http://localhost:11434/api/tags`, never `docker compose ps`.

### Out of memory / swapping (16GB budget)
- Symptom: whole system slows down; models fail to load.
- Run `src/l9_infrastructure/memory_monitor.py` logic or `htop`.
- Ensure only one heavy model is active — set `keep_alive: 0` after tasks:
  ```bash
  curl http://localhost:11434/api/chat -d '{"model":"deepseek-r1:14b","messages":[],"keep_alive":0}'
  ```

### Model pulls fail / wrong tag
```bash
ollama pull qwen3:8b
ollama list
```
Verify tags against `config/models.yaml`.

## Audio

- **No mic input**: grant Terminal microphone permission (System Settings → Privacy → Microphone), confirm `sounddevice` sees a device.
- **TTS silent**: kokoro-mlx lives in a separate Python 3.12 venv (`.venv-tts`) — see `docs/SETUP.md` step 3. `config/settings.yaml` `tts_sample_rate: 24000` must match the player; verify the `af_sky` voice is available.
- **STT not transcribing**: verify `moonshine-voice` is installed (`pip show moonshine-voice`); on first `load_model()` it downloads the English model (~1GB) to `~/.cache`. The prebuilt wheel is pinned in `requirements.txt` — do not install the git source (needs a C++ core build).
- **Echo/feedback**: adjust VAD threshold in `config/settings.yaml`.

## WebSocket / WebUI

- **Open WebUI can't chat / no models**: make sure Ollama is running (`curl http://localhost:11434/api/tags`); Open WebUI connects to Ollama directly — it does not proxy through the Casper backend (the backend has no `/v1` endpoint yet).
- **WebSocket drops**: see `sandbox/logs/errors.log` for `FRONTEND_WEBSOCKET_002`.

## Tests

- Tests import from `src.*` — run from the repo root: `pytest src/tests/`.
- If coverage addon flags fail (`--cov` unrecognized): install `pytest-cov`.

## Storage

- **ChromaDB locked**: Chroma is single-process; kill stale backends before re-running.
- **SQLite locked**: same — avoid opening `casper.db` in two processes.
- **Memory files written while Obsidian is open**: the vault watcher re-indexes on
  any file change (including Obsidian's own `workspace.json`). Harmless, but you
  may see repeated `Vault indexed` log lines while Obsidian is running.

## Memory / recall

- **Casper answers with facts you never stored (hallucination)**: recall only
  answers when a retrieved note shares a meaningful word with your question
  (`_recall_has_evidence`), and it retrieves **vault notes only** — chat history
  is excluded because a past hallucinated answer stored there can poison later
  recalls ("self-poisoning"). If it still slips through, check the note content
  actually contains the fact — Chroma can surface a *similar* note that the LLM
  over-extrapolates from.
- **A session summary is missing from the daily log**: if the daemon was killed
  hard (e.g. `SIGKILL`), the buffered session is dropped. Use `make stop` or a
  single `Ctrl-C` — those flush the session to `YYYY-MM-DD.md` before exiting.

## Debugging toolkit

```bash
make lint              # ruff + mypy
tail -f sandbox/logs/casper.log    # structured JSON
tail -f sandbox/logs/errors.log    # error records only
.venv/bin/python -m pytest src/tests -v -k <test_name>
```

## Known limitations

- `browser_agent` requires `playwright install chromium` + a local Qwen model for vision tasks.
- LiveKit voice shell requires a `LIVEKIT_URL` (or falls back to raw WebSocket PCM).