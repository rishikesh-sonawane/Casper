"""Download the openWakeWord ONNX feature + fallback wake models (wake-word Phase 0).

Downloads ``melspectrogram.onnx``, ``embedding_model.onnx`` and the
``hey_jarvis_v0.1`` fallback into ``models/openwakeword/`` (git-ignored). Run
once per checkout in the inference environment (``.venv-tts``); nothing is
downloaded at runtime.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_DIR = "models/openwakeword"
DEFAULT_MODEL = "hey_jarvis_v0.1"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=DEFAULT_DIR, help=f"destination (default: {DEFAULT_DIR})")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"fallback model (default: {DEFAULT_MODEL})")
    args = parser.parse_args()

    try:
        from openwakeword.utils import download_models
    except ImportError as exc:
        print(f"openwakeword is not installed ({exc}); run this in .venv-tts.")
        return 1

    root = Path(__file__).resolve().parent.parent
    target = root / args.dir
    target.mkdir(parents=True, exist_ok=True)
    download_models(model_names=[args.model], target_directory=str(target))

    required = ("melspectrogram.onnx", "embedding_model.onnx", f"{args.model}.onnx")
    missing = [name for name in required if not (target / name).is_file()]
    if missing:
        print(f"Download incomplete; missing: {', '.join(missing)}")
        return 1
    for name in required:
        path = target / name
        print(f"Verified: {path} ({path.stat().st_size / 1e6:.2f} MB)")
    print(f"Set wake_word.feature_models_dir: {args.dir}")
    print(f"Set wake_word.fallback_model_path: {args.dir}/{args.model}.onnx")
    return 0


if __name__ == "__main__":
    sys.exit(main())
