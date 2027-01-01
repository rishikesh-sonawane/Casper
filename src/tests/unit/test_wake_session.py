"""Unit tests for the always-on wake session (B1)."""

from __future__ import annotations

import struct

from src.l2_speech.wake_session import WakeSession

# openWakeWord needs 1280 samples (80ms @ 16kHz) per predict() call.
FRAME = struct.pack("<1280h", *([100] * 1280))
QUIET = struct.pack("<1280h", *([0] * 1280))


class FakeDetector:
    def __init__(self, trigger_after: int = 2) -> None:
        self.trigger_after = trigger_after
        self.frames = 0

    def process_frame(self, pcm: bytes) -> bool:
        self.frames += 1
        return self.frames >= self.trigger_after


class FakeWakeWordDetector:
    def __init__(self, trigger_after: int = 2) -> None:
        self.detector = FakeDetector(trigger_after)
        self.loaded = 0

    def load_model(self) -> None:
        self.loaded += 1

    def process_frame(self, pcm: bytes) -> bool:
        return self.detector.process_frame(pcm)


def test_wake_fires_after_enough_frames_and_latches():
    fake = FakeWakeWordDetector(trigger_after=2)
    session = WakeSession(detector=fake)
    assert session.add_pcm(FRAME) is False
    assert fake.loaded == 1
    assert session.add_pcm(FRAME) is True
    # latched: further audio does not re-trigger until reset
    assert session.add_pcm(FRAME) is False


def test_short_chunks_are_buffered_into_model_frames():
    fake = FakeWakeWordDetector(trigger_after=1)
    session = WakeSession(detector=fake)
    half = FRAME[:1280]  # 640 samples
    assert session.add_pcm(half) is False
    assert fake.detector.frames == 0
    assert session.add_pcm(half) is True
    assert fake.detector.frames == 1


def test_reset_rearms_detection():
    fake = FakeWakeWordDetector(trigger_after=1)
    session = WakeSession(detector=fake)
    assert session.add_pcm(FRAME) is True
    session.reset()
    assert session.add_pcm(FRAME) is True


def test_load_failure_does_not_kill_the_loop():
    class FailingLoader:
        loaded = False

        def load_model(self) -> None:
            raise ValueError("Tried to import the tflite runtime")

        def process_frame(self, pcm: bytes) -> bool:
            raise AssertionError("process_frame must not be called while unloaded")

    session = WakeSession(detector=FailingLoader())
    assert session.add_pcm(FRAME) is False
