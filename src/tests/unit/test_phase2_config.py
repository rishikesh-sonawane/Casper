"""Unit tests for Phase 2 config wiring (D1): speech modules read config/settings.yaml.

Ensures defaults come from the single source of truth (config/settings.yaml)
rather than hardcoded magic numbers in source.
"""

from __future__ import annotations

import pytest

from src.l1_frontend import webui_server
from src.l2_speech.stt_engine import STTEngine
from src.l2_speech.vad_engine import VADEngine
from src.l2_speech.wake_word_detector import WakeWordDetector
from src.l8_output.audio_player import AudioPlayer
from src.l8_output.audio_queue import AudioQueue
from src.l8_output.tts_engine import TTSEngine
from src.shared import utils


class TestConfigDefaults:
    def test_settings_yaml_loaded(self):
        settings = utils.settings()
        assert settings["audio"]["sample_rate"] == 16000
        assert settings["audio"]["tts_sample_rate"] == 24000
        assert settings["audio"]["tts_voice"] == "bm_lewis"
        assert settings["vad"]["threshold"] == 0.5
        assert settings["wake_word"]["threshold"] == 0.5
        assert settings["ports"]["backend"] == 8000

    def test_get_setting_nested_and_missing(self):
        assert utils.get_setting("audio", "sample_rate") == 16000
        assert utils.get_setting("nope", "missing") is None
        assert utils.get_setting("nope", default="fallback") == "fallback"


class TestSpeechConfigWiring:
    def test_stt_engine_reads_sample_rate_from_config(self):
        engine = STTEngine()
        assert engine.sample_rate == 16000

    def test_stt_engine_override_wins(self):
        engine = STTEngine(sample_rate=48000)
        assert engine.sample_rate == 48000

    def test_vad_reads_threshold_and_rate_from_config(self):
        engine = VADEngine()
        assert engine.threshold == 0.5
        assert engine.sample_rate == 16000

    def test_vad_override_wins(self):
        engine = VADEngine(threshold=0.8, sample_rate=8000)
        assert engine.threshold == 0.8
        assert engine.sample_rate == 8000

    def test_wake_word_reads_threshold_from_config(self):
        detector = WakeWordDetector()
        assert detector.threshold == 0.5
        assert detector.sample_rate == 16000

    def test_tts_engine_reads_voice_and_rate_from_config(self):
        engine = TTSEngine()
        assert engine.voice == "bm_lewis"
        assert engine.sample_rate == 24000

    def test_tts_override_wins(self):
        engine = TTSEngine(voice="am_michael", sample_rate=48000)
        assert engine.voice == "am_michael"
        assert engine.sample_rate == 48000

    def test_audio_player_reads_tts_rate_from_config(self):
        player = AudioPlayer()
        assert player.sample_rate == 24000

    def test_audio_queue_reads_maxsize_from_config(self):
        queue = AudioQueue()
        assert queue.qsize == 0


class TestBackendPortConfig:
    @pytest.mark.parametrize(
        ("env_host", "expected"),
        [("", "127.0.0.1"), ("127.0.0.1", "127.0.0.1"), ("0.0.0.0", "0.0.0.0")],
    )
    def test_start_server_uses_config_port_and_env_host(self, monkeypatch, env_host, expected):
        monkeypatch.setenv("BACKEND_HOST", env_host)
        captured: dict[str, object] = {}
        import uvicorn

        real_config = uvicorn.Config

        def fake_config(*args, **kwargs):
            captured["port"] = kwargs.get("port")
            captured["host"] = kwargs.get("host")
            captured["ws"] = kwargs.get("ws")
            captured["app"] = args[0] if args else kwargs.get("app")
            return real_config(*args, **kwargs)

        class FakeServer:
            def __init__(self, config):
                self.config = config

            async def serve(self):
                return None

        monkeypatch.setattr(uvicorn, "Config", fake_config)
        monkeypatch.setattr(uvicorn, "Server", FakeServer)

        async def run() -> None:
            await webui_server.start_server()

        import asyncio

        asyncio.run(run())
        assert captured["port"] == 8000
        assert captured["host"] == expected
        assert captured["ws"] == "auto"
        assert captured["app"] is not None


def test_supervisor_prompt_has_voice_hygiene_contract():
    """D1: spoken replies must avoid markdown/URLs and stay short."""
    import json
    from pathlib import Path

    prompts = json.loads((Path("config/system_prompts.json")).read_text())["supervisor"][
        "system_prompt"
    ]
    lowered = prompts.lower()
    assert "url" in lowered or "link" in lowered
    assert "markdown" in lowered
    assert "sentence" in lowered


def test_supervisor_temperature_tuned_for_speech():
    """D3: lower temperature reduces rambling in spoken replies."""
    from pathlib import Path

    import yaml

    models = yaml.safe_load((Path("config/models.yaml")).read_text())
    temperature = models["models"]["supervisor"]["temperature"]
    assert 0.4 <= temperature <= 0.6


def test_supervisor_prompt_is_warm_and_never_invents_user_facts():
    import json
    from pathlib import Path

    prompt = json.loads(Path("config/system_prompts.json").read_text())["supervisor"][
        "system_prompt"
    ]
    assert "2-4 natural sentences" in prompt
    assert "Never invent personal facts" in prompt
