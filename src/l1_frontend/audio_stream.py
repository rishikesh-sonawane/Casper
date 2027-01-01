"""Layer 1: Frontend-to-backend audio chunk protocol.

Defines the wire format for streaming PCM audio from the browser to the
backend (16kHz, 16-bit mono), matching ``AudioChunk`` in shared types.
"""

from __future__ import annotations

import base64
import json

from src.shared.data_structures import AudioChunk, MessageType


def encode_audio_chunk(chunk: AudioChunk) -> str:
    """Encode an audio chunk as a JSON WebSocket frame."""
    payload = {
        "type": MessageType.USER_AUDIO.value,
        "timestamp_ms": chunk["timestamp_ms"],
        "sample_rate": chunk["sample_rate"],
        "pcm": base64.b64encode(chunk["pcm_bytes"]).decode("ascii"),
    }
    return json.dumps(payload)


def decode_audio_chunk(frame: str) -> AudioChunk:
    """Decode a JSON WebSocket frame back into an AudioChunk."""
    payload = json.loads(frame)
    return AudioChunk(
        timestamp_ms=payload["timestamp_ms"],
        sample_rate=payload["sample_rate"],
        pcm_bytes=base64.b64decode(payload["pcm"]),
    )
