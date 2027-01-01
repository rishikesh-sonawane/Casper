"""One-command, no-human voice smoke test.

Feeds src/tests/fixtures/audio/speech.wav to a RUNNING Casper daemon over
/ws and asserts: non-empty transcript, real audio bytes back, first audio
within the configured end-to-end budget. No mic or human speaking needed.

Run: make run   # in another terminal, with Ollama + models available
     make smoke
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import time
import wave
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from websockets.asyncio.client import connect

from src.shared.utils import get_setting

_FIXTURE = Path(__file__).resolve().parent.parent / "src/tests/fixtures/audio/speech.wav"
_MIN_AUDIO_BYTES = 3200  # >= 100ms of 24kHz mono PCM


def read_pcm(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 1, "fixture must be mono"
        assert wav.getsampwidth() == 2, "fixture must be 16-bit"
        rate = wav.getframerate()
        return wav.readframes(wav.getnframes()), rate


def summarize(frames: list[dict[str, Any]]) -> tuple[str, int]:
    """Return (transcript, total PCM bytes) from collected server frames."""
    transcript = ""
    audio_bytes = 0
    for frame in frames:
        if frame.get("type") == "agent_text" and frame.get("is_final"):
            transcript = str(frame.get("text", ""))
        elif frame.get("type") == "agent_audio":
            audio_bytes += len(base64.b64decode(frame.get("pcm", "")))
    return transcript, audio_bytes


def verify(transcript: str, audio_bytes: int, first_audio_ms: float | None, budget_ms: int) -> None:
    assert transcript.strip(), "no transcript came back from STT"
    assert audio_bytes >= _MIN_AUDIO_BYTES, f"only {audio_bytes} PCM bytes (expected >= {_MIN_AUDIO_BYTES})"
    assert first_audio_ms is not None, "no agent_audio frame arrived"
    assert first_audio_ms <= budget_ms, f"first audio {first_audio_ms:.0f}ms exceeds {budget_ms}ms budget"


async def smoke() -> None:
    pcm, rate = read_pcm(_FIXTURE)
    budget_ms = int(os.environ.get("SMOKE_BUDGET_MS", get_setting("latency_budgets_ms", "smoke_first_audio_budget", default=15000)))
    wait_s = float(os.environ.get("SMOKE_TIMEOUT_S", 60))
    port = int(get_setting("ports", "backend", default=8000))
    frames: list[dict[str, Any]] = []
    first_audio_ms: float | None = None
    started_at = time.perf_counter()

    async with connect(f"ws://127.0.0.1:{port}/ws") as ws:
        await ws.send(
            json.dumps(
                {
                    "type": "user_audio",
                    "pcm": base64.b64encode(pcm).decode("ascii"),
                    "sample_rate": rate,
                }
            )
        )
        while True:
            if time.perf_counter() - started_at > wait_s:
                raise TimeoutError(f"no idle status after {wait_s}s — check daemon logs")
            frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=wait_s))
            if frame.get("type") == "error":
                raise AssertionError(f"server error: {frame.get('text')} ({frame.get('code')})")
            frames.append(frame)
            if frame.get("type") == "agent_audio" and first_audio_ms is None:
                first_audio_ms = (time.perf_counter() - started_at) * 1000
            if frame.get("type") == "status" and frame.get("state") == "idle":
                break

    transcript, audio_bytes = summarize(frames)
    if first_audio_ms is not None:
        print(f"measured: transcript={transcript!r} audio={audio_bytes}B first_audio={first_audio_ms:.0f}ms (budget {budget_ms}ms)")
    verify(transcript, audio_bytes, first_audio_ms, budget_ms)
    print(f"PASS: transcript={transcript!r} audio={audio_bytes}B first_audio={first_audio_ms:.0f}ms (budget {budget_ms}ms)")


if __name__ == "__main__":
    asyncio.run(smoke())
