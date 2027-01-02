# Casper API — Frontend Contract

**Last Updated**: 2027-01-02  
Base URL: `http://localhost:8000` — Open WebUI dashboard: `http://localhost:8080`

> Everything below except `POST /v1/chat/completions` is implemented in `src/l1_frontend/webui_server.py`.
> `/health`, `/tts`, `/artifacts`, `/settings`, `/memory` and `/briefing` answer `403` to a request made
> under another site's name or from another site's page.
> `POST /v1/chat/completions` below is the **planned contract** for when Open
> WebUI is wired through the backend — it is **not implemented yet**. Until then,
> Open WebUI connects to Ollama directly (`http://localhost:11434`).

## REST Endpoints

### `GET /briefing`
`{"weather": {"city", "temp", "sky", "high", "low"} | null, "events": [{"title", "start", "all_day"}] | null}`.
`null` means unknown or switched off (`briefing.enabled`). Only the app's own page may call it.

### `GET`, `PUT`, `DELETE /memory`
The facts Casper was asked to remember. Only the app's own page may call these (`403` otherwise).
`GET` returns `{"facts": [{"note", "fact"}]}`, newest first. `PUT` takes `{"note", "fact", "text"}`,
`DELETE` takes `{"note", "fact"}`; both answer `404` if that fact is not stored.

### `GET`, `PUT /settings`
The choices on the Settings page: `{"address", "city", "voice", "chat", "coding", "research", "local_only"}`.
`GET` adds `voices`, `providers` (`name`, `ready`; never a key), `defaults` and `problem` (what is wrong with
`config/settings.local.yaml`, or `""`). `PUT` saves to that file; restart to apply.

### `GET /health`
System liveness + service status.

```json
{
  "status": "ok",
  "user_name": "Rishi",
  "greeting": "Casper online. What's the move today?",
  "llm": {
    "mode": "litellm",
    "chain": [
      { "provider": "groq", "model": "groq/openai/gpt-oss-120b", "ready": true },
      { "provider": "gemini", "model": "gemini/gemini-3.5-flash-lite", "ready": true },
      { "provider": "ollama", "model": "ollama/qwen3:8b", "ready": true }
    ],
    "spend": {
      "day": "2026-12-08",
      "calls": 29,
      "tokens_in": 31104,
      "tokens_out": 2890,
      "cost_usd": 0.012316,
      "priced_calls": 29
    }
  },
  "services": {
    "ollama": "ready",
    "stt": "ready",
    "tts": "ready",
    "tts_provider": "kokoro",
    "tts_model": "mlx-community/Kokoro-82M-bf16",
    "tts_voice": "bm_lewis",
    "turn_detector": "smart_turn"
  }
}
```

`tts_provider` is the provider actually in use (it reports the fallback after
a failed load); `tts_model` and `tts_voice` describe the loaded backend. The
plain `tts` key is unchanged for existing clients.

`llm` is the model gateway (P3): `chain` is the order providers are actually tried, in the same
order the gateway uses, with `ready: false` when the provider's API key is missing (`ollama` needs
none). `spend` is today's usage from the cost ledger in UTC days — `priced_calls` below `calls`
means some calls had no known price, so the total is a lower bound. A failure to read the ledger
or the config leaves `llm` as `{}`; the endpoint never fails because of it.

`turn_detector` reports how the end of a spoken turn is decided:
`smart_turn` when `turn_detector.provider: smart_turn` and the model file
exists, otherwise `heuristic` (the VAD-silence rule, also the automatic
fallback when the model is missing or fails).

### `GET /voices`
TTS voices for the settings picker: `{ "voices": ["af_sky", ...], "provider": "kokoro" }`.
The curated `audio.voice_shortlist.<provider>` list is returned when those
voices exist in the loaded model; otherwise every available voice is returned.
The shortlist is per provider (`kokoro`, `qwen3`); a legacy flat list is read
as the Kokoro shortlist.

The greeting is picked per page load from the config-driven pools under
`ui.greetings` in `config/settings.yaml`: local-hour buckets (morning /
afternoon / late night) are combined with the default pool, the choice is
random, and the previous greeting is never repeated back-to-back. When no
pools are configured it falls back to `ui.greeting_template`. Chat and voice
replies address the user by `ui.address_style` (empty by default); this is a
form of address only and never replaces the trusted name fact.

### `GET /artifacts/history`
Recent generated scripts: `{ "artifacts": [{ "name", "url", "task", "created_at", "success", "output_preview" }] }`.

### `GET /artifacts/{name}`
Download a generated script recorded in the history. Unknown names and path traversal return 404.

### `POST /tts` — one-shot speech
Synthesizes a short line with the configured TTS provider/voice (`audio.tts_provider`, `audio.qwen3.voice`; Kokoro by default) — used for the spoken startup greeting after the first user gesture.

```json
{ "text": "Hi Rishi, How can I help you today." }
```

Response: `{ "pcm": "<base64 int16>", "sample_rate": 24000 }`. Text must be 1–200 characters.

### `POST /v1/chat/completions` — PLAN (not yet implemented)
OpenAI-compatible completion endpoint, planned for Open WebUI → backend
integration in a later phase. Request:

```json
{
  "model": "casper",
  "messages": [
    { "role": "system", "content": "You are Casper." },
    { "role": "user", "content": "Open Safari" }
  ]
}
```

Response (streaming supported via `"stream": true` → SSE):

```json
{
  "id": "chatcmpl-...",
  "object": "chat.completion",
  "choices": [
    { "index": 0, "message": { "role": "assistant", "content": "Opened Safari." } }
  ]
}
```

## WebSocket Endpoint

### `ws://localhost:8000/ws`
Bidirectional channel for audio + realtime events.

> **One conversation per connection.** Recent turns, the last routed agent, the
> research-thread pointer and the Notes "same note" target live in a
> per-connection session (`src/l5_orchestration/session.py`), created on accept
> and dropped on close. A second client, or the same client after a reload,
> starts with no prior turns; there is no resume id. The Notes last-note target
> is the one piece persisted across restarts (`storage.notes_state_file`).

### Client → Server frames

**Text message**

```json
{ "type": "user_text", "text": "what's the weather?", "speak": false }
```

> `content` is accepted as a legacy alias for `text` (older docs used it);
> new clients should send `text`. `speak` is optional (default `true`); the
> bundled UI sends `false` for typed messages so they render text-only.

**Audio chunk** (PCM 16kHz / 16-bit mono, base64)

```json
{
  "type": "user_audio",
  "timestamp_ms": 0,
  "sample_rate": 16000,
  "pcm": "<base64>"
}
```

While its audio plays, the UI holds the mic back. Speech over it that lasts a second sends
`{ "type": "interrupt" }`. A shorter sound is met with lower volume first and sent as
`{ "type": "barge_check", "pcm": "<base64>" }`; the server answers
`{ "type": "barge_verdict", "interrupt": false }` for "mm-hmm" and the like
(`turn_detector.backchannels`), or noise.

`{ "type": "conversation", "turns": [["question", "reply"], …] }` replaces what
Casper remembers of this conversation: an empty list starts a new chat, a saved
chat's turns resume it. Nothing is sent back. The UI also sends it after a
reconnect, because the server keeps one conversation per connection.
`keep_document: true` keeps an attached file.

`{ "type": "document", "name": "lease.pdf", "data": "<base64>" }` attaches a file to this
conversation; without `data` it is removed. The reply is
`{ "type": "document", "name", "pages", "whole" }`, or `"error"` instead of the last two.

`{ "type": "reminder_dismiss", "id": 3 }` cancels a timer or reminder, or silences a ringing one.

The server also sends `{ "type": "reminders", "items": [...] }` whenever the list changes
(a ringing item carries `say`), and `{ "type": "progress", "text": "Searching the web" }`
while a long reply is prepared.

### Server → Client frames

```json
{ "type": "status", "state": "processing" }
{ "type": "agent_text", "text": "Opened Safari." }
{ "type": "status", "state": "speaking" }
{ "type": "agent_audio", "pcm": "<base64>", "sample_rate": 24000 }
{ "type": "status", "state": "idle" }
{ "type": "error", "text": "unknown type: bogus", "code": "FRONTEND_BAD_FRAME_003" }
```

**Turn flow** (every request, typed or spoken — the server always answers):

1. `status: processing` — frame received, work started
2. `agent_text` — mic path: the final transcript (`is_final: true`, so the UI
   renders it as the user's turn); both paths: one frame per reply sentence
3. `status: speaking` — sent once, immediately before the first audio frame
4. `agent_audio` — one or more PCM chunks per sentence (24kHz, base64); the client schedules them gaplessly
5. `status: idle` — turn complete; the client may send the next frame

If the user resumes speaking within `turn_detector.rejoin_within_ms` and before
step 3, the reply is dropped: the turn ends with `idle`, and the next final
transcript carries both halves and `replaces_previous: true`. This applies to
the routes in `turn_detector.rejoin_routes`.

`agent_text` carries the **raw** reply text so the UI can render markdown and
fenced code blocks. TTS sanitization (emoji, markdown symbols, URLs → spoken
host form) is applied only to the copy sent to the synthesizer, not to the
displayed text.

With `speak: false`, steps 3–4 are skipped (text-only reply), and a research
answer arrives whole instead of trimmed to `research.max_spoken_chars` — the
cap only budgets speech.

On failure the server sends `error` instead of steps 2–4 (the connection
stays open). `code` is hierarchical — see [ERROR_CODES.md](ERROR_CODES.md).

## WebRTC (LiveKit)

When `LIVEKIT_URL` is configured, voice traffic flows via LiveKit Agents
(WebRTC) instead of raw WebSocket PCM. Audio protocol: 16kHz mono input,
24kHz mono output.

## Message Schema

| Field | Type | Description |
|-------|------|-------------|
| `type` | enum | `user_text`, `user_audio`, `agent_text`, `agent_audio`, `status`, `error` |
| `text` | string | Text payload (text / transcript / error frames; `content` accepted as legacy alias on input) |
| `state` | enum | `processing`, `speaking`, `idle` (status frames) |
| `pcm` | base64 | Raw PCM bytes (audio frames) |
| `sample_rate` | int | Audio sample rate (audio frames; 16000 in, 24000 out) |
| `confidence` | float | STT confidence (mic transcript frames) |
| `is_final` | bool | Final transcript flag (mic transcript frames) |
| `replaces_previous` | bool | On a final transcript: the user paused mid-question, so this is the whole question; remove the last user message and any reply to it |
| `code` | string | Hierarchical error code (error frames; see [ERROR_CODES.md](ERROR_CODES.md)) |
| `agent` | string | Optional on the first `agent_text` frame: `coding`, `research`, `browser`, `mac_control`, `notes`, `memory_access`, `direct` — UI shows a "Routed to …" badge for specialists |
| `sources` | array | Optional on the first `agent_text` frame of a research reply: `[{title, url, confidence}]`; UI renders links + confidence. Confidence is a 0–1 heuristic from query/relevance overlap, not a probability of truth |
| `artifact` | object | Optional on the first `agent_text` frame of a coding reply: `{name,url,task,created_at,success,output_preview}` for the saved script |
| `timestamp_ms` | int | Monotonic sample timestamp (client input frames) |
| `speak` | bool | Client input: synthesize audio for `user_text` (default `true`) |

## Error Responses

HTTP errors use standard status codes with a JSON body:

```json
{ "error": { "code": "ROUTER_EXECUTION_002", "message": "Direct execution failed" } }
```