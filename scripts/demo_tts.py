"""Text-to-Speech live demo.

Synthesizes a sentence with the real Kokoro model and plays it through your
speakers. Runs under .venv-tts (Python 3.12) because kokoro-mlx needs it.
First run downloads the model weights (~1-2 min).

Usage:
    make demo-tts
    # or
    .venv-tts/bin/python scripts/demo_tts.py ["text to say"]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.l8_output.tts_engine import TTSEngine


def main() -> None:
    text = sys.argv[1] if len(sys.argv) > 1 else "Hello, I am Casper. Nice to meet you."
    try:
        import numpy as np
        import soundfile as sf
    except ImportError:
        print("soundfile not installed — run: .venv-tts/bin/pip install soundfile")
        raise SystemExit(1)

    tts = TTSEngine()
    print("Loading Kokoro TTS model (first run downloads weights)...")
    tts.load_model()
    if not tts.loaded:
        print("TTS model failed to load. Check kokoro-mlx install.")
        raise SystemExit(1)

    print(f"Synthesizing: \"{text}\"")
    t0 = time.time()
    pcm = tts.synthesize(text)
    if not pcm:
        print("Synthesis produced no audio.")
        raise SystemExit(1)

    out = Path("/tmp/casper_demo_tts.wav")
    sf.write(out, np.frombuffer(pcm, dtype="int16"), tts.sample_rate)
    print(f"Synthesized in {time.time() - t0:.2f}s -> {out}")

    import subprocess

    subprocess.run(["afplay", str(out)], check=False)


if __name__ == "__main__":
    main()