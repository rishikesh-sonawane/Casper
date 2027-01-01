"""Learn your voice from recordings, so only you can talk over Casper.

Run: .venv-tts/bin/python scripts/enroll_voice.py [recording.wav ...]
With no files it uses data/wake_samples/. Takes wav or m4a; 30 seconds or more
of ordinary speech works best. Delete data/voice_profile.npy to turn it off.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.l2_speech import voice_match


def read(path: Path, folder: Path) -> bytes:
    target = folder / "clip.wav"
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", path, target], check=True)
    with wave.open(str(target)) as wav:
        return wav.readframes(wav.getnframes())


def main() -> None:
    files = [Path(a) for a in sys.argv[1:]] or sorted(voice_match.project_path("data/wake_samples").rglob("*.wav"))
    with tempfile.TemporaryDirectory() as name:
        audio = [voice_match.voiced(read(path, Path(name))) for path in files]
    seconds = sum(len(a) for a in audio) / 16000
    if seconds < 2:
        sys.exit(f"Only {seconds:.1f} s of speech: record at least 10 s.")
    voice_match.profile_path().parent.mkdir(parents=True, exist_ok=True)
    np.save(voice_match.profile_path(), voice_match.embed(np.concatenate(audio)))
    print(f"Learned your voice from {seconds:.1f} s of speech.")


if __name__ == "__main__":
    main()
