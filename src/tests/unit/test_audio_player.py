"""Unit tests for the audio player (L8, barge-in)."""

from __future__ import annotations

import numpy as np

from src.l8_output.audio_player import AudioPlayer


class TestAudioPlayer:
    def test_defaults_read_from_config(self):
        player = AudioPlayer()
        assert player.sample_rate == 24000

    def test_interrupt_sets_stop_event(self):
        player = AudioPlayer()
        assert player._stop_event.is_set() is False
        player.interrupt()
        assert player._stop_event.is_set() is True

    def test_play_blocking_without_sounddevice_is_noop(self, monkeypatch):
        import builtins

        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "sounddevice":
                raise ImportError("not installed")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", fake_import)
        player = AudioPlayer()
        player.play_blocking(np.zeros(100, dtype=np.int16).tobytes())  # no raise
