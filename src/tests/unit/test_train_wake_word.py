"""Unit tests for the E4 wake-word training wrapper (no training required)."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest
import yaml

from scripts.train_wake_word import (
    _REQUIRED_KEYS,
    build_config,
    model_output_path,
    validate_assets,
    validate_samples,
)

_ROOT = Path(__file__).resolve().parents[3]


def _write_wav(path, seconds: float = 1.0) -> None:
    import wave

    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(struct.pack(f"<{int(16000 * seconds)}h", *([100] * int(16000 * seconds))))


def _make_training_fixture(tmp_path: Path) -> Path:
    piper = tmp_path / "vendor" / "piper-sample-generator"
    piper.mkdir(parents=True)
    (piper / "generate_samples.py").write_text("")
    rir = tmp_path / "data" / "wake_training" / "rir"
    rir.mkdir(parents=True)
    (rir / "rir.wav").write_bytes(b"")
    background = tmp_path / "data" / "wake_training" / "background"
    background.mkdir(parents=True)
    (background / "bg.wav").write_bytes(b"")
    features = tmp_path / "data" / "wake_training" / "features.npy"
    features.write_bytes(b"")
    validation = tmp_path / "data" / "wake_training" / "validation.npy"
    validation.write_bytes(b"")
    config = {
        "model_name": "hey_casper",
        "output_dir": "models/wake",
        "target_phrase": ["hey casper"],
        "n_samples": 2000,
        "n_samples_val": 500,
        "tts_batch_size": 16,
        "augmentation_rounds": 1,
        "augmentation_batch_size": 16,
        "background_paths": ["data/wake_training/background"],
        "background_paths_duplication_rate": [1],
        "rir_paths": ["data/wake_training/rir"],
        "feature_data_files": {"ACAV100M_sample": "data/wake_training/features.npy"},
        "false_positive_validation_data_path": "data/wake_training/validation.npy",
        "model_type": "dnn",
        "layer_size": 32,
        "steps": 10000,
        "max_negative_weight": 1500,
        "target_false_positives_per_hour": 0.2,
        "batch_n_per_class": {
            "ACAV100M_sample": 1024,
            "positive": 50,
            "adversarial_negative": 50,
        },
        "custom_negative_phrases": ["hey capture", "hey jasper"],
        "total_length": 32000,
        "piper_sample_generator_path": "vendor/piper-sample-generator",
    }
    config_path = tmp_path / "wake_training.yaml"
    config_path.write_text(yaml.safe_dump(config))
    return config_path


def test_validate_samples_accepts_good_clips(tmp_path):
    for i in range(3):
        _write_wav(tmp_path / f"hey_casper_{i}.wav")
    assert len(validate_samples(tmp_path, min_samples=3)) == 3


def test_validate_samples_rejects_too_few(tmp_path):
    _write_wav(tmp_path / "one.wav")
    with pytest.raises(ValueError, match="need at least"):
        validate_samples(tmp_path, min_samples=3)


def test_validate_samples_rejects_wrong_duration(tmp_path):
    for i in range(3):
        _write_wav(tmp_path / f"clip{i}.wav", seconds=0.1)
    with pytest.raises(ValueError, match="16kHz mono"):
        validate_samples(tmp_path, min_samples=2)


def test_default_config_has_all_openwakeword_keys():
    config = build_config()
    assert set(_REQUIRED_KEYS) <= set(config)
    assert config["target_phrase"] == ["hey casper"]
    assert (
        Path(config["piper_sample_generator_path"]) == _ROOT / "vendor" / "piper-sample-generator"
    )
    assert Path(config["rir_paths"][0]) == _ROOT / "data" / "wake_training" / "rir"
    assert Path(config["background_paths"][0]) == _ROOT / "data" / "wake_training" / "background"
    assert model_output_path(config) == _ROOT / "models" / "wake" / "hey_casper.onnx"


def test_build_config_resolves_paths_relative_to_repo(tmp_path):
    config_path = _make_training_fixture(tmp_path)
    config = build_config(config_path, root=tmp_path)
    assert Path(config["output_dir"]) == tmp_path / "models" / "wake"
    assert Path(config["piper_sample_generator_path"]) == (
        tmp_path / "vendor" / "piper-sample-generator"
    )
    assert Path(config["rir_paths"][0]) == tmp_path / "data" / "wake_training" / "rir"
    assert Path(config["background_paths"][0]) == (
        tmp_path / "data" / "wake_training" / "background"
    )
    assert Path(config["feature_data_files"]["ACAV100M_sample"]) == (
        tmp_path / "data" / "wake_training" / "features.npy"
    )
    assert Path(config["false_positive_validation_data_path"]) == (
        tmp_path / "data" / "wake_training" / "validation.npy"
    )
    assert model_output_path(config) == tmp_path / "models" / "wake" / "hey_casper.onnx"


def test_build_config_rejects_missing_required_key(tmp_path):
    config_path = _make_training_fixture(tmp_path)
    raw = yaml.safe_load(config_path.read_text())
    del raw["steps"]
    config_path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match="steps"):
        build_config(config_path, root=tmp_path)


def test_validate_assets_accepts_complete_fixture(tmp_path):
    config = build_config(_make_training_fixture(tmp_path), root=tmp_path)
    validate_assets(config)


def test_validate_assets_reports_missing_asset(tmp_path):
    config = build_config(_make_training_fixture(tmp_path), root=tmp_path)
    (tmp_path / "vendor" / "piper-sample-generator" / "generate_samples.py").unlink()
    with pytest.raises(ValueError, match="Missing wake-word training assets") as excinfo:
        validate_assets(config)
    assert "generate_samples.py" in str(excinfo.value)
