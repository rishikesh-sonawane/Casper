"""Download and verify the Smart Turn v3.2 CPU ONNX model (E5).

The file is not committed (see `.gitignore`): run this once per checkout.
Refuses to overwrite an existing file unless --force is passed.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

MODEL_URL = (
    "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-cpu.onnx"
)
MODEL_SHA256 = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"
DEFAULT_PATH = "models/smart_turn_v3.2_cpu.onnx"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default=DEFAULT_PATH, help=f"destination (default: {DEFAULT_PATH})")
    parser.add_argument("--force", action="store_true", help="overwrite an existing file")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    target = root / args.path
    if target.is_file() and not args.force:
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest == MODEL_SHA256:
            print(f"Already present and verified: {target} ({target.stat().st_size / 1e6:.1f} MB)")
            return 0
        print(f"Refusing to overwrite {target} (checksum mismatch); pass --force to replace.")
        return 1

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    print(f"Downloading {MODEL_URL}")
    urllib.request.urlretrieve(MODEL_URL, partial)
    digest = hashlib.sha256(partial.read_bytes()).hexdigest()
    if digest != MODEL_SHA256:
        partial.unlink()
        print(f"Checksum mismatch: expected {MODEL_SHA256}, got {digest}")
        return 1
    partial.replace(target)
    print(f"Verified SHA-256: {MODEL_SHA256}")
    print(f"Saved: {target} ({target.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
