"""Speech-to-Text live demo.

Records a few seconds of audio from your microphone and transcribes it with
the real Moonshine model. First run downloads the model weights (~1-2 min).

Usage:
    make demo-stt
    # or
    .venv/bin/python scripts/demo_stt.py [seconds]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.l2_speech.stt_engine import STTEngine


def main() -> None:
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    try:
        import sounddevice as sd
    except ImportError:
        print("sounddevice not installed — run: .venv/bin/pip install sounddevice")
        raise SystemExit(1)

    stt = STTEngine()
    print("Loading Moonshine STT model (first run downloads weights)...")
    stt.load_model()
    if not stt.loaded:
        print("STT model failed to load. Check moonshine-voice install.")
        raise SystemExit(1)

    print(f"Recording {seconds}s of your voice now — speak clearly...")
    audio = sd.rec(
        int(stt.sample_rate * seconds), samplerate=stt.sample_rate, channels=1, dtype="int16"
    )
    sd.wait()

    t0 = time.time()
    result = stt.transcribe(audio.tobytes(), final=True)
    print(f"\nYou said:  \"{result.text}\"")
    print(f"Transcribed in {time.time() - t0:.2f}s")


if __name__ == "__main__":
    main()