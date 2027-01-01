"""Live voice test against the RUNNING Casper daemon.

Records your voice, streams it to the running daemon's /ws endpoint, and
prints what it heard (real STT, Moonshine). This is the actual system —
not a local simulation.

Usage:
    make live-stt
    # or
    .venv/bin/python scripts/live_stt.py [seconds]
"""

from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.shared.utils import get_setting


def main() -> None:
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    port = int(get_setting("ports", "backend", default=8000))
    try:
        import numpy as np
        import sounddevice as sd
        import websockets
    except ImportError as exc:
        print(f"missing dependency: {exc} — run: .venv/bin/pip install websockets")
        raise SystemExit(1)

    print(f"Recording {seconds}s of your voice — speak clearly...")
    audio = sd.rec(
        int(16000 * seconds), samplerate=16000, channels=1, dtype="int16"
    )
    sd.wait()

    uri = f"ws://127.0.0.1:{port}/ws"
    print(f"Streaming to the running daemon at {uri}...")
    frame = json.dumps(
        {
            "type": "user_audio",
            "timestamp_ms": 0,
            "sample_rate": 16000,
            "pcm": base64.b64encode(audio.tobytes()).decode("ascii"),
        }
    )
    import asyncio

    async def send_and_receive() -> None:
        async with websockets.connect(uri) as ws:
            t0 = time.time()
            await ws.send(frame)
            reply = json.loads(await ws.recv())
            print(f"\nThe daemon heard:  \"{reply['text']}\"")
            print(f"Round-trip in {time.time() - t0:.2f}s (first call includes model load)")

    asyncio.run(send_and_receive())


if __name__ == "__main__":
    main()