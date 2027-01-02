"""Nothing Casper loads may report home."""

import os

import src  # noqa: F401 - importing the package sets the switch


def test_onnxruntime_telemetry_is_off() -> None:
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
