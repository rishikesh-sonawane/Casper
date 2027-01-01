"""Train a custom \"hey casper\" openWakeWord model (E4).

The training orchestration is ported from openWakeWord 0.6.0
(``openwakeword/train.py``, Apache-2.0, https://github.com/dscripka/openWakeWord)
and stops after the ONNX export; Casper does not use TFLite.

Run with the isolated trainer environment (see docs/setup-rishi.md):
    .venv-wake/bin/python scripts/train_wake_word.py --samples data/wake_samples

The script loads ``config/wake_training.yaml``, resolves its repo-relative
paths, validates the recorded clips and required assets, then runs Piper
generation, augmentation, feature extraction, training and ONNX export. No
cloud services; all data stays local.
"""

from __future__ import annotations

import argparse
import copy
import logging
import os
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CONFIG = _ROOT / "config" / "wake_training.yaml"
_MIN_SAMPLES = 20
_MIN_DURATION_S = 0.4
_MAX_DURATION_S = 3.0
_REQUIRED_KEYS = (
    "model_name",
    "output_dir",
    "target_phrase",
    "n_samples",
    "n_samples_val",
    "tts_batch_size",
    "augmentation_rounds",
    "augmentation_batch_size",
    "background_paths",
    "background_paths_duplication_rate",
    "rir_paths",
    "feature_data_files",
    "false_positive_validation_data_path",
    "model_type",
    "layer_size",
    "steps",
    "max_negative_weight",
    "target_false_positives_per_hour",
    "batch_n_per_class",
    "custom_negative_phrases",
    "total_length",
    "piper_sample_generator_path",
)
_SMOKE_OVERRIDES = {"n_samples": 200, "n_samples_val": 50, "steps": 1000}


def validate_samples(folder: Path, min_samples: int = _MIN_SAMPLES) -> list[Path]:
    """Return sorted WAV clips; raise ValueError with actionable guidance."""
    if not folder.is_dir():
        raise ValueError(f"Sample folder not found: {folder}")
    clips = sorted(folder.glob("*.wav")) + sorted(folder.glob("*.WAV"))
    if len(clips) < min_samples:
        raise ValueError(
            f"Only {len(clips)} WAV clips in {folder}; need at least {min_samples}."
        )
    for clip in clips:
        size = clip.stat().st_size
        # 16kHz mono 16-bit → bytes per second = 32000
        seconds = (size - 44) / 32000
        if not (_MIN_DURATION_S <= seconds <= _MAX_DURATION_S):
            raise ValueError(
                f"{clip.name}: {seconds:.2f}s — clips must be "
                f"{_MIN_DURATION_S}-{_MAX_DURATION_S}s, 16kHz mono 16-bit WAV."
            )
    return clips


def _resolve(root: Path, value: str) -> str:
    path = Path(value)
    return str(path if path.is_absolute() else root / path)


def build_config(config_path: Path | None = None, root: Path = _ROOT) -> dict[str, Any]:
    """Load the training config and resolve its repo-relative paths."""
    path = Path(config_path) if config_path is not None else _DEFAULT_CONFIG
    if not path.is_file():
        raise ValueError(f"Training config not found: {path}")
    import yaml

    raw = yaml.safe_load(path.read_text()) or {}
    if not isinstance(raw, dict):
        raise TypeError(f"Training config must be a mapping: {path}")
    missing = [key for key in _REQUIRED_KEYS if key not in raw]
    if missing:
        raise ValueError(
            f"Training config {path} is missing required keys: {', '.join(missing)}"
        )
    config: dict[str, Any] = copy.deepcopy(raw)
    config["output_dir"] = _resolve(root, str(config["output_dir"]))
    config["piper_sample_generator_path"] = _resolve(
        root, str(config["piper_sample_generator_path"])
    )
    config["rir_paths"] = [_resolve(root, str(p)) for p in config["rir_paths"]]
    config["background_paths"] = [_resolve(root, str(p)) for p in config["background_paths"]]
    config["false_positive_validation_data_path"] = _resolve(
        root, str(config["false_positive_validation_data_path"])
    )
    config["feature_data_files"] = {
        str(key): _resolve(root, str(value))
        for key, value in dict(config["feature_data_files"]).items()
    }
    return config


def _has_files(folder: Path) -> bool:
    return folder.is_dir() and any(entry.is_file() for entry in folder.iterdir())


def validate_assets(config: dict[str, Any]) -> None:
    """Check the Piper generator, RIR/background dirs and feature files exist."""
    missing: list[str] = []
    piper = Path(config["piper_sample_generator_path"])
    if not (piper / "generate_samples.py").is_file():
        missing.append(f"Piper sample generator: {piper / 'generate_samples.py'}")
    for label, key in (("RIR", "rir_paths"), ("background", "background_paths")):
        paths = config.get(key) or []
        if not paths:
            missing.append(f"{label} directories (none configured)")
        for entry in paths:
            folder = Path(entry)
            if not _has_files(folder):
                missing.append(f"{label} audio directory: {folder}")
    for name, feature_file in dict(config["feature_data_files"]).items():
        if not Path(feature_file).is_file():
            missing.append(f"negative feature file {name}: {feature_file}")
    validation = Path(config["false_positive_validation_data_path"])
    if not validation.is_file():
        missing.append(f"false-positive validation features: {validation}")
    if missing:
        raise ValueError(
            "Missing wake-word training assets (see docs/plans/04-hey-casper-wake-word.md D3):\n  - "
            + "\n  - ".join(missing)
        )


def model_output_path(config: dict[str, Any]) -> Path:
    """ONNX model path exported by openWakeWord: output_dir/model_name.onnx."""
    return Path(config["output_dir"]) / f"{config['model_name']}.onnx"


def run_training(config: dict[str, Any], *, smoke: bool = False) -> Path:
    """Generate clips, train and export ONNX; return the exported model path."""
    import numpy as np
    import openwakeword.utils
    import scipy.io.wavfile
    import torch
    from openwakeword.data import (
        augment_clips,
        generate_adversarial_texts,
        mmap_batch_generator,
    )
    from openwakeword.train import Model
    from openwakeword.utils import compute_features_from_generator

    config = copy.deepcopy(config)
    if smoke:
        config.update(_SMOKE_OVERRIDES)

    sys.path.insert(0, str(config["piper_sample_generator_path"]))
    from generate_samples import generate_samples

    output_dir = Path(config["output_dir"])
    model_name = str(config["model_name"])
    model_dir = output_dir / model_name
    positive_train_dir = model_dir / "positive_train"
    positive_test_dir = model_dir / "positive_test"
    negative_train_dir = model_dir / "negative_train"
    negative_test_dir = model_dir / "negative_test"
    feature_save_dir = model_dir
    for folder in (
        output_dir,
        model_dir,
        positive_train_dir,
        positive_test_dir,
        negative_train_dir,
        negative_test_dir,
    ):
        folder.mkdir(parents=True, exist_ok=True)

    rir_paths = [entry.path for folder in config["rir_paths"] for entry in os.scandir(folder)]
    background_paths: list[str] = []
    duplication_rates = list(config["background_paths_duplication_rate"])
    if len(duplication_rates) != len(config["background_paths"]):
        duplication_rates = [1] * len(config["background_paths"])
    for folder, rate in zip(config["background_paths"], duplication_rates):
        background_paths.extend([entry.path for entry in os.scandir(folder)] * int(rate))

    logger.info("#" * 50 + "\nGenerating positive clips for training\n" + "#" * 50)
    if len(list(positive_train_dir.iterdir())) <= 0.95 * config["n_samples"]:
        n_current_samples = len(list(positive_train_dir.iterdir()))
        generate_samples(
            text=config["target_phrase"],
            max_samples=config["n_samples"] - n_current_samples,
            batch_size=config["tts_batch_size"],
            noise_scales=[0.98],
            noise_scale_ws=[0.98],
            length_scales=[0.75, 1.0, 1.25],
            output_dir=str(positive_train_dir),
            auto_reduce_batch_size=True,
            file_names=[uuid.uuid4().hex + ".wav" for _ in range(config["n_samples"])],
        )
        torch.cuda.empty_cache()
    else:
        logger.warning(
            f"Skipping generation of positive clips for training, as ~{config['n_samples']} already exist"
        )

    logger.info("#" * 50 + "\nGenerating positive clips for testing\n" + "#" * 50)
    if len(list(positive_test_dir.iterdir())) <= 0.95 * config["n_samples_val"]:
        n_current_samples = len(list(positive_test_dir.iterdir()))
        generate_samples(
            text=config["target_phrase"],
            max_samples=config["n_samples_val"] - n_current_samples,
            batch_size=config["tts_batch_size"],
            noise_scales=[1.0],
            noise_scale_ws=[1.0],
            length_scales=[0.75, 1.0, 1.25],
            output_dir=str(positive_test_dir),
            auto_reduce_batch_size=True,
        )
        torch.cuda.empty_cache()
    else:
        logger.warning(
            f"Skipping generation of positive clips testing, as ~{config['n_samples_val']} already exist"
        )

    logger.info("#" * 50 + "\nGenerating negative clips for training\n" + "#" * 50)
    if len(list(negative_train_dir.iterdir())) <= 0.95 * config["n_samples"]:
        n_current_samples = len(list(negative_train_dir.iterdir()))
        adversarial_texts = list(config["custom_negative_phrases"])
        for target_phrase in config["target_phrase"]:
            adversarial_texts.extend(
                generate_adversarial_texts(
                    input_text=target_phrase,
                    N=config["n_samples"] // len(config["target_phrase"]),
                    include_partial_phrase=1.0,
                    include_input_words=0.2,
                )
            )
        generate_samples(
            text=adversarial_texts,
            max_samples=config["n_samples"] - n_current_samples,
            batch_size=config["tts_batch_size"] // 7,
            noise_scales=[0.98],
            noise_scale_ws=[0.98],
            length_scales=[0.75, 1.0, 1.25],
            output_dir=str(negative_train_dir),
            auto_reduce_batch_size=True,
            file_names=[uuid.uuid4().hex + ".wav" for _ in range(config["n_samples"])],
        )
        torch.cuda.empty_cache()
    else:
        logger.warning(
            f"Skipping generation of negative clips for training, as ~{config['n_samples']} already exist"
        )

    logger.info("#" * 50 + "\nGenerating negative clips for testing\n" + "#" * 50)
    if len(list(negative_test_dir.iterdir())) <= 0.95 * config["n_samples_val"]:
        n_current_samples = len(list(negative_test_dir.iterdir()))
        adversarial_texts = list(config["custom_negative_phrases"])
        for target_phrase in config["target_phrase"]:
            adversarial_texts.extend(
                generate_adversarial_texts(
                    input_text=target_phrase,
                    N=config["n_samples_val"] // len(config["target_phrase"]),
                    include_partial_phrase=1.0,
                    include_input_words=0.2,
                )
            )
        generate_samples(
            text=adversarial_texts,
            max_samples=config["n_samples_val"] - n_current_samples,
            batch_size=config["tts_batch_size"] // 7,
            noise_scales=[1.0],
            noise_scale_ws=[1.0],
            length_scales=[0.75, 1.0, 1.25],
            output_dir=str(negative_test_dir),
            auto_reduce_batch_size=True,
        )
        torch.cuda.empty_cache()
    else:
        logger.warning(
            f"Skipping generation of negative clips testing, as ~{config['n_samples_val']} already exist"
        )

    positive_clips = [str(i) for i in positive_test_dir.glob("*.wav")]
    if not positive_clips:
        raise ValueError("No positive test clips were generated; check the Piper setup.")
    duration_in_samples = []
    for _ in range(50):
        _sr, data = scipy.io.wavfile.read(positive_clips[np.random.randint(0, len(positive_clips))])
        duration_in_samples.append(len(data))
    total_length = int(round(np.median(duration_in_samples) / 1000) * 1000) + 12000
    if total_length < 32000 or abs(total_length - 32000) <= 4000:
        total_length = 32000
    config["total_length"] = total_length

    if not (feature_save_dir / "positive_features_train.npy").exists():
        positive_clips_train = [
            str(i) for i in positive_train_dir.glob("*.wav")
        ] * config["augmentation_rounds"]
        positive_clips_train_generator = augment_clips(
            positive_clips_train,
            total_length=config["total_length"],
            batch_size=config["augmentation_batch_size"],
            background_clip_paths=background_paths,
            RIR_paths=rir_paths,
        )
        positive_clips_test = [
            str(i) for i in positive_test_dir.glob("*.wav")
        ] * config["augmentation_rounds"]
        positive_clips_test_generator = augment_clips(
            positive_clips_test,
            total_length=config["total_length"],
            batch_size=config["augmentation_batch_size"],
            background_clip_paths=background_paths,
            RIR_paths=rir_paths,
        )
        negative_clips_train = [
            str(i) for i in negative_train_dir.glob("*.wav")
        ] * config["augmentation_rounds"]
        negative_clips_train_generator = augment_clips(
            negative_clips_train,
            total_length=config["total_length"],
            batch_size=config["augmentation_batch_size"],
            background_clip_paths=background_paths,
            RIR_paths=rir_paths,
        )
        negative_clips_test = [
            str(i) for i in negative_test_dir.glob("*.wav")
        ] * config["augmentation_rounds"]
        negative_clips_test_generator = augment_clips(
            negative_clips_test,
            total_length=config["total_length"],
            batch_size=config["augmentation_batch_size"],
            background_clip_paths=background_paths,
            RIR_paths=rir_paths,
        )

        logger.info(
            "#" * 50 + "\nComputing openwakeword features for generated samples\n" + "#" * 50
        )
        n_cpus = os.cpu_count() or 1
        ncpu = n_cpus if torch.cuda.is_available() else max(1, n_cpus // 2)
        device = "gpu" if torch.cuda.is_available() else "cpu"
        for generator, source_dir, filename in (
            (positive_clips_train_generator, positive_train_dir, "positive_features_train.npy"),
            (negative_clips_train_generator, negative_train_dir, "negative_features_train.npy"),
            (positive_clips_test_generator, positive_test_dir, "positive_features_test.npy"),
            (negative_clips_test_generator, negative_test_dir, "negative_features_test.npy"),
        ):
            compute_features_from_generator(
                generator,
                n_total=len(list(source_dir.iterdir())),
                clip_duration=config["total_length"],
                output_file=str(feature_save_dir / filename),
                device=device,
                ncpu=1 if torch.cuda.is_available() else ncpu,
            )
    else:
        logger.warning(
            "Openwakeword features already exist, skipping data augmentation and feature generation"
        )

    features = openwakeword.utils.AudioFeatures(device="cpu")
    input_shape = features.get_embedding_shape(config["total_length"] // 16000)

    oww = Model(
        n_classes=1,
        input_shape=input_shape,
        model_type=config["model_type"],
        layer_dim=config["layer_size"],
        seconds_per_example=1280 * input_shape[0] / 16000,
    )

    def f(x: Any, n: int = 16) -> Any:
        if n > x.shape[1] or n < x.shape[1]:
            x = np.vstack(x)
            return np.array([x[i : i + n, :] for i in range(0, x.shape[0] - n, n)])
        return x

    data_transforms = {key: f for key in config["feature_data_files"]}
    label_transforms: dict[str, Any] = {}
    for key in ["positive"] + list(config["feature_data_files"]) + ["adversarial_negative"]:
        if key == "positive":
            label_transforms[key] = lambda x: [1 for i in x]
        else:
            label_transforms[key] = lambda x: [0 for i in x]

    config["feature_data_files"]["positive"] = str(
        feature_save_dir / "positive_features_train.npy"
    )
    config["feature_data_files"]["adversarial_negative"] = str(
        feature_save_dir / "negative_features_train.npy"
    )

    batch_generator = mmap_batch_generator(
        config["feature_data_files"],
        n_per_class=config["batch_n_per_class"],
        data_transform_funcs=data_transforms,
        label_transform_funcs=label_transforms,
    )

    class IterDataset(torch.utils.data.IterableDataset[Any]):
        def __init__(self, generator: Any) -> None:
            self.generator = generator

        def __iter__(self) -> Any:
            return self.generator

    n_cpus = max(1, (os.cpu_count() or 1) // 2)
    X_train = torch.utils.data.DataLoader(
        IterDataset(batch_generator),
        batch_size=None,
        num_workers=n_cpus,
        prefetch_factor=16,
    )

    X_val_fp = np.load(config["false_positive_validation_data_path"])
    X_val_fp = np.array(
        [X_val_fp[i : i + input_shape[0]] for i in range(0, X_val_fp.shape[0] - input_shape[0], 1)]
    )
    X_val_fp_labels = np.zeros(X_val_fp.shape[0]).astype(np.float32)
    X_val_fp_loader = torch.utils.data.DataLoader(
        torch.utils.data.TensorDataset(
            torch.from_numpy(X_val_fp), torch.from_numpy(X_val_fp_labels)
        ),
        batch_size=len(X_val_fp_labels),
    )

    X_val_pos = np.load(str(feature_save_dir / "positive_features_test.npy"))
    X_val_neg = np.load(str(feature_save_dir / "negative_features_test.npy"))
    labels = np.hstack((np.ones(X_val_pos.shape[0]), np.zeros(X_val_neg.shape[0]))).astype(
        np.float32
    )
    X_val = torch.utils.data.DataLoader(
        torch.utils.data.TensorDataset(
            torch.from_numpy(np.vstack((X_val_pos, X_val_neg))),
            torch.from_numpy(labels),
        ),
        batch_size=len(labels),
    )

    best_model = oww.auto_train(
        X_train=X_train,
        X_val=X_val,
        false_positive_val_data=X_val_fp_loader,
        steps=config["steps"],
        max_negative_weight=config["max_negative_weight"],
        target_fp_per_hour=config["target_false_positives_per_hour"],
    )

    oww.export_model(model=best_model, model_name=model_name, output_dir=str(output_dir))

    model_path = model_output_path(config)
    if not model_path.is_file():
        raise RuntimeError(f"Training finished but ONNX model was not exported: {model_path}")
    return model_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, required=True, help="folder of 16kHz mono WAV clips")
    parser.add_argument(
        "--config",
        type=Path,
        default=_DEFAULT_CONFIG,
        help=f"training config (default: {_DEFAULT_CONFIG})",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="small CPU smoke run (n_samples=200, n_samples_val=50, steps=1000)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = build_config(args.config)
    clips = validate_samples(args.samples)
    validate_assets(config)
    print(f"Validated {len(clips)} clips; training with {args.config}")

    model_path = run_training(config, smoke=args.smoke)
    target = _ROOT / "models" / f"{config['model_name']}.onnx"
    target.parent.mkdir(parents=True, exist_ok=True)
    if model_path.resolve() != target.resolve():
        shutil.copy2(model_path, target)
    print(f"Model ready: {target} — set wake_word.model_path in config/settings.yaml")


if __name__ == "__main__":
    main()
