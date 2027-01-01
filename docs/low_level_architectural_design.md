# Casper: Low-Level Architectural Design (LLD)

**Document Purpose**: Comprehensive implementation specification for all 68 source modules across 9 architectural layers  
**Status**: Detailed Design (Pre-Implementation)  
**Target Platform**: macOS (Apple Silicon M-series, 16GB RAM)  
**Deployment Model**: All-native (Ollama, LiveKit and the backend run on the host; the backend serves the built React UI); Docker optional for the backend only (local only) — see §Docker Deployment
**Last Updated**: 2026-08-18  
**Test Coverage Target**: 90%+ (unit + integration)

> **Module path convention**: the LLD uses illustrative `backend/...` module
> paths. The canonical tree lives under `src/lN_*` (e.g. `backend/nlp/` →
> `src/l3_nlu/`, `backend/orchestration/` → `src/l5_orchestration/`). See
> `project_directory_structure.md` and `alignment_verification.md` for the
> authoritative mapping.

---

## Table of Contents

1. [System Architecture Overview](#system-architecture-overview)
2. [Layer 1: User Interface & Frontend](#layer-1-user-interface--frontend)
3. [Layer 2: Input Pipeline (Speech Processing)](#layer-2-input-pipeline-speech-processing)
4. [Layer 3: NLP/NLU Processing](#layer-3-nlpnlu-processing)
5. [Layer 4: Smart Router (Pre-Filter)](#layer-4-smart-router-pre-filter)
6. [Layer 5: Orchestration (LangGraph + LiveKit)](#layer-5-orchestration-langgraph--livekit)
7. [Layer 6: Specialist Agents](#layer-6-specialist-agents)
8. [Layer 7: Memory Management](#layer-7-memory-management)
9. [Layer 8: Output Synthesis (TTS)](#layer-8-output-synthesis-tts)
10. [Layer 9: Infrastructure & Runtime](#layer-9-infrastructure--runtime)
11. [Cross-Layer Concerns](#cross-layer-concerns)
12. [Testing Strategy](#testing-strategy)
13. [Docker Deployment](#docker-deployment)
14. [Error Handling & Codes](#error-handling--codes)
15. [Performance & Resource Management](#performance--resource-management)

---

## System Architecture Overview

### High-Level Data Flow (Voice-to-Voice)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                            CASPER SYSTEM - LLD VIEW                          │
└──────────────────────────────────────────────────────────────────────────────┘

[ User Voice Input ]
        │
        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 1: FRONTEND (Open WebUI + Local WebRTC)                              │
│ - Audio Waveform Visualization                                             │
│ - WebRTC Microphone Input                                                  │
│ - Push-to-talk / Always-on toggle                                         │
└──────────────────────┬──────────────────────────────────────────────────────┘
                       │ (WebSocket to Backend)
                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 2: LIVEKIT AGENTS (Real-Time Voice Shell)                            │
│ - openWakeWord (Wake Detection)                                            │
│ - Silero VAD (Voice Activity Detection)                                    │
│ - Moonshine v2 STT (Speech-to-Text)                                        │
│ - Barge-in Detection (User Interruption)                                   │
└──────────────────────┬──────────────────────────────────────────────────────┘
                       │ (Clean Text String)
                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 3: NLP/NLU PROCESSING                                                │
│ - Intent Extraction (spaCy / transformers)                                 │
│ - Entity Recognition (Named Entity Recognition)                            │
│ - Context Linking (ChromaDB retrieval)                                     │
│ - Semantic Understanding                                                    │
└──────────────────────┬──────────────────────────────────────────────────────┘
                       │ (Enriched Intent + Entities)
                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 4: SMART ROUTER (Pre-Filter / Traffic Controller)                    │
│ - Regex-based Rule Matching                                                │
│ - Lightweight Classification                                               │
│ - Direct Command Execution (OS Control, Volume, etc.)                     │
│ - Routing Decision: Simple (execute) vs. Complex (to Supervisor)          │
└──────────────────────┬──────────────────────────────────────────────────────┘
                       │
         ┌─────────────┴──────────────┐
         │ (Simple Command)           │ (Complex Intent)
         ▼                            ▼
    ┌─────────────┐     ┌──────────────────────────────────────────┐
    │  OS Control │     │ LAYER 5: SUPERVISOR AGENT (Brain)       │
    │ (AppleScript)      │ Qwen3-8B (LangGraph)                   │
    └─────────────┘     │ - Intent Reasoning                      │
                        │ - Tool Selection                        │
                        │ - Agent Routing                         │
                        │ - Context Assembly                      │
                        └─────────┬──────────────────────────────┘
                                  │
                    ┌─────────────┼──────────────┐
                    ▼             ▼              ▼
            ┌──────────────┐ ┌─────────┐ ┌──────────────┐
            │ Research Agn.│ │Coding Ag│ │Browser Agn. │
            │(DeepSeek-R1) │ │(Qwen 7B)│ │(Browser-Use)│
            └──────────────┘ └─────────┘ └──────────────┘
                    │             │              │
                    └─────────────┼──────────────┘
                                  │
                                  ▼
            ┌──────────────────────────────────────────┐
            │ LAYER 7: MEMORY MANAGEMENT               │
            │ - ChromaDB (Vector Search)               │
            │ - LlamaIndex (Document Index)            │
            │ - SQLite (Preferences)                   │
            │ - Obsidian Vault (Knowledge)             │
            └──────────────────────────────────────────┘
                                  │
                                  ▼
            ┌──────────────────────────────────────────┐
            │ LAYER 8: TTS (Kokoro-82M)                │
            │ - Text → Streaming Audio                 │
            │ - Token-level Streaming                  │
            └──────────────────────────────────────────┘
                                  │
                                  ▼
                        [ Speaker Output ]
```

### Component Inventory by Layer

| Layer | Component Count | Key Responsibilities |
|-------|-----------------|----------------------|
| L1: Frontend | 5 | WebSocket server, waveform visualization, audio streaming |
| L2: Speech Processing | 7 | Wake word, VAD, STT, audio buffering, LiveKit handler |
| L3: NLP/NLU | 5 | Intent, entities, context |
| L4: Smart Router | 5 | Pre-filter, pattern matching, direct execution |
| L5: Orchestration | 8 | LangGraph FSM, Supervisor, model manager |
| L6: Agents | 10 | Research, Coding, Browser, Mac Control, executors |
| L7: Memory | 7 | ChromaDB, LlamaIndex, SQLite, Obsidian watcher |
| L8: Output | 6 | TTS, streaming, audio playback |
| L9: Infrastructure | 7 | Ollama manager, Docker, memory monitor, health check |
| shared/ + main | 8 | Logging, metrics, error codes, data structures, utils |
| **TOTAL** | **68** | Non-`__init__` source modules under `src/` |

> Counts reflect the actual modules on disk (`src/lN_*/*.py`), not a design target.

---

## LAYER 1: User Interface & Frontend

The UI is **one React + TypeScript single-page app in this repo**, built with
Vite and served by the FastAPI backend itself. There is no Open WebUI
container, no separate UI port and no `/v1` OpenAI-compatible shim: the browser
talks to the backend over the `/ws` JSON protocol described below.

### 1.1 Component: Casper frontend (single-page app)

**Purpose**: voice + text conversation UI, avatar, streamed replies, settings
**Language**: TypeScript / React 19, Vite, Tailwind
**Served from**: `frontend/dist` by `src/l1_frontend/webui_server.py`
**Port**: the backend port (`ports.backend`, 8000)

| Path | Role |
|------|------|
| `frontend/src/main.tsx` | React root |
| `frontend/src/App.tsx` | shell: nav, chat, avatar viewport, controls |
| `frontend/src/hooks/useAssistant.ts` | the `/ws` client: connection, typed frames, mic uplink, PCM playback, barge-in |
| `frontend/src/audio/bargein.ts` | decides from mic levels when the user is talking over playback |
| `frontend/src/components/assistant/ChatStream.tsx` | streamed reply sentences (markdown) |
| `frontend/src/components/assistant/AvatarViewport.tsx` | 3D avatar (`three-vrm`) |
| `frontend/src/components/assistant/ControlsDock.tsx` | mic / always-on / interrupt controls |
| `frontend/src/components/assistant/VoiceSettings.tsx` | voice picker fed by `GET /voices` |
| `frontend/src/components/assistant/StatusBanner.tsx` | `status` frames (`listening`, `processing`, `speaking`, `idle`) |
| `frontend/src/components/assistant/DebugToggles.tsx` | debug panel, gated out of the production bundle |
| `frontend/src/audio/earcons.ts` | synthesized earcons (wake / error cues) |
| `frontend/src/avatar/vrmLayer.ts` | VRM loading + lip-sync layer |
| `frontend/src/history/sessions.ts` | local session history |

Build and test: `make frontend` (`npm run build` → `frontend/dist`),
`make frontend-test` (`oxlint`, `tsc -b`, Vitest, Playwright against system
Chrome). `webui_server` serves `GET /` (dist/index.html), `/assets/*`,
`/favicon.svg`, `/icons.svg` and `/vrm/*`; when `frontend/dist` is missing it
answers `503` with a "run `npm run build`" message instead of failing.

#### HTTP endpoints used by the UI

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | readiness, greeting, model / TTS / VAD state |
| `GET /voices` | voices for the active TTS provider |
| `POST /tts` | one-off synthesis (`text`, 1-200 chars) |
| `WS /ws` | the conversation protocol below |
| `GET /artifacts/history`, `GET /artifacts/{name}` | generated scripts from the Coding Agent |

### 1.2 Component: Microphone capture and mic meter

**Technology**: `AudioWorklet` + `AnalyserNode` (no WebRTC, no video)

`useAssistant.ts` captures the mic through an inline `AudioWorkletProcessor`
(registered from a Blob URL, so no extra asset is served), resamples to 16 kHz
16-bit mono PCM and posts ~100 ms chunks as `user_audio` frames. The same
worklet's energy drives the 4-bar mic level, so the meter reads real audio
rather than a decorative animation. The Python `waveform_visualizer.py` canvas
was retired when the UI moved into the browser (B8, 2026-11-18).

Barge-in: while the reply is speaking, worklet energy above the configured
floor sends `{"type": "interrupt"}` and stops playback locally.

### 1.3 Component: WebSocket connection manager

**Protocol**: plain WebSocket + JSON at `${proto}://${location.host}/ws`
**Client**: `useAssistant.ts` (browser `WebSocket`, no polling, no reconnect timers)
**Session**: one conversation per socket — the backend allocates a
`SessionState` on accept and drops it on close, so a reload starts clean

#### Client -> server frames

| `type` | Payload | Meaning |
|--------|---------|---------|
| `user_text` | `text`, `speak` | typed turn |
| `user_audio` | `pcm` (base64), `sample_rate`, `final`, `mode` | mic chunks; `mode: "wake"` feeds the always-on listener, `final: true` ends the turn |
| `always_on` | `enabled` | enable/disable the wake-word listener for this socket |
| `interrupt` | - | user barged in; cancels the running reply, answered with `idle` |

#### Server -> client frames

| `type` | Payload | Meaning |
|--------|---------|---------|
| `status` | `state` | `listening` / `processing` / `speaking` / `idle` |
| `agent_text` | `text`, `is_final`, `is_filler`, `route`, `sources`, `artifact` | one reply sentence at a time; `is_final: false` marks a partial transcript, `route`/`sources`/`artifact` ride on the first sentence |
| `agent_audio` | `pcm` (base64), `sample_rate` | PCM in `audio.pcm_chunk_bytes` frames (1 s at 24 kHz) |
| `wake` | - | wake word fired |
| `error` | `text`, `code` | failure with a code from `src/shared/error_codes.py` |

A turn ends with `status: idle`; the client plays `agent_audio` in arrival
order and renders `agent_text` as it streams.

---
---

## LAYER 2: Input Pipeline (Speech Processing)

### 2.1 Component: LiveKit Agents Framework (Voice Real-Time Shell)

**Purpose**: Manage real-time WebRTC audio streams, VAD, STT, and barge-in detection  
**Library**: `livekit-agents`, plus local plugins (Silero VAD, Moonshine STT)  
**Service Port**: 7880 (SFU) / 8081 (agent)  

**Required: self-hosted LiveKit SFU server**
LiveKit Agents needs a **LiveKit server** (`livekit-server`, Apache-2.0) for
WebRTC signaling/relay. It is NOT part of `livekit-agents` — install and run
it on the host:
```bash
brew install livekit
livekit-server --dev --bind 127.0.0.1 --port 7880 --keys "devkey: devsecret"
```
Configure keys in `config/settings.yaml -> livekit` and `.env` (`LIVEKIT_URL`,
`LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`). Bind to `127.0.0.1`; do not use
LiveKit Cloud — voice signaling stays local and speech audio never leaves the
machine.

**Why LiveKit Agents?**
- Handles WebRTC protocol complexity
- Built-in support for barge-in (user interruption detection)
- Streaming-friendly architecture
- Runs STT and VAD in parallel efficiently

#### Module: `backend/livekit_service/agent_runner.py`

```python
from livekit import agents
from livekit_plugins import silero  # VAD
from livekit_plugins import moonshine  # STT (if available)

class CasperLiveKitAgent:
    """
    LiveKit Agent that wraps our Casper orchestration logic
    Handles real-time audio streams from browser/client
    """
    
    def __init__(self):
        self.vad = silero.VAD()  # Voice Activity Detector
        self.stt_engine = moonshine.STT()  # Speech-to-Text
        self.orchestrator = CasperOrchestrator()  # Our LangGraph brain
        
    async def on_message(self, agent: agents.VoiceAssistantAgent, msg: str):
        """
        Called when user stops speaking (VAD + STT complete)
        
        Flow:
        1. msg = STT result (confidence already filtered)
        2. Pass to Orchestrator (Smart Router → Supervisor)
        3. Orchestrator returns response
        4. Stream response to TTS queue
        """
        confidence = msg.get("confidence", 0)
        if confidence < 0.7:
            return agent.say("Could you repeat that?")
        
        user_text = msg["text"]
        
        # Process through Casper orchestration
        response = await self.orchestrator.process_user_input(
            input_text=user_text,
            input_source="voice"
        )
        
        agent.say(response)
    
    async def on_vad_event(self, event: silero.VADEvent):
        """
        VAD Events:
        - start_of_speech: User started talking
        - end_of_speech: User finished (initiate STT)
        - confidence_update: Real-time confidence value
        
        Use this to show "listening" indicator on frontend
        """
        if event.type == "start_of_speech":
            await self.frontend.update_status("listening")
        elif event.type == "end_of_speech":
            await self.frontend.update_status("processing")
    
    async def on_barge_in(self, agent: agents.VoiceAssistantAgent):
        """
        User interrupted the agent mid-response
        
        Action: Stop TTS, clear queue, return to listening
        """
        agent.stop_tts()
        self.response_queue.clear()
        await self.frontend.update_status("listening")
        agent.say("I'm listening...")
```

#### Data Structure: LiveKit Message Envelope

```python
@dataclass
class LiveKitAudioMessage:
    """Message wrapper for audio data flowing through LiveKit"""
    message_id: str  # UUID
    timestamp: int  # Unix timestamp in ms
    source: str  # "user" or "agent"
    content_type: str  # "audio" or "text"
    audio_chunk: Optional[AudioChunk] = None
    text_content: Optional[str] = None
    vad_event: Optional[str] = None  # "start_of_speech" | "end_of_speech"
    confidence: Optional[float] = None  # STT confidence (0-1)
    
    def to_bytes(self) -> bytes:
        """Serialize for WebSocket transmission"""
        return json.dumps(self.__dict__).encode('utf-8')
```

### 2.2 Component: openWakeWord Listener

**Purpose**: Always-on wake phrase detection with < 1% CPU  
**Library**: `openwakeword`  
**Model**: Custom phrase ("Hey Jarvis") with sensitivity tuning  

#### Module: `backend/audio_processors/wake_word_detector.py`

```python
import openwakeword
import numpy as np
from collections import deque

class WakeWordDetector:
    """
    Lightweight wake word listener running in background
    Only activates heavier components on positive detection
    """
    
    def __init__(self, custom_phrase: str = "Hey Jarvis", sensitivity: float = 0.85):
        self.phrase = custom_phrase
        self.sensitivity = sensitivity
        self.model = openwakeword.Model(phrase=custom_phrase)
        
        # Ring buffer for audio (5 seconds @ 16kHz = 80K samples)
        self.audio_buffer = deque(maxlen=80000)
        self.frame_size = 512  # Process every 512 samples (~32ms)
        self.sample_rate = 16000
        
    async def process_audio_stream(self, pcm_chunks: AsyncIterator[np.ndarray]):
        """
        Continuously process incoming audio looking for wake phrase
        
        Pseudo-code:
        1. Buffer incoming PCM chunks
        2. Every 512 samples, run inference
        3. Get prediction score (0-1)
        4. If score > sensitivity threshold, emit wake event
        5. Otherwise, discard and continue listening
        """
        async for chunk in pcm_chunks:
            self.audio_buffer.extend(chunk)
            
            if len(self.audio_buffer) >= self.frame_size:
                frame = np.array(list(self.audio_buffer)[-self.frame_size:], dtype=np.float32)
                
                # Inference
                score = self.model.predict(frame)  # Returns (0.0, 1.0)
                
                if score > self.sensitivity:
                    logger.info(f"Wake word detected! Score: {score:.3f}")
                    await self._emit_wake_event()
                    # Pause wake word detection until response complete
                    await self._pause_detection()
    
    async def _emit_wake_event(self):
        """Signal to orchestrator that system should activate"""
        event = {
            "type": "wake_word_detected",
            "timestamp": time.time(),
            "phrase": self.phrase,
            "confidence": self.model.confidence
        }
        await event_bus.publish("system_activated", event)
    
    async def _pause_detection(self, duration_sec: float = 30):
        """Temporarily disable wake word detection to avoid re-triggering"""
        self.model.pause()
        await asyncio.sleep(duration_sec)
        self.model.resume()
```

#### Performance Characteristics

| Metric | Value |
|--------|-------|
| CPU Usage (M5 Mac) | < 1% |
| Memory Footprint | ~5-10 MB |
| Latency (Detection) | 500ms window |
| False Positive Rate | ~0.1% (tunable) |
| Model Size | ~2 MB on disk |

### 2.3 Component: Silero VAD (Voice Activity Detector)

**Purpose**: Filter background noise and detect speech boundaries  
**Library**: `silero-vad`  
**Language**: Python wrapper around ONNX model

#### Module: `backend/audio_processors/voice_activity_detector.py`

```python
import torchaudio
from silero_vad import load_silero_vad, get_speech_timestamps

class VoiceActivityDetector:
    """
    Real-time VAD using Silero model
    Reduces audio sent to expensive STT model by ~40%
    """
    
    def __init__(self, sample_rate: int = 16000, threshold: float = 0.5):
        self.sample_rate = sample_rate
        self.threshold = threshold
        self.model = load_silero_vad()
        
        # Sliding window for continuous detection
        self.window_size = int(sample_rate * 0.5)  # 500ms window
        self.audio_buffer = deque(maxlen=self.window_size)
        
    async def filter_speech(self, audio_chunk: AudioChunk) -> Optional[AudioChunk]:
        """
        Process incoming audio chunk
        
        Returns:
        - AudioChunk if speech detected
        - None if silence/noise
        
        Algorithm:
        1. Convert PCM bytes to numpy array
        2. Run Silero VAD inference
        3. Get speech_prob (0-1)
        4. If speech_prob > threshold, return chunk
        5. Otherwise, discard
        """
        # Convert bytes to tensor
        pcm_array = np.frombuffer(audio_chunk.pcm_data, dtype=np.int16).astype(np.float32) / 32768.0
        audio_tensor = torch.from_numpy(pcm_array).unsqueeze(0)
        
        # VAD inference
        speech_probs = self.model(audio_tensor, self.sample_rate).cpu().numpy()
        confidence = float(speech_probs[0])
        
        if confidence > self.threshold:
            logger.debug(f"Speech detected. Confidence: {confidence:.3f}")
            audio_chunk.confidence = confidence
            return audio_chunk
        else:
            logger.debug(f"Silence/noise. Confidence: {confidence:.3f}")
            return None
    
    async def detect_speech_boundaries(self, audio_chunks: List[AudioChunk]):
        """
        Find start and end indices of speech in audio stream
        
        Returns: (start_idx, end_idx) for trimming silence
        
        Useful for:
        - Trimming leading/trailing silence
        - Detecting multiple speech segments (pauses)
        """
        pcm_array = np.concatenate([
            np.frombuffer(chunk.pcm_data, dtype=np.int16) 
            for chunk in audio_chunks
        ]).astype(np.float32) / 32768.0
        
        audio_tensor = torch.from_numpy(pcm_array).unsqueeze(0)
        
        # Get speech timestamps
        timestamps = get_speech_timestamps(
            audio_tensor,
            self.model,
            sampling_rate=self.sample_rate,
            threshold=self.threshold
        )
        
        if timestamps:
            return timestamps[0]['start'], timestamps[-1]['end']
        return None
```

#### Time Complexity Analysis

| Operation | Complexity | Time (16kHz Audio) |
|-----------|------------|-------------------|
| Process 100ms chunk | O(n) | ~30ms (CPU-bound) |
| Detect boundaries | O(n log n) | ~50ms for 10s audio |
| Memory per chunk | O(n) | ~32 KB |

### 2.4 Component: Moonshine v2 Speech-to-Text Engine

**Purpose**: Convert audio to text with high accuracy  
**Library**: `faster-whisper` (optimized Moonshine) or `nemo-asr`  
**Model**: `moonshine-v2` quantized to int8

#### Module: `backend/audio_processors/speech_to_text.py`

```python
from faster_whisper import WhisperModel
import numpy as np

class SpeechToTextEngine:
    """
    Local STT using Moonshine v2
    Typical latency: first token ≤ 500ms for 5-10 second audio
    """
    
    def __init__(self, model_name: str = "moonshine-v2", compute_type: str = "int8"):
        self.model = WhisperModel(
            model_name,
            device="cpu",  # Apple Silicon native
            compute_type=compute_type,  # int8 for speed
            cpu_threads=4,  # Leave cores for other processes
            download_root="/data/models"
        )
        self.language = "en"
        
    async def transcribe(self, audio_chunk: AudioChunk, return_confidence: bool = True):
        """
        Convert audio chunk to text
        
        Returns:
        {
            "text": "hello world",
            "confidence": 0.98,
            "duration": 2.5,
            "language": "en"
        }
        """
        pcm_array = np.frombuffer(audio_chunk.pcm_data, dtype=np.int16).astype(np.float32) / 32768.0
        
        # Inference
        segments, info = self.model.transcribe(
            audio_pcm=pcm_array,
            language=self.language,
            beam_size=5,
            word_level_timestamps=True,
            condition_on_previous_text=False
        )
        
        # Aggregate segments
        full_text = " ".join([seg.text for seg in segments])
        avg_confidence = np.mean([seg.confidence for seg in segments])
        
        return {
            "text": full_text.strip(),
            "confidence": avg_confidence,
            "duration": info.duration,
            "language": info.language,
            "word_timestamps": [
                {"word": seg.text, "start": seg.start, "end": seg.end}
                for seg in segments
            ]
        }
    
    async def stream_transcribe(self, audio_chunks: AsyncIterator[AudioChunk]):
        """
        Streaming STT for real-time transcription
        (Advanced: buffer until silence, then transcribe)
        
        Pseudo-code:
        1. Buffer audio chunks until VAD detects end-of-speech
        2. Concatenate buffered audio
        3. Run transcribe() once
        4. Yield results
        """
        buffered_chunks = []
        
        async for chunk in audio_chunks:
            buffered_chunks.append(chunk)
            
            # Check if speech ended (heuristic: 1 second of silence)
            if len(buffered_chunks) > 16:  # 1.6 seconds buffered
                result = await self.transcribe(buffered_chunks[-1])
                if result["confidence"] > 0.7:
                    yield result
                    buffered_chunks = []
```

#### Error Handling in STT

```python
class STTError(Exception):
    """Base class for STT errors"""
    pass

class STTConfidenceLowError(STTError):
    """Transcription confidence below threshold"""
    error_code = "STT_CONFIDENCE_LOW_001"
    
    def __init__(self, confidence: float, threshold: float = 0.7):
        self.confidence = confidence
        self.threshold = threshold
        self.message = f"STT confidence {confidence:.2f} below threshold {threshold}"

class STTTimeoutError(STTError):
    """Transcription inference timed out"""
    error_code = "STT_TIMEOUT_002"

class STTNoSpeechDetectedError(STTError):
    """No speech detected in audio"""
    error_code = "STT_NO_SPEECH_003"

# Usage
try:
    result = await stt_engine.transcribe(audio_chunk)
except STTConfidenceLowError as e:
    logger.warning(f"Low confidence transcription: {e.message}")
    # Fallback: Ask user to repeat
    return {"action": "prompt_repeat", "message": "Could you repeat that?"}
```

---

## LAYER 3: NLP/NLU Processing

**Purpose**: Semantic understanding of transcribed text  
**Distinct From**: STT (which only spells out sounds)

### 3.1 Component: Intent Extractor

**Purpose**: Classify what the user wants to do  
**Technology**: spaCy + transformers (DistilBERT or similar)  
**Model Size**: ~200MB

#### Module: `backend/nlp/intent_extractor.py`

```python
import spacy
from transformers import pipeline

class IntentExtractor:
    """
    Extracts user intent from transcribed text
    
    Supported intents:
    - create_file
    - write_code
    - research_topic
    - browser_automation
    - os_control
    - general_qa
    - preference_update
    """
    
    def __init__(self):
        # Load pre-trained models
        self.nlp = spacy.load("en_core_web_sm")
        self.zero_shot_classifier = pipeline(
            "zero-shot-classification",
            model="facebook/bart-large-mnli"
        )
        
        self.intent_labels = [
            "create_file",
            "write_code", 
            "research_topic",
            "browser_automation",
            "os_control",
            "general_qa",
            "preference_update",
            "no_intent"  # Fallback
        ]
    
    async def extract(self, text: str) -> IntentResult:
        """
        Classify text into intent categories
        
        Returns:
        {
            "primary_intent": "write_code",
            "confidence": 0.92,
            "secondary_intents": [
                {"intent": "research_topic", "confidence": 0.15}
            ],
            "reasoning": "User used keyword 'write', 'Python', 'function'"
        }
        """
        # Keyword-based fast path
        fast_intent = self._keyword_match(text)
        if fast_intent.confidence > 0.95:
            return fast_intent
        
        # Transformer-based classification
        result = self.zero_shot_classifier(
            text,
            self.intent_labels,
            multi_class=True  # Allow multiple intents
        )
        
        # Build response
        return IntentResult(
            primary_intent=result["labels"][0],
            confidence=float(result["scores"][0]),
            secondary_intents=[
                {"intent": result["labels"][i], "confidence": float(result["scores"][i])}
                for i in range(1, min(3, len(result["labels"])))
                if result["scores"][i] > 0.1
            ],
            reasoning=self._generate_reasoning(text, result["labels"][0])
        )
    
    def _keyword_match(self, text: str) -> Optional[IntentResult]:
        """Fast keyword-based intent matching"""
        text_lower = text.lower()
        
        keyword_rules = {
            "write_code": ["write", "function", "class", "python", "javascript", "code"],
            "research_topic": ["what", "why", "how", "tell", "about", "research", "find"],
            "browser_automation": ["click", "open", "visit", "navigate", "search"],
            "os_control": ["volume", "brightness", "open", "launch", "application"],
            "create_file": ["create", "make", "new", "file", "document"]
        }
        
        for intent, keywords in keyword_rules.items():
            if any(kw in text_lower for kw in keywords):
                return IntentResult(
                    primary_intent=intent,
                    confidence=0.85,  # Heuristic confidence
                    reasoning=f"Matched keywords: {[kw for kw in keywords if kw in text_lower]}"
                )
        
        return None
```

#### Data Structure: Intent Result

```python
@dataclass
class IntentResult:
    """Output of intent extraction"""
    primary_intent: str  # Main intent category
    confidence: float  # 0.0-1.0
    secondary_intents: List[Dict[str, Union[str, float]]] = field(default_factory=list)
    reasoning: str = ""  # Explanation for decision
    raw_text: str = ""
    
    def to_dict(self) -> dict:
        return {
            "primary_intent": self.primary_intent,
            "confidence": self.confidence,
            "secondary_intents": self.secondary_intents,
            "reasoning": self.reasoning
        }
```

### 3.2 Component: Entity Recognizer (NER)

**Purpose**: Extract named entities (variables, file names, frameworks, etc.)  
**Technology**: spaCy NER + custom entity patterns  

#### Module: `backend/nlp/entity_recognizer.py`

```python
import spacy
from spacy.matcher import PhraseMatcher, Matcher

class EntityRecognizer:
    """
    Extract entities from user input
    
    Entity types:
    - FILE_NAME: "index.html"
    - FILE_PATH: "/Users/rishi/projects"
    - PROGRAMMING_LANGUAGE: "Python", "JavaScript"
    - FRAMEWORK: "React", "Tailwind"
    - VARIABLE_NAME: "user_id", "config"
    - NUMBER: "5", "1000"
    """
    
    def __init__(self):
        self.nlp = spacy.load("en_core_web_sm")
        
        # Add custom entity recognizer
        if "entity_ruler" not in self.nlp.pipe_names:
            ruler = self.nlp.add_pipe("entity_ruler", before="ner")
            ruler.add_patterns([
                {"label": "PROGRAMMING_LANGUAGE", "pattern": "Python"},
                {"label": "PROGRAMMING_LANGUAGE", "pattern": "JavaScript"},
                {"label": "PROGRAMMING_LANGUAGE", "pattern": "TypeScript"},
                {"label": "FRAMEWORK", "pattern": "React"},
                {"label": "FRAMEWORK", "pattern": "Tailwind"},
                {"label": "FRAMEWORK", "pattern": "Vue"},
                # ... more patterns
            ])
        
        self.phrase_matcher = PhraseMatcher(self.nlp.vocab)
        self.pattern_matcher = Matcher(self.nlp.vocab)
    
    async def extract(self, text: str) -> EntityExtractionResult:
        """
        Extract entities from text
        
        Returns:
        {
            "entities": [
                {"text": "Python", "label": "PROGRAMMING_LANGUAGE", "start": 10, "end": 16},
                {"text": "index.html", "label": "FILE_NAME", "start": 40, "end": 50}
            ],
            "confidence": 0.88
        }
        """
        doc = self.nlp(text)
        
        entities = []
        for ent in doc.ents:
            entities.append({
                "text": ent.text,
                "label": ent.label_,
                "start": ent.start_char,
                "end": ent.end_char
            })
        
        return EntityExtractionResult(
            entities=entities,
            confidence=self._calculate_confidence(entities),
            raw_text=text
        )
    
    def _calculate_confidence(self, entities: List[dict]) -> float:
        """
        Estimate confidence of entity extraction
        Based on entity type certainty
        """
        if not entities:
            return 1.0  # High confidence if no entities found
        
        avg_confidence = np.mean([0.9 for _ in entities])  # Placeholder
        return min(avg_confidence, 0.99)
```

#### JSON Schema: Entity Extraction Result

```json
{
  "type": "object",
  "title": "EntityExtractionResult",
  "properties": {
    "entities": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "text": {"type": "string"},
          "label": {
            "type": "string",
            "enum": ["FILE_NAME", "FILE_PATH", "PROGRAMMING_LANGUAGE", "FRAMEWORK", "VARIABLE_NAME", "NUMBER"]
          },
          "start": {"type": "integer"},
          "end": {"type": "integer"}
        }
      }
    },
    "confidence": {"type": "number", "minimum": 0, "maximum": 1}
  }
}
```

### 3.3 Component: Context Linker

**Purpose**: Connect user input to historical context and preferences  
**Data Source**: ChromaDB + SQLite preferences  

#### Module: `backend/nlp/context_linker.py`

```python
class ContextLinker:
    """
    Link current user input to historical context
    
    Questions answered:
    - "Write that function we discussed" → What function? (retrieve from history)
    - "Use my preferred framework" → What's the user's preference? (retrieve from DB)
    - "What did I research yesterday?" → Query ChromaDB for past queries
    """
    
    def __init__(self, chroma_client, sqlite_conn, entity_recognizer=None):
        self.chroma = chroma_client
        self.db = sqlite_conn
        self.entity_recognizer = entity_recognizer or EntityRecognizer()
        
    async def enrich_context(self, text: str, user_id: str) -> ContextEnrichedResult:
        """
        Retrieve relevant historical context for current input
        
        Returns:
        {
            "user_preferences": {...},
            "relevant_past_queries": [...],
            "related_files": [...],
            "context_vectors": [...]
        }
        """
        # Step 1: Get user preferences from SQLite
        prefs = self._query_user_preferences(user_id)
        
        # Step 2: Search ChromaDB for semantically similar past interactions
        similar_past = await self.chroma.query(
            query_texts=[text],
            n_results=5
        )
        
        # Step 3: Link entities to past mentions
        entity_links = await self._link_entities(text, user_id)
        
        return ContextEnrichedResult(
            user_preferences=prefs,
            relevant_past_queries=similar_past,
            entity_references=entity_links,
            confidence=0.85
        )
    
    def _query_user_preferences(self, user_id: str) -> dict:
        """Fetch user preferences from SQLite"""
        cursor = self.db.cursor()
        result = cursor.execute(
            "SELECT preference_key, preference_value FROM user_profile WHERE user_id = ?",
            (user_id,)
        ).fetchall()
        
        return {key: value for key, value in result}
    
    async def _link_entities(self, text: str, user_id: str) -> List[dict]:
        """
        For each entity, find references in past interactions
        E.g., "index.html" → Past queries that mentioned "index.html"
        """
        entities = await self.entity_recognizer.extract(text)
        links = []
        
        for entity in entities["entities"]:
            past_refs = self.chroma.query(
                query_texts=[entity["text"]],
                n_results=3
            )
            links.append({
                "entity": entity,
                "past_references": past_refs
            })
        
        return links
```

---

## LAYER 4: Smart Router (Pre-Filter / Traffic Controller)

**Purpose**: Lightweight, ultra-fast filtering before heavier LLM routing  
**Latency Target**: < 50ms  
**Computation**: Pure Python regex + simple rules (no ML models)

### 4.1 Component: Smart Router Core

**Purpose**: Route simple commands vs. complex tasks  
**Decision Tree**: Regex rules → Heuristic scoring → Route or escalate

#### Module: `backend/routing/smart_router.py`

```python
import re
from enum import Enum
from dataclasses import dataclass

class CommandRoute(Enum):
    """Routing destinations"""
    DIRECT_EXECUTION = "direct"  # Execute immediately
    SUPERVISOR = "supervisor"    # Send to DeepSeek reasoning
    EXTERNAL_API = "external"    # Call external API
    PROMPT_USER = "prompt"       # Ask for clarification

@dataclass
class RouterDecision:
    """Output from Smart Router"""
    route: CommandRoute
    confidence: float  # 0.0-1.0
    reasoning: str
    agent_type: Optional[str] = None  # Which agent to use
    parameters: dict = field(default_factory=dict)  # Route parameters
    resolved: bool = True  # True if pre-filter settled the route

class SmartRouter:
    """
    Lightning-fast pre-filter router
    Handles ~80% of requests without activating heavy LLMs
    """
    
    def __init__(self):
        # Compile regex patterns for fast matching
        self.patterns = {
            "os_control": [
                re.compile(r"(volume|brightness|sleep|shutdown|lock|unlock)", re.I),
                re.compile(r"(play|pause|stop|next|previous)(\s+music)?", re.I),
                re.compile(r"(open|launch|close)(\s+application)?", re.I)
            ],
            "simple_search": [
                re.compile(r"(what is|who is|define)\s+(.+)", re.I),
                re.compile(r"^(time|weather|news)", re.I)
            ],
            "browser_control": [
                re.compile(r"(open|click|type|search).*in\s+(browser|firefox|chrome)", re.I),
                re.compile(r"(go to|visit|navigate to)\s+(http|www)", re.I)
            ]
        }
    
    async def prefilter(self, user_text: str) -> RouterDecision:
        """
        Ultra-cheap regex pre-filter. No models are loaded.

        Resolves ~80% of requests (direct OS control, simple search,
        browser control) with zero ML overhead. If nothing matches,
        returns an "unresolved" decision so the caller escalates to NLU.
        """
        for category, patterns in self.patterns.items():
            for pattern in patterns:
                match = pattern.search(user_text)
                if match:
                    logger.info(f"Smart Router pre-filter matched: {category}")
                    return await self._handle_pattern_match(category, match, user_text)

        return RouterDecision(
            route=CommandRoute.SUPERVISOR,
            confidence=0.3,
            reasoning="No pre-filter pattern matched; escalating to NLU",
            resolved=False,
        )

    async def route(self, user_text: str, intent_result: IntentResult, entity_result: EntityExtractionResult) -> RouterDecision:
        """
        Make routing decision based on text, intent, and entities
        
        Pseudo-algorithm:
        1. Check if text matches any "direct execution" patterns (cheap pre-filter)
        2. If match: Extract parameters, return DIRECT_EXECUTION route
        3. Else if match "simple search" pattern: Return EXTERNAL_API route
        4. Else if intent confidence > 0.9 AND no ambiguity: Return SUPERVISOR route
        5. Else: Return PROMPT_USER (ask for clarification)
        """
        
        # Step 1: Try pattern matching against high-confidence rules
        pre = await self.prefilter(user_text)
        if pre.resolved:
            return pre
        
        # Step 2: Check intent confidence
        if intent_result.confidence > 0.9:
            # High confidence, send to Supervisor
            return RouterDecision(
                route=CommandRoute.SUPERVISOR,
                confidence=intent_result.confidence,
                reasoning=f"High confidence intent: {intent_result.primary_intent}",
                agent_type=intent_result.primary_intent
            )
        
        elif intent_result.confidence > 0.7:
            # Medium confidence, might need clarification
            return RouterDecision(
                route=CommandRoute.PROMPT_USER,
                confidence=intent_result.confidence,
                reasoning=f"Ambiguous intent. Did you mean {intent_result.primary_intent}?"
            )
        
        else:
            # Low confidence, escalate
            return RouterDecision(
                route=CommandRoute.SUPERVISOR,
                confidence=intent_result.confidence,
                reasoning="Unclear intent. Escalating to Supervisor for reasoning."
            )
    
    async def _handle_pattern_match(self, category: str, match, user_text: str) -> RouterDecision:
        """
        Process pattern match and extract parameters
        """
        if category == "os_control":
            command = match.group(1).lower()
            return RouterDecision(
                route=CommandRoute.DIRECT_EXECUTION,
                confidence=0.95,
                reasoning=f"Direct OS control: {command}",
                agent_type="os_control",
                parameters={"command": command, "text": user_text}
            )
        
        elif category == "simple_search":
            query = match.group(2) if len(match.groups()) > 1 else user_text
            return RouterDecision(
                route=CommandRoute.EXTERNAL_API,
                confidence=0.90,
                reasoning=f"Simple search query",
                agent_type="search",
                parameters={"query": query}
            )
        
        # ... handle other categories
        
        return RouterDecision(
            route=CommandRoute.SUPERVISOR,
            confidence=0.5,
            reasoning="Pattern matched but uncertain handler"
        )
```

### 4.2 Component: Direct Execution Handler (OS Control)

**Purpose**: Execute simple OS commands without LLM  
**Technology**: AppleScript via subprocess  

#### Module: `backend/routing/direct_executor.py`

```python
import subprocess
from typing import Dict, Any

class DirectExecutor:
    """
    Execute simple commands directly without LLM reasoning
    
    Supported commands:
    - Volume control
    - Brightness control  
    - Application launch/close
    - Sleep/wake
    """
    
    async def execute(self, command: str, parameters: Dict[str, Any]) -> CommandResult:
        """
        Execute command and return result
        
        Returns:
        {
            "success": True,
            "output": "Volume set to 50%",
            "duration_ms": 120
        }
        """
        start_time = time.time()
        
        try:
            if command == "volume":
                result = await self._control_volume(parameters)
            elif command == "brightness":
                result = await self._control_brightness(parameters)
            elif command == "launch_app":
                result = await self._launch_app(parameters)
            else:
                result = CommandResult(
                    success=False,
                    error="Unknown command",
                    error_code="ROUTER_EXECUTION_002"
                )
            
            result.duration_ms = (time.time() - start_time) * 1000
            return result
            
        except Exception as e:
            logger.error(f"Direct execution failed: {e}")
            return CommandResult(
                success=False,
                error=str(e),
                error_code="ROUTER_EXECUTION_002"
            )
    
    async def _control_volume(self, params: dict) -> CommandResult:
        """Control system volume via AppleScript"""
        level = int(params.get("level", 50))  # 0-100 (coerce to int: prevents injection)
        direction = params.get("direction")  # "up" or "down"

        # Build the script body and pass it as a single argument — NEVER shell=True.
        if direction == "up":
            script = "set volume output volume ((output volume of (get volume settings)) + 10)"
        elif direction == "down":
            script = "set volume output volume ((output volume of (get volume settings)) - 10)"
        else:
            script = f"set volume output volume {level}"

        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode == 0:
                return CommandResult(
                    success=True,
                    output=f"Volume set to {level}%"
                )
            else:
                return CommandResult(
                    success=False,
                    error=result.stderr,
                    error_code="ROUTER_EXECUTION_002"
                )
        except subprocess.TimeoutExpired:
            return CommandResult(
                success=False,
                error="Volume control timed out",
                error_code="ROUTER_EXECUTION_002"
            )
```

#### Time Complexity

| Operation | Complexity |
|-----------|-----------|
| Pattern matching (20 rules) | O(20) = O(1) |
| Intent extraction | O(1) (cache pre-compiled patterns) |
| Route decision | O(1) |
| OS command execution | O(1) per subprocess call |

---

## LAYER 5: Orchestration (LangGraph + LiveKit Integration)

**Purpose**: Main orchestration brain coordinating all agents and state  
**Framework**: LangGraph (state machine graph)  
**Coordinator**: Supervisor Agent (Qwen3-8B)

### 5.1 Component: LangGraph Orchestrator

**Purpose**: State machine managing agent lifecycle  
**State Management**: Immutable state with transitions

#### Module: `backend/orchestration/graph_orchestrator.py`

```python
from langgraph.graph import StateGraph, END
from typing import TypedDict, List, Dict, Optional, Annotated
from operator import add

class CasperState(TypedDict, total=False):
    """
    Global execution state for Casper orchestration
    Immutable state transitions via LangGraph
    """
    # Input
    user_input: str  # Cleaned text from STT
    input_source: str  # "voice" | "text" | "api"
    input_timestamp: float  # Unix timestamp
    
    # Context & Memory
    chat_history: Annotated[list, add]  # Append-only chat history
    user_profile: dict  # User preferences from SQLite
    retrieved_context: List[str]  # RAG results from ChromaDB
    
    # Routing Decision
    router_decision: dict  # Output from Smart Router
    intent: str  # Classified intent
    intent_confidence: float
    entities: List[dict]  # Named entity extraction
    
    # Active Agent
    current_agent: Optional[str]  # "research" | "coding" | "browser" | "os_control"
    agent_task: str  # Description of task
    self_correction_attempts: int  # Counter for error recovery
    
    # Agent Response
    agent_output: str  # Raw output from agent
    agent_artifacts: List[dict]  # Files, screenshots, etc.
    
    # Final Response
    final_response: str  # Text response for TTS
    response_confidence: float
    
    # Execution Metadata
    execution_trace: List[dict]  # Timing and event log
    error_context: Optional[str]  # Error message if occurred
    error_code: Optional[str]  # Hierarchical error code
    
    # Resource Management
    models_in_memory: List[str]  # Currently loaded LLMs
    estimated_ram_mb: int  # RAM usage estimate

class CasperOrchestrator:
    """
    Main orchestration engine coordinating all Casper components
    """
    
    def __init__(self, config: OrchestratorConfig):
        self.config = config
        self.graph = self._build_graph()
        self.memory_manager = MemoryManager()
        self.state_store = StateStore()  # Persistent state storage
        
    def _build_graph(self) -> StateGraph:
        """
        Build LangGraph state machine
        
        Graph structure:
        START
          ↓
        [receive_input]
          ↓
        [smart_router]
          ├─→ [direct_execute] → [format_response] → END
          ├─→ [prompt_user] → END
          └─→ [supervisor_agent]
              ├─→ [research_agent] → [format_response] → END
              ├─→ [coding_agent]
              │   ├─→ [self_correction_loop] → [coding_agent] (if error)
              │   └─→ [format_response] → END
              ├─→ [browser_agent] → [format_response] → END
              └─→ [rag_retrieval] → [format_response] → END
        """
        
        graph = StateGraph(CasperState)
        
        # Add nodes
        graph.add_node("receive_input", self._receive_input)
        graph.add_node("smart_router", self._smart_router)
        graph.add_node("direct_execute", self._direct_execute)
        graph.add_node("supervisor_agent", self._supervisor_agent)
        graph.add_node("research_agent", self._research_agent)
        graph.add_node("coding_agent", self._coding_agent)
        graph.add_node("browser_agent", self._browser_agent)
        graph.add_node("rag_retrieval", self._rag_retrieval)
        graph.add_node("self_correction", self._self_correction)
        graph.add_node("format_response", self._format_response)
        
        # Add edges
        graph.add_edge("START", "receive_input")
        graph.add_edge("receive_input", "smart_router")
        
        # Conditional edges from Smart Router
        graph.add_conditional_edges(
            "smart_router",
            self._router_decision_fn,
            {
                "direct_execute": "direct_execute",
                "supervisor": "supervisor_agent",
                "prompt": "format_response"
            }
        )
        
        graph.add_edge("direct_execute", "format_response")
        
        # Supervisor routes to agents
        graph.add_conditional_edges(
            "supervisor_agent",
            self._agent_selection_fn,
            {
                "research": "research_agent",
                "coding": "coding_agent",
                "browser": "browser_agent",
                "rag": "rag_retrieval",
                "default": "format_response"
            }
        )
        
        # Coding agent error recovery loop
        graph.add_edge("coding_agent", "self_correction")
        graph.add_conditional_edges(
            "self_correction",
            self._error_recovery_fn,
            {
                "retry": "coding_agent",
                "proceed": "format_response",
                "fail": "format_response"
            }
        )
        
        graph.add_edge("research_agent", "format_response")
        graph.add_edge("browser_agent", "format_response")
        graph.add_edge("rag_retrieval", "format_response")
        graph.add_edge("format_response", "END")
        
        return graph.compile()
    
    async def process_user_input(self, input_text: str, input_source: str = "voice"):
        """
        Main entry point: process user input through full pipeline
        
        Returns:
        {
            "response": "Here's the Python function...",
            "confidence": 0.92,
            "execution_time_ms": 2345,
            "artifacts": [...]
        }
        """
        start_time = time.time()
        
        # Initialize state
        initial_state: CasperState = {
            "user_input": input_text,
            "input_source": input_source,
            "input_timestamp": time.time(),
            "chat_history": [],
            "execution_trace": [],
            "models_in_memory": [],
            "estimated_ram_mb": 0
        }
        
        # Run graph
        try:
            final_state = await self.graph.ainvoke(initial_state)
            
            execution_time = (time.time() - start_time) * 1000
            
            return {
                "response": final_state.get("final_response", ""),
                "confidence": final_state.get("response_confidence", 0.5),
                "execution_time_ms": execution_time,
                "artifacts": final_state.get("agent_artifacts", []),
                "trace": final_state.get("execution_trace", [])
            }
            
        except Exception as e:
            logger.error(f"Orchestration failed: {e}", exc_info=True)
            return {
                "response": "I encountered an error processing your request.",
                "confidence": 0.0,
                "error": str(e),
                "error_code": "ORCH_STATE_INVALID_001"
            }
    
    async def _receive_input(self, state: CasperState) -> Dict:
        """
        Node: Receive and prepare input for processing
        
        Actions:
        1. Validate input
        2. Retrieve user context
        3. Query memory for similar past inputs
        """
        logger.info(f"Received input: {state['user_input'][:100]}...")
        
        # Get user preferences
        user_prefs = await self.state_store.get_user_preferences()
        
        # Get similar past queries from ChromaDB
        similar_queries = await self.memory_manager.search_chroma(
            query=state["user_input"],
            n_results=3
        )
        
        return {
            "user_profile": user_prefs,
            "retrieved_context": similar_queries
        }
    
    async def _smart_router(self, state: CasperState) -> Dict:
        """
        Node: Smart Router decision

        Actions:
        1. Run the CHEAP regex pre-filter FIRST (~80% of requests resolved here)
        2. Only on escalation: run heavy NLU (intent + entity extraction)
        3. Make routing decision
        """
        # 1. Cheap pre-filter: pure regex, no models loaded
        pre_decision = await smart_router.prefilter(state["user_input"])
        if pre_decision.resolved:
            logger.info(f"Smart Router resolved via pre-filter: {pre_decision.route}")
            return {
                "intent": pre_decision.intent or "direct",
                "intent_confidence": pre_decision.confidence,
                "entities": [],
                "router_decision": pre_decision.to_dict()
            }

        # 2. Escalation only: heavy NLP models
        intent_result = await intent_extractor.extract(state["user_input"])
        entity_result = await entity_recognizer.extract(state["user_input"])

        router_decision = await smart_router.route(
            state["user_input"],
            intent_result,
            entity_result
        )

        logger.info(f"Smart Router decision: {router_decision.route.value}")

        return {
            "intent": intent_result.primary_intent,
            "intent_confidence": intent_result.confidence,
            "entities": entity_result.entities,
            "router_decision": router_decision.to_dict()
        }
    
    async def _supervisor_agent(self, state: CasperState) -> Dict:
        """
        Node: Supervisor Agent (Qwen3-8B) decides which agent to activate
        
        Actions:
        1. Load Qwen3-8B model
        2. Assemble context for reasoning
        3. Call model with function calling
        4. Extract tool selection
        5. Unload model
        """
        logger.info("Activating Supervisor Agent (Qwen3-8B)...")
        
        # Load model
        await self.memory_manager.load_model("qwen3:8b")
        
        # Prepare context (system prompt from config/system_prompts.json)
        supervisor_context = self._assemble_supervisor_context(state)
        supervisor_cfg = json.load(open("config/system_prompts.json"))["supervisor"]
        
        # Call Ollama
        response = await self._call_ollama(
            model="qwen3:8b",
            messages=[{
                "role": "system",
                "content": supervisor_cfg["system_prompt"],
            }, {
                "role": "user",
                "content": supervisor_context
            }],
            tools=SUPERVISOR_TOOLS,  # Functions available to supervisor
            temperature=supervisor_cfg.get("temperature", 0.7),
            max_tokens=supervisor_cfg.get("max_tokens", 4096)
        )
        
        # Extract tool selection
        tool_calls = self._parse_tool_calls(response)
        selected_agent = tool_calls[0]["name"] if tool_calls else None
        
        # Unload model to free RAM
        await self.memory_manager.unload_model("qwen3:8b", keep_alive=0)
        
        logger.info(f"Supervisor selected agent: {selected_agent}")
        
        return {
            "current_agent": selected_agent,
            "agent_task": state["user_input"],
            "self_correction_attempts": 0
        }
    
    async def _research_agent(self, state: CasperState) -> Dict:
        """Research Agent Node (handled in Layer 6)"""
        pass
    
    async def _coding_agent(self, state: CasperState) -> Dict:
        """Coding Agent Node (handled in Layer 6)"""
        pass
    
    async def _browser_agent(self, state: CasperState) -> Dict:
        """Browser Agent Node (handled in Layer 6)"""
        pass
    
    async def _format_response(self, state: CasperState) -> Dict:
        """
        Node: Format agent output as conversational response
        
        Actions:
        1. Take agent_output
        2. Structure for TTS
        3. Add user-friendly language
        4. Attach artifacts
        """
        response = state.get("agent_output", "")
        
        # Polish for conversation
        polished = f"Based on my analysis, {response}"
        
        return {
            "final_response": polished,
            "response_confidence": state.get("intent_confidence", 0.7)
        }
    
    def _router_decision_fn(self, state: CasperState) -> str:
        """
        Conditional edge: Route based on Smart Router decision
        """
        decision = state.get("router_decision", {})
        route = decision.get("route", "supervisor")
        
        if route == "direct":
            return "direct_execute"
        elif route == "prompt":
            return "prompt"
        else:
            return "supervisor"
    
    def _agent_selection_fn(self, state: CasperState) -> str:
        """
        Conditional edge: Select agent based on Supervisor decision
        """
        agent = state.get("current_agent", "default")
        return agent.lower() if agent else "default"
    
    def _error_recovery_fn(self, state: CasperState) -> str:
        """
        Conditional edge: Handle coding agent errors
        
        Logic:
        - If error AND attempts < 3: retry
        - Else: proceed with best effort
        """
        if state.get("error_context") and state.get("self_correction_attempts", 0) < 3:
            return "retry"
        else:
            return "proceed"
```

#### Supervisor System Prompt

> Prompts live in `config/system_prompts.json` (the source of truth) — the
> LLD keeps only an illustrative excerpt. Load via:
> `json.load(open("config/system_prompts.json"))["supervisor"]["system_prompt"]`.
>
> ```json
> {
>   "supervisor": {
>     "persona": "Jarvis",
>     "system_prompt": "You are Casper, an intelligent local AI assistant. Route incoming requests to the correct specialist agent, reason carefully before acting, and always respect the 16GB memory budget by unloading inactive models.",
>     "max_tokens": 4096,
>     "temperature": 0.7
>   }
> }
> ```

```python
SUPERVISOR_TOOLS = [
    {
        "name": "research_agent",
        "description": "Research topics using web search and synthesis",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Research query"},
                "search_depth": {"type": "string", "enum": ["quick", "thorough"]}
            }
        }
    },
    {
        "name": "coding_agent",
        "description": "Generate code, debug scripts",
        "parameters": {
            "type": "object",
            "properties": {
                "task": {"type": "string"},
                "language": {"type": "string"}
            }
        }
    },
    # ... more tools
]
```

---

## LAYER 6: Specialist Agents

*(Due to length, I'll provide the Coding Agent as the primary example)*

### 6.1 Component: Coding Agent (configurable LLM; Qwen local fallback)

> **Cloud default (2026-11-19)**: `CodeGenerator`, `SelfCorrector` and
> `ResearchAgent` now use `AgentLLM`, which selects
> `llm.agents.<role>` (Groq `openai/gpt-oss-120b` by default) or Ollama when
> configured. The sandbox, prompts and self-correction loop are unchanged; the
> pseudocode below describes the local fallback.

**Purpose**: Generate, debug, and execute Python code  
**Model**: `llm.agents.coding` (cloud default); Qwen 2.5-Coder-7B-Instruct local fallback  
**Sandbox**: Isolated subprocess execution

#### Module: `backend/agents/coding_agent.py`

```python
import subprocess
import tempfile
import sys
import asyncio
from typing import Dict, Any, Tuple

class CodingAgent:
    """
    Code generation and execution agent
    
    Workflow:
    1. Receive task description
    2. Generate code via Qwen model
    3. Write to temporary sandbox file
    4. Execute with timeout
    5. Capture output/errors
    6. If error: self-correct (loop max 3x)
    7. Return final result
    """
    
    def __init__(self):
        self.model_name = "qwen2.5-coder:7b"
        self.max_iterations = 3
        self.execution_timeout = 10  # seconds
        # Canonical sandbox root: config/settings.yaml -> sandbox.execution_root
        self.sandbox_dir = "sandbox/execution_space/temp_scripts"
        
    async def execute_task(self, task: str) -> CodingResult:
        """
        Main entry point for coding task
        
        Returns:
        {
            "success": True,
            "code": "def hello(): ...",
            "output": "Hello World",
            "iterations": 1,
            "execution_time_ms": 245
        }
        """
        start_time = time.time()
        iteration = 0
        error_context = None
        generated_code = None
        execution_result = None
        
        for iteration in range(self.max_iterations):
            logger.info(f"Coding Agent iteration {iteration + 1}/{self.max_iterations}")
            
            # Generate code
            generated_code = await self._generate_code(task, error_context)
            
            if not generated_code:
                return CodingResult(
                    success=False,
                    error="Failed to generate code",
                    error_code="AGENT_CODE_001"
                )
            
            # Execute code
            execution_result = await self._execute_code(generated_code)
            
            if execution_result.success:
                # Success!
                logger.info(f"Code execution succeeded on iteration {iteration + 1}")
                break
            else:
                # Error - prepare for self-correction
                error_context = execution_result.error
                logger.warning(f"Execution error (iteration {iteration}): {error_context[:100]}")
                
                if iteration < self.max_iterations - 1:
                    # Will retry
                    continue
                else:
                    # Out of iterations
                    break
        
        return CodingResult(
            success=execution_result.success if execution_result else False,
            code=generated_code or "",
            output=execution_result.output if execution_result else "",
            error=execution_result.error if execution_result else error_context,
            iterations=iteration + 1,
            execution_time_ms=(time.time() - start_time) * 1000
        )
    
    async def _generate_code(self, task: str, error_context: Optional[str] = None) -> str:
        """
        Generate Python code using Qwen model
        
        Prompt engineering:
        - If error_context: Include error and ask for fix
        - Always emphasize safety and readability
        """
        
        if error_context:
            prompt = f"""
The following code had an error:

```python
{error_context["previous_code"]}
```

Error: {error_context["error_message"]}

Please fix the code and generate a corrected version.
"""
        else:
            prompt = f"""
Generate clean, safe Python code for the following task:

{task}

Requirements:
- Use only built-in libraries (no pip install)
- Handle errors gracefully
- Add comments for clarity
- Write defensive code (check inputs, handle edge cases)

Output ONLY the Python code, no explanation.
"""
        
        # Call Ollama
        response = await self._call_ollama(
            model=self.model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,  # Low temp for consistency
            max_tokens=1000
        )
        
        # Extract code from response
        code = self._extract_code_from_response(response)
        return code
    
    async def _execute_code(self, code: str) -> ExecutionResult:
        """
        Execute code in isolated subprocess

        Safety measures (macOS):
        1. Write to temp file only (under sandbox/execution_space/temp_scripts)
        2. Run via `python -I` (isolated mode: stdlib-only imports, no PYTHONPATH)
        3. Set resource limits (RLIMIT_AS, RLIMIT_CPU) pre-exec
        4. start_new_session=True + process-group kill on timeout
        5. Minimal env (no HOME / shell-derived vars); cwd = sandbox root
        6. Delete temp file after run

        Returns:
        {
            "success": True|False,
            "output": "...",
            "error": "...",
            "execution_time_ms": 245
        }
        """
        start_time = time.time()
        temp_script = None
        
        try:
            # Create temp file
            with tempfile.NamedTemporaryFile(
                mode='w',
                suffix='.py',
                dir=self.sandbox_dir,
                delete=False
            ) as f:
                f.write(code)
                temp_script = f.name
            
            # Execute in isolated subprocess
            proc = subprocess.Popen(
                [sys.executable, "-I", temp_script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
                cwd=self.sandbox_dir,  # Restrict working directory
                start_new_session=True,
                preexec_fn=self._apply_limits  # RLIMIT_AS / RLIMIT_CPU
            )
            try:
                stdout, stderr = proc.communicate(timeout=self.execution_timeout)
                returncode = proc.returncode
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)  # kill children too
                proc.communicate()
                return ExecutionResult(
                    success=False,
                    error=f"Script exceeded {self.execution_timeout}s timeout",
                    error_code="AGENT_CODE_002",
                    execution_time_ms=(time.time() - start_time) * 1000
                )
            
            if returncode == 0:
                return ExecutionResult(
                    success=True,
                    output=stdout.strip(),
                    execution_time_ms=(time.time() - start_time) * 1000
                )
            else:
                return ExecutionResult(
                    success=False,
                    output=stdout.strip(),
                    error=stderr.strip(),
                    return_code=returncode,
                    execution_time_ms=(time.time() - start_time) * 1000
                )
        
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                error_code="AGENT_CODE_002",
                execution_time_ms=(time.time() - start_time) * 1000
            )
        
        finally:
            # Cleanup temp file
            if temp_script and os.path.exists(temp_script):
                os.remove(temp_script)
    
    def _extract_code_from_response(self, response: str) -> str:
        """
        Extract Python code from LLM response
        
        Handles these patterns:
        1. ``` python ... ```
        2. ``` ... ```
        3. Raw code
        """
        # Try to find code block
        code_match = re.search(r'```(?:python)?\s*\n(.*?)\n```', response, re.DOTALL)
        if code_match:
            return code_match.group(1)
        
        # Fallback: Return response as-is (hope it's code)
        return response
```

#### Data Structure: Coding Result

```python
@dataclass
class CodingResult:
    """Result from Coding Agent"""
    success: bool
    code: str  # Generated code
    output: str  # Stdout from execution
    error: Optional[str] = None
    error_code: Optional[str] = None
    iterations: int = 1
    execution_time_ms: float = 0
    
    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "code": self.code,
            "output": self.output,
            "error": self.error,
            "error_code": self.error_code,
            "iterations": self.iterations,
            "execution_time_ms": self.execution_time_ms
        }
```

---

## LAYER 7: Memory Management

### 7.1 Component: ChromaDB Vector Store

**Purpose**: Store and retrieve embeddings of chat history and context  
**Database**: Embedded `chromadb.PersistentClient` (SQLite-backed, local)  
**Embedding Model**: sentence-transformers/all-MiniLM-L6-v2 (384-dim)

> Chroma runs **embedded** (no separate server). The old
> `chroma_db_impl="duckdb+parquet"` API was removed in Chroma 0.4.x and is
> unsupported on `chromadb>=0.5` — use `chromadb.PersistentClient`.

#### Module: `src/l7_memory/chroma_manager.py`

```python
import chromadb
from chromadb.utils import embedding_functions

class ChromaManager:
    """
    Manages ChromaDB for semantic search over chat history

    Collections:
    1. chat_history: All past conversations
    2. execution_artifacts: Code, research findings, etc.
    3. user_preferences: Learned preferences
    """

    def __init__(self, persist_dir: str = "data/chroma_db"):
        self.client = chromadb.PersistentClient(
            path=persist_dir,
            settings=chromadb.config.Settings(anonymized_telemetry=False)
        )
        self.embedding_function = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="sentence-transformers/all-MiniLM-L6-v2"
        )

        # Get or create collections (embedding_function is mandatory)
        self.chat_collection = self.client.get_or_create_collection(
            name="chat_history",
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"}
        )
        self.artifacts_collection = self.client.get_or_create_collection(
            name="execution_artifacts",
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"}
        )
        self.preferences_collection = self.client.get_or_create_collection(
            name="user_preferences",
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"}
        )
    
    async def add_to_history(self, user_input: str, agent_response: str, metadata: dict):
        """
        Add user input and agent response to chat history
        
        Stores:
        {
            "user_input": "...",
            "agent_response": "...",
            "timestamp": 1692547200.123,
            "intent": "coding",
            "agent_used": "qwen2.5-coder",
            "success": True
        }
        """
        doc_id = f"chat_{int(time.time() * 1000)}"
        
        combined_text = f"User: {user_input}\nAgent: {agent_response}"
        
        self.chat_collection.add(
            ids=[doc_id],
            documents=[combined_text],
            metadatas=[metadata]
        )
        
        logger.info(f"Added to chat history: {doc_id}")
    
    async def search_similar(self, query: str, n_results: int = 5):
        """
        Search for semantically similar past interactions
        
        Returns:
        {
            "ids": [...],
            "documents": [...],
            "metadatas": [...],
            "distances": [...]
        }
        """
        results = self.chat_collection.query(
            query_texts=[query],
            n_results=n_results
        )
        
        logger.debug(f"Found {len(results['ids'][0])} similar interactions")
        return results
```

#### Database Schema (ER Diagram)

```
┌─────────────────────────┐
│    chat_history         │
├─────────────────────────┤
│ id (UUID)          ┌────┼─ Document ID
│ embedding (vec)    │    │  384-D embedding
│ user_input         │    │  User's original text
│ agent_response     │    │  Full agent response
│ timestamp          │    │  Unix timestamp
│ intent             │    │  Intent classification
│ agent_used         │    │  Which agent ran
│ success            │    │  Task success (T/F)
│ duration_ms        │    │  Execution time
│ artifacts_refs     │────┼─ References to artifacts
└─────────────────────────┘
           △
           │ (one-to-many)
           │
┌──────────────────────────────┐
│   execution_artifacts        │
├──────────────────────────────┤
│ id (UUID)                    │
│ type ("code"|"screenshot")   │
│ content (bytes)              │
│ chat_history_ref (FK)        │
│ created_at                   │
│ ttl_days (30)                │
└──────────────────────────────┘
```

---

## LAYER 8: Output Synthesis (TTS)

### 8.1 Component: Kokoro-82M Text-to-Speech

**Purpose**: Convert agent response text to speech  
**Model**: Kokoro-82M (82M parameters, optimized for Apple Silicon)  
**Voice**: af_sky (natural-sounding female voice)  
**Streaming**: Token-level streaming for low latency

#### Module: `backend/output/tts_engine.py`

```python
from kokoro import Kokoro
import sounddevice as sd
import numpy as np
import asyncio
from queue import Queue

class TTSEngine:
    """
    Streaming TTS using Kokoro-82M
    Latency: < 500ms to first audio byte
    """
    
    def __init__(self):
        self.kokoro = Kokoro(model='kokoro', voice='af_sky', lang='a')
        self.sample_rate = 24000
        self.stream = None
        self.output_queue = asyncio.Queue(maxsize=100)
        
    async def synthesize_and_stream(self, text: str):
        """
        Generate audio from text and stream to speakers
        
        Pseudo-algorithm:
        1. Start Kokoro TTS in background
        2. As audio chunks arrive, queue them
        3. Pull from queue on another thread, play
        4. If user interrupts (VAD detects speech), stop
        """
        
        # Start streaming TTS
        audio_generator = self.kokoro.tts(text, stream=True)
        
        # Feed audio to output queue
        async def feed_queue():
            try:
                async for chunk in audio_generator:
                    await self.output_queue.put(("audio", chunk))
            except Exception as e:
                logger.error(f"TTS generation error: {e}")
                await self.output_queue.put(("error", str(e)))
            finally:
                await self.output_queue.put(("end", None))
        
        # Play from queue
        async def play_queue():
            playback_task = None
            try:
                while True:
                    msg_type, data = await self.output_queue.get()
                    
                    if msg_type == "audio":
                        # Convert to numpy array and play
                        audio_array = np.array(data, dtype=np.float32)
                        sd.play(audio_array, samplerate=self.sample_rate, blocking=False)
                    
                    elif msg_type == "end":
                        break
                    
                    elif msg_type == "error":
                        logger.error(f"TTS error: {data}")
                        break
            
            except Exception as e:
                logger.error(f"Playback error: {e}")
        
        # Run both concurrently
        await asyncio.gather(
            feed_queue(),
            play_queue()
        )
    
    async def stop_playback(self):
        """Stop current playback (for barge-in)"""
        sd.stop()
        # Clear queue
        try:
            while not self.output_queue.empty():
                self.output_queue.get_nowait()
        except:
            pass
```

---

## LAYER 9: Infrastructure & Runtime

### 9.1 Component: Ollama Server

**Purpose**: Serve LLM models locally  
**Service Port**: 11434  
**Models**:
- `qwen3:8b` (Q4) - ~5.5 GB — supervisor (resident hot path)
- `qwen2.5-coder:7b` (Q8) - ~7.5 GB — coding agent
- `deepseek-r1:14b` (Q4) - ~9 GB — research agent (keep_alive=0)

#### Module: `backend/infrastructure/ollama_manager.py`

```python
import requests
import subprocess
import time
import psutil

class OllamaManager:
    """
    Manage Ollama server lifecycle and model loading
    """
    
    def __init__(self, base_url: str = "http://localhost:11434"):
        self.base_url = base_url
        self.api_endpoint = f"{self.base_url}/api"
        self.models_loaded = {}  # model_name -> {size_mb, timestamp}
        
    async def ensure_running(self) -> bool:
        """
        Check if Ollama is running, start if not
        
        Returns: True if running
        """
        try:
            response = requests.get(f"{self.base_url}/api/version", timeout=2)
            logger.info("Ollama server is running")
            return True
        except requests.ConnectionError:
            logger.warning("Ollama not running. Starting...")
            self._start_ollama()
            await asyncio.sleep(3)  # Wait for startup
            return True
    
    def _start_ollama(self):
        """Start Ollama server in background"""
        try:
            subprocess.Popen(
                ["ollama", "serve"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
        except Exception as e:
            logger.error(f"Failed to start Ollama: {e}")
            raise
    
    async def load_model(self, model_name: str):
        """
        Load a model into memory
        
        Waits until model is ready (all weights loaded)
        """
        if model_name in self.models_loaded:
            logger.debug(f"Model {model_name} already loaded")
            return
        
        logger.info(f"Loading model: {model_name}")
        
        try:
            response = requests.post(
                f"{self.api_endpoint}/generate",
                json={"model": model_name, "prompt": "", "stream": False},
                timeout=300  # 5 minutes timeout
            )
            
            if response.status_code == 200:
                self.models_loaded[model_name] = {
                    "timestamp": time.time(),
                    "size_mb": self._get_model_size(model_name)
                }
                logger.info(f"Model {model_name} loaded successfully")
            else:
                logger.error(f"Failed to load {model_name}: {response.text}")
        
        except Exception as e:
            logger.error(f"Error loading model {model_name}: {e}")
            raise
    
    async def unload_model(self, model_name: str, keep_alive: int = 0):
        """
        Unload model from memory
        
        Args:
            keep_alive: Seconds to keep model in memory (0 = immediate unload)
        """
        try:
            requests.post(
                f"{self.api_endpoint}/generate",
                json={
                    "model": model_name,
                    "prompt": "",
                    "keep_alive": keep_alive
                }
            )
            
            if model_name in self.models_loaded:
                del self.models_loaded[model_name]
            
            logger.info(f"Model {model_name} unloaded (keep_alive={keep_alive})")
        
        except Exception as e:
            logger.warning(f"Error unloading {model_name}: {e}")
    
    def _get_model_size(self, model_name: str) -> int:
        """Get model size in MB"""
        # Simplified: hardcode for now
        sizes = {
            "qwen3:8b": 5500,
            "qwen2.5-coder:7b": 7500,
            "deepseek-r1:14b": 9000,
            "qwen2.5-instruct:7b": 7000
        }
        return sizes.get(model_name, 0)
```

---

## Cross-Layer Concerns

### Error Handling & Hierarchical Error Codes

```python
class ErrorHierarchy:
    """
    Hierarchical error code system
    
    Format: LAYER_COMPONENT_CODE
    Example: STT_CONFIDENCE_LOW_001, AGENT_CODE_002, ORCH_STATE_INVALID_001
    (canonical list: config/error_codes.json)
    """
    
    # Layer 1: Frontend
    FRONTEND_WEBRTC_001 = "WebRTC connection failed"
    FRONTEND_WEBSOCKET_002 = "WebSocket connection lost"
    
    # Layer 2: Speech Processing
    STT_CONFIDENCE_LOW_001 = "STT confidence below threshold"
    STT_TIMEOUT_002 = "STT inference timeout"
    STT_NO_SPEECH_003 = "No speech detected"
    VAD_PROCESSING_004 = "VAD processing error"
    
    # Layer 3: NLP/NLU
    INTENT_AMBIGUOUS_001 = "Ambiguous intent (confidence < 0.7)"
    ENTITY_EXTRACTION_002 = "Entity extraction failed"
    
    # Layer 4: Smart Router
    ROUTER_PATTERN_MATCH_001 = "Pattern match failed"
    ROUTER_EXECUTION_002 = "Direct execution failed"
    
    # Layer 5: Orchestration
    ORCH_STATE_INVALID_001 = "Invalid state transition"
    ORCH_TIMEOUT_002 = "Orchestration timeout"
    ORCH_MODEL_LOAD_003 = "Failed to load LLM model"
    
    # Layer 6: Agents
    AGENT_CODE_001 = "Code generation failed"
    AGENT_CODE_002 = "Execution timeout"
    AGENT_RESEARCH_003 = "Web search failed"
    AGENT_BROWSER_004 = "Browser automation failed"
    
    # Layer 7: Memory
    MEMORY_CHROMA_001 = "ChromaDB connection error"
    MEMORY_SQLITE_002 = "Database query failed"
    
    # Layer 8: Output
    TTS_GENERATION_001 = "TTS synthesis failed"
    TTS_PLAYBACK_002 = "Audio playback failed"
    
    # Layer 9: Infrastructure
    INFRA_OLLAMA_001 = "Ollama server offline"
    INFRA_DISK_002 = "Disk space insufficient"
    INFRA_MEMORY_003 = "Insufficient RAM"
```

### Thread-Safe State Management

```python
import threading
from threading import RLock

class ThreadSafeStateManager:
    """
    Thread-safe access to shared orchestration state
    Using RLock (Reentrant Lock) for nested access
    """
    
    def __init__(self):
        self.state_lock = RLock()
        self.state = CasperState()
        self.subscribers = []
    
    def update_state(self, updates: dict):
        """
        Thread-safe state update
        Notifies all subscribers
        """
        with self.state_lock:
            for key, value in updates.items():
                if key in self.state:
                    self.state[key] = value
            
            # Notify subscribers
            self._notify_subscribers(updates)
    
    def get_state(self, key: str = None):
        """Thread-safe state retrieval"""
        with self.state_lock:
            if key:
                return self.state.get(key)
            else:
                return dict(self.state)  # Return copy
    
    def subscribe(self, callback):
        """Register subscriber for state changes"""
        with self.state_lock:
            self.subscribers.append(callback)
    
    def _notify_subscribers(self, updates: dict):
        """Notify all subscribers of state changes"""
        for callback in self.subscribers:
            try:
                callback(updates)
            except Exception as e:
                logger.error(f"Subscriber callback error: {e}")
```

### Memory Management Strategy

```python
class MemoryManager:
    """
    Manage RAM usage for 16GB M-series MacBook

    Budget (realistic on macOS; supersedes the earlier 15-17GB draft):
    - OS + background apps: ~4GB (macOS idle baseline)
    - Always-on components (wake word, VAD, STT, TTS, embeddings): ~1.5GB
    - ONE heavy model: ~8-9GB (supervisor 9GB, coder 7.5GB)
    - Headroom: ~2-3GB (browser, vector search, audio buffers)

    Never load supervisor + coder concurrently: 9 + 7.5 = 16.5GB > 16GB.
    Strategy:
    - Monitor RAM continuously (thresholds as PERCENT of 16GB: 85% / 95%)
    - Unload inactive models (keep_alive=0)
    - Trigger warnings at thresholds
    """

    def __init__(self):
        self.warning_threshold_percent = 85   # 13.6GB on 16GB
        self.critical_threshold_percent = 95  # 15.2GB on 16GB
        self.monitor_interval = 5  # seconds

    async def monitor_memory(self):
        """
        Continuous memory monitoring loop
        """
        while True:
            vm = psutil.virtual_memory()
            usage_percent = vm.percent

            if usage_percent > self.critical_threshold_percent:
                logger.critical(f"CRITICAL: RAM {usage_percent:.0f}% (threshold: {self.critical_threshold_percent}%)")
                await self._emergency_cleanup()

            elif usage_percent > self.warning_threshold_percent:
                logger.warning(f"HIGH: RAM {usage_percent:.0f}% (threshold: {self.warning_threshold_percent}%)")
                await self._normal_cleanup()

            await asyncio.sleep(self.monitor_interval)
    
    async def _normal_cleanup(self):
        """Unload least-recently-used models"""
        models_sorted = sorted(
            self.models_loaded.items(),
            key=lambda x: x[1]['timestamp']
        )
        
        for model_name, metadata in models_sorted[:-1]:  # Keep one
            await self.unload_model(model_name, keep_alive=0)
            logger.info(f"Unloaded {model_name} for memory pressure")
    
    async def _emergency_cleanup(self):
        """Aggressive cleanup + pause new tasks"""
        # Unload ALL models
        for model_name in list(self.models_loaded.keys()):
            await self.unload_model(model_name, keep_alive=0)
        
        # Clear caches
        gc.collect()
        
        # Notify system
        await event_bus.publish("memory_critical", {
            "action": "pause_new_tasks",
            "reason": "RAM critical"
        })
```

---

## Testing Strategy

### Unit Tests (70% of coverage)

```python
# tests/test_intent_extractor.py

import pytest
from backend.nlp.intent_extractor import IntentExtractor

@pytest.fixture
def extractor():
    return IntentExtractor()

class TestIntentExtractor:
    @pytest.mark.asyncio
    async def test_write_code_intent(self, extractor):
        """Test recognition of coding intent"""
        text = "Write me a Python function to calculate factorial"
        result = await extractor.extract(text)
        
        assert result.primary_intent == "write_code"
        assert result.confidence > 0.85
    
    @pytest.mark.asyncio
    async def test_research_intent(self, extractor):
        """Test recognition of research intent"""
        text = "What are the latest AI developments in 2024?"
        result = await extractor.extract(text)
        
        assert result.primary_intent == "research_topic"
        assert result.confidence > 0.8
    
    @pytest.mark.asyncio
    async def test_ambiguous_intent(self, extractor):
        """Test handling of ambiguous input"""
        text = "Do something cool"
        result = await extractor.extract(text)
        
        # Should have low confidence
        assert result.confidence < 0.7
```

### Integration Tests (20% of coverage)

```python
# tests/test_orchestration_flow.py

@pytest.mark.asyncio
async def test_end_to_end_coding_task():
    """Full E2E test of coding workflow"""
    orchestrator = CasperOrchestrator()
    
    result = await orchestrator.process_user_input(
        "Write a function that returns the nth Fibonacci number",
        input_source="voice"
    )
    
    assert result["response"]
    assert "def" in result["response"].lower() or "function" in result["response"].lower()
    assert result["execution_time_ms"] > 0
```

---

## Docker Deployment (Optional)

### All-Native Is the Default; Containers Are Optional

The default local deployment runs **every service natively on the host** — no
containers. Open WebUI installs via `pip` in its own Python 3.11 venv and
connects to Ollama directly. The containerized path below is optional and only
for the Open WebUI frontend + the FastAPI backend (2 services).

```yaml
# docker/docker-compose.yml (see repo file — this is the reference)
services:
  # Backend API
  backend:
    build:
      context: ..
      dockerfile: docker/Dockerfile.backend
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      OLLAMA_BASE_URL: http://host.docker.internal:11434
      CHROMA_PERSIST_DIR: /data/chroma_db
      SQLITE_DB_PATH: /data/sqlite/casper.db
      LOG_LEVEL: INFO
    extra_hosts:
      - "host.docker.internal:host-gateway"
    volumes:
      - ../data:/data
    restart: unless-stopped

```

> **One container, one port.** The backend serves the built UI
> (`frontend/dist` → `GET /`) and the `/ws` protocol on 8000, so there is no
> separate webui service and no OpenAI-compatible `/v1` shim. The image builds
> the UI itself (a `node:22-slim` stage in `Dockerfile.backend`), because
> `frontend/dist` is git-ignored and would be missing from a clean checkout.

> **Why no Ollama/Chroma/Postgres/LiveKit services?**
> - **Ollama**: must run **natively on the host** — Metal GPU is not exposed to
>   Docker on Apple Silicon, so a containerized Ollama is CPU-only and cannot
>   meet the latency budget.
> - **Chroma**: embedded via `chromadb.PersistentClient` (see Layer 7) — no
>   separate server.
> - **LiveKit**: `livekit-server` also runs natively on the host (Layer 2).
> - **Postgres**: unused (SQLite is the persistence layer).

### Dockerfile for Backend

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    portaudio19-dev \
    ffmpeg \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY src/ ./src/

# Create necessary directories
RUN mkdir -p /data/sqlite /data/chroma_db sandbox/execution_space/temp_scripts

# Run backend
CMD ["uvicorn", "src.l1_frontend.webui_server:create_app", "--host", "0.0.0.0", "--port", "8000", "--factory"]
```

---

## Logging & Observability

### Structured Logging Configuration

```python
# src/shared/logging_config.py

LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.jsonlogger.JsonFormatter",
            "format": "%(timestamp)s %(level)s %(name)s %(message)s"
        },
        "detailed": {
            "format": "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s"
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "detailed",
            "level": "INFO"
        },
        "file_json": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": "sandbox/logs/casper_execution.jsonl",
            "formatter": "json",
            "level": "DEBUG",
            "maxBytes": 1073741824,  # 1GB rotation
            "backupCount": 5
        },
        "file_errors": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": "sandbox/logs/casper_errors.log",
            "formatter": "detailed",
            "level": "ERROR",
            "maxBytes": 104857600,  # 100MB rotation
            "backupCount": 10
        }
    },
    "loggers": {
        "backend": {
            "level": "DEBUG",
            "handlers": ["console", "file_json", "file_errors"]
        },
        "livekit": {
            "level": "INFO",
            "handlers": ["console", "file_errors"]
        }
    }
}
```

### Execution Trace Event

```python
@dataclass
class ExecutionTraceEvent:
    """Single tracing event"""
    timestamp: float  # Unix timestamp
    trace_id: str  # UUID for correlation
    operation: str  # e.g., "intent_extraction"
    component: str  # e.g., "nlp_module"
    status: str  # "start" | "complete" | "error"
    duration_ms: Optional[float] = None
    metadata: dict = field(default_factory=dict)
    
    def to_json(self) -> str:
        return json.dumps({
            "timestamp": self.timestamp,
            "trace_id": self.trace_id,
            "operation": self.operation,
            "component": self.component,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "metadata": self.metadata
        })
```

---

## Performance & Resource Management

### Latency Budget by Operation

Canonical targets live in `config/settings.yaml -> latency_budgets_ms`; this
table is the reconciled budget (2026-08-18). "Simple query" = pre-filter path
(no LLM). LLM generation rows are realistic estimates for a 16GB M-series Mac
(~20-40 tok/s); treat them as floors until measured.

| Operation | Target (ms) | Typical (ms) | P95 (ms) | P99 (ms) |
|-----------|------------|-------------|---------|---------|
| Wake word detection | 500 | 200 | 400 | 500 |
| VAD processing (100ms chunk) | 32 | 20 | 30 | 32 |
| STT (5s audio) | 500 | 300 | 450 | 500 |
| Intent classification (keyword fast-path) | 50 | 10 | 30 | 50 |
| Smart Router decision (pre-filter) | 20 | 5 | 15 | 20 |
| Supervisor reasoning (first tokens, 14B Q4) | 2000 | 1200 | 1800 | 2000 |
| Code generation (simple, 7B Q8) | 5000 | 3000 | 4500 | 5000 |
| TTS streaming (first byte) | 300 | 150 | 250 | 300 |
| **Total (simple query, no LLM)** | **~1400** | ~700 | ~1300 | ~1400 |
| **Total (complex task, with LLM)** | **~5000** | ~3000 | ~4500 | ~5000 |

> First-token promise (wake → first STT token) is **≤ 500ms**; full
> voice-to-voice for a typical task is **2-5s**. These are the only two
> numbers the system tracks (see `first_token_target` / `end_to_end_target`).

---

## Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-08-18 | Team | Complete LLD - All 9 layers, 65 components |

---

## Appendix: Quick Reference

### Component Count by Layer

- L1: Frontend (4)
- L2: Speech Processing (8)
- L3: NLP/NLU (6)
- L4: Smart Router (5)
- L5: Orchestration (12)
- L6: Agents (15)
- L7: Memory (8)
- L8: Output (4)
- L9: Infrastructure (3)
- **Total: 65 components**

### Module Dependencies

```
┌─────────────────────────────────────────┐
│ frontend (WebRTC + Open WebUI)          │
├─────────────────────────────────────────┤
│ backend (FastAPI)                       │
├─────────────────────────────────────────┤
│ livekit_agents (Speech pipeline)        │
│ ├─ openWakeWord                         │
│ ├─ silero-vad                           │
│ └─ moonshine-v2-stt                     │
├─────────────────────────────────────────┤
│ nlp (spaCy, transformers)               │
│ ├─ intent_extractor                     │
│ ├─ entity_recognizer                    │
│ └─ context_linker                       │
├─────────────────────────────────────────┤
│ routing (Smart Router)                  │
│ └─ pattern matcher + executor           │
├─────────────────────────────────────────┤
│ orchestration (LangGraph)               │
│ └─ CasperOrchestrator                   │
├─────────────────────────────────────────┤
│ agents                                  │
│ ├─ ResearchAgent (DeepSeek-R1-14B)      │
│ ├─ CodingAgent (Qwen 2.5-Coder-7B)      │
│ ├─ BrowserAgent (Browser-Use)           │
│ └─ OSControlAgent (AppleScript)         │
├─────────────────────────────────────────┤
│ memory                                  │
│ ├─ ChromaDB (vectors)                   │
│ ├─ LlamaIndex (documents)               │
│ ├─ SQLite (preferences)                 │
│ └─ Obsidian Vault (knowledge)           │
├─────────────────────────────────────────┤
│ output (Kokoro-82M TTS)                 │
│ └─ streaming audio synthesis            │
├─────────────────────────────────────────┤
│ infrastructure                          │
│ ├─ Ollama (model server)                │
│ ├─ Docker (containerization)            │
│ └─ Process managers                     │
└─────────────────────────────────────────┘
```

