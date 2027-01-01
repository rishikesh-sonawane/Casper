"""Unit tests for the wake-word model fetch script (no network)."""

from __future__ import annotations

import sys
import types

from scripts.fetch_wake_models import main


def _fake_openwakeword(created: tuple[str, ...]):
    package = types.ModuleType("openwakeword")
    utils = types.ModuleType("openwakeword.utils")

    def download_models(model_names: list[str], target_directory: str) -> None:
        from pathlib import Path

        target = Path(target_directory)
        for name in created:
            (target / name).write_bytes(b"onnx")

    utils.download_models = download_models  # type: ignore[attr-defined]
    package.utils = utils  # type: ignore[attr-defined]
    return package, utils


def test_fetch_reports_verified_files(tmp_path, monkeypatch, capsys):
    target = tmp_path / "wake"
    package, utils = _fake_openwakeword(
        ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx")
    )
    monkeypatch.setitem(sys.modules, "openwakeword", package)
    monkeypatch.setitem(sys.modules, "openwakeword.utils", utils)
    monkeypatch.setattr(
        sys,
        "argv",
        ["fetch_wake_models.py", "--dir", str(target), "--model", "hey_jarvis_v0.1"],
    )
    assert main() == 0
    assert (target / "hey_jarvis_v0.1.onnx").is_file()
    assert "Verified:" in capsys.readouterr().out


def test_fetch_fails_when_a_model_is_missing(tmp_path, monkeypatch):
    target = tmp_path / "wake"
    package, utils = _fake_openwakeword(("melspectrogram.onnx",))
    monkeypatch.setitem(sys.modules, "openwakeword", package)
    monkeypatch.setitem(sys.modules, "openwakeword.utils", utils)
    monkeypatch.setattr(sys, "argv", ["fetch_wake_models.py", "--dir", str(target)])
    assert main() == 1
