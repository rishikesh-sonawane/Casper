"""Unit tests for the TTS engine (L8)."""

from __future__ import annotations

import sys
import types
from typing import Any

import numpy as np

from src.l8_output import tts_engine
from src.l8_output.tts_engine import (
    TTSEngine,
    _KokoroBackend,
    _Qwen3Backend,
    sanitize_for_speech,
)


class TestSanitizeForSpeech:
    def test_strips_emoji(self):
        assert sanitize_for_speech("Hi 😊") == "Hi"

    def test_keeps_plain_words(self):
        assert sanitize_for_speech("Hello, how are you?") == "Hello, how are you?"

    def test_normalizes_whitespace(self):
        assert sanitize_for_speech("  a   b  ") == "a b"

    def test_strips_multiple_emojis(self):
        assert sanitize_for_speech("🎉 party 🥳 time") == "party time"

    def test_strips_markdown_bold(self):
        assert sanitize_for_speech("Use **LLaMA 2** or *Phi-3*.") == "Use LLaMA 2 or Phi-3."

    def test_strips_quotes(self):
        assert sanitize_for_speech('He said "hello" and left.') == "He said hello and left."

    def test_strips_curly_quotes(self):
        assert (
            sanitize_for_speech("It was \u201cthe best\u201d of times.")
            == "It was the best of times."
        )

    def test_keeps_apostrophes_in_contractions(self):
        assert sanitize_for_speech("Don't worry, I'm here.") == "Don't worry, I'm here."

    def test_strips_code_spans(self):
        assert sanitize_for_speech("Run `make test` now.") == "Run make test now."

    def test_strips_symbols(self):
        assert sanitize_for_speech("a * b _ c ~ d | e") == "a b c d e"

    def test_strips_heading_and_bullet_markers(self):
        assert sanitize_for_speech("- first item\n# heading") == "first item heading"

    def test_strips_numbered_list_markers(self):
        assert (
            sanitize_for_speech("1. First item\n2. Second item\n3) Third item")
            == "First item Second item Third item"
        )

    def test_url_becomes_spoken_form(self):
        assert (
            sanitize_for_speech("See https://www.casper-ai.dev/docs now")
            == "See casper ai dot dev now"
        )

    def test_bare_www_url_strips_scheme(self):
        assert sanitize_for_speech("go to www.example.com today") == "go to example dot com today"

    def test_url_drops_path_query_and_port(self):
        assert (
            sanitize_for_speech("https://example.com:8080/a/b?q=1 done") == "example dot com done"
        )

    def test_dotted_acronym_undotted(self):
        assert sanitize_for_speech("Made in the U.S.A. today") == "Made in the USA today"
        assert sanitize_for_speech("He lives in the U.K.") == "He lives in the UK"


class _FakeResult:
    def __init__(self, audio: Any, sample_rate: int = 24000):
        self.audio = np.array(audio, dtype=np.float32)
        self.sample_rate = sample_rate


def _fake_kokoro_engine(
    results: list[_FakeResult], calls: list[dict[str, Any]] | None = None
) -> Any:
    class FakeKokoro:
        def generate(self, text, voice, sample_rate, speed=1.0):
            if calls is not None:
                calls.append({"text": text, "voice": voice, "speed": speed})
            return results[0]

        def generate_stream(self, text, voice, speed, sample_rate):
            for result in results:
                yield result.audio

        def list_voices(self):
            return ["af_sky", "am_michael"]

    return FakeKokoro()


def _install_fake_mlx_audio(
    monkeypatch: Any,
    results: list[_FakeResult],
    *,
    speakers: tuple[str, ...] = ("Ryan", "Aiden"),
    calls: list[dict[str, Any]] | None = None,
) -> None:
    """Install a fake ``mlx_audio`` package so the backend can import it."""

    class FakeModel:
        def generate_custom_voice(self, **kwargs):
            if calls is not None:
                calls.append(kwargs)
            yield from results

        def get_supported_speakers(self):
            return list(speakers)

    root = types.ModuleType("mlx_audio")
    tts = types.ModuleType("mlx_audio.tts")
    utils = types.ModuleType("mlx_audio.tts.utils")
    monkeypatch.setattr(utils, "load_model", lambda model_id: FakeModel(), raising=False)
    monkeypatch.setattr(root, "tts", tts, raising=False)
    monkeypatch.setattr(tts, "utils", utils, raising=False)
    monkeypatch.setitem(sys.modules, "mlx_audio", root)
    monkeypatch.setitem(sys.modules, "mlx_audio.tts", tts)
    monkeypatch.setitem(sys.modules, "mlx_audio.tts.utils", utils)


class TestKokoroBackend:
    def test_synthesize_converts_float_audio_to_pcm(self):
        backend = _KokoroBackend("af_sky", 24000)
        backend.engine = _fake_kokoro_engine([_FakeResult([0.0, 0.5, -0.5])])
        pcm = backend.synthesize("hi")
        assert pcm is not None
        assert len(pcm) == 6  # 3 samples * 2 bytes
        assert pcm == np.array([0, 16383, -16383], dtype=np.int16).tobytes()

    def test_synthesize_passes_speed(self):
        calls: list[dict[str, Any]] = []
        backend = _KokoroBackend("af_sky", 24000)
        backend.engine = _fake_kokoro_engine([_FakeResult([0.0, 0.1])], calls)
        assert backend.synthesize("hi", speed=0.9) is not None
        assert calls[0]["speed"] == 0.9

    def test_synthesize_without_engine_returns_none(self):
        assert _KokoroBackend("af_sky", 24000).synthesize("hi") is None

    def test_streaming_yields_pcm_chunks(self):
        backend = _KokoroBackend("af_sky", 24000)
        backend.engine = _fake_kokoro_engine([_FakeResult([0.0, 0.5]), _FakeResult([-0.5, 1.0])])
        chunks = list(backend.synthesize_stream("Hello world"))
        assert len(chunks) == 2
        assert chunks[0] == np.array([0, 16383], dtype=np.int16).tobytes()

    def test_list_voices_delegates_to_engine(self):
        backend = _KokoroBackend("af_sky", 24000)
        backend.engine = _fake_kokoro_engine([])
        assert backend.list_voices() == ["af_sky", "am_michael"]

    def test_list_voices_empty_without_engine(self):
        assert _KokoroBackend("af_sky", 24000).list_voices() == []


class TestQwen3Backend:
    def test_load_and_synthesize(self, monkeypatch):
        calls: list[dict[str, Any]] = []
        _install_fake_mlx_audio(monkeypatch, [_FakeResult([0.0, 0.5])], calls=calls)
        backend = _Qwen3Backend(None, 24000)
        assert backend.load() is True
        assert backend.loaded is True
        assert backend.synthesize("Hello") is not None
        assert calls[0]["speaker"] == "Aiden"
        assert calls[0]["language"] == "English"
        assert calls[0]["stream"] is False

    def test_load_returns_false_without_mlx_audio(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "mlx_audio", None)
        backend = _Qwen3Backend(None, 24000)
        assert backend.load() is False
        assert backend.loaded is False
        assert backend.synthesize("hi") is None

    def test_list_voices(self, monkeypatch):
        _install_fake_mlx_audio(monkeypatch, [], speakers=("Ryan", "Aiden", "Serena"))
        backend = _Qwen3Backend(None, 24000)
        backend.load()
        assert backend.list_voices() == ["Ryan", "Aiden", "Serena"]

    def test_sample_rate_mismatch_is_refused(self, monkeypatch):
        _install_fake_mlx_audio(monkeypatch, [_FakeResult([0.0, 0.5], sample_rate=16000)])
        backend = _Qwen3Backend(None, 24000)
        backend.load()
        assert backend.synthesize("hi") is None

    def test_streaming_passes_streaming_interval(self, monkeypatch):
        calls: list[dict[str, Any]] = []
        _install_fake_mlx_audio(
            monkeypatch, [_FakeResult([0.0, 0.5]), _FakeResult([-0.5])], calls=calls
        )
        backend = _Qwen3Backend(None, 24000)
        backend.load()
        chunks = list(backend.synthesize_stream("Hello world"))
        assert len(chunks) == 2
        assert calls[0]["stream"] is True
        assert calls[0]["streaming_interval"] == 0.32

    def test_voice_override(self, monkeypatch):
        calls: list[dict[str, Any]] = []
        _install_fake_mlx_audio(monkeypatch, [_FakeResult([0.0])], calls=calls)
        backend = _Qwen3Backend("Aiden", 24000)
        backend.load()
        backend.synthesize("hi")
        assert backend.voice == "Aiden"
        assert calls[0]["speaker"] == "Aiden"

    def test_instruct_is_optional(self, monkeypatch):
        calls: list[dict[str, Any]] = []
        _install_fake_mlx_audio(monkeypatch, [_FakeResult([0.0])], calls=calls)
        backend = _Qwen3Backend(None, 24000)
        assert backend.instruct == ""
        backend.load()
        backend.synthesize("hi")
        assert "instruct" not in calls[0]

    def test_instruct_is_forwarded_when_configured(self, monkeypatch):
        calls: list[dict[str, Any]] = []
        _install_fake_mlx_audio(monkeypatch, [_FakeResult([0.0])], calls=calls)

        def fake_get_setting(section: str, key: str, default: Any = None) -> Any:
            if key == "qwen3":
                return {"instruct": "calm formal British accent"}
            return default

        monkeypatch.setattr(tts_engine, "get_setting", fake_get_setting)
        backend = _Qwen3Backend(None, 24000)
        backend.load()
        backend.synthesize("hi")
        assert calls[0]["instruct"] == "calm formal British accent"


class TestTTSEngine:
    def test_synthesize_returns_none_without_model(self):
        engine = TTSEngine()
        assert engine.synthesize("hello") is None

    def test_load_model_handles_missing_kokoro(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "kokoro_mlx", None)
        engine = TTSEngine(provider="kokoro")
        engine.load_model()  # should not raise
        assert engine.loaded is False

    def test_defaults(self):
        engine = TTSEngine()
        assert engine.provider == "qwen3"
        assert engine.fallback_provider == "kokoro"
        assert engine.voice == "Aiden"
        assert engine.sample_rate == 24000

    def test_overrides_wins(self):
        engine = TTSEngine(voice="am_michael", sample_rate=48000)
        assert engine.voice == "am_michael"
        assert engine.sample_rate == 48000

    def test_provider_comes_from_config(self, monkeypatch):
        def fake_get_setting(section, key, default=None):
            values = {
                "tts_provider": "qwen3",
                "tts_fallback_provider": "kokoro",
                "tts_sample_rate": 24000,
                "tts_voice": "af_sky",
                "qwen3": {"voice": "Ryan"},
            }
            return values.get(key, default)

        monkeypatch.setattr(tts_engine, "get_setting", fake_get_setting)
        engine = TTSEngine()
        assert engine.provider == "qwen3"
        assert engine.voice == "Ryan"

    def test_split_sentences(self):
        engine = TTSEngine()
        sentences = engine.split_sentences("Hello world. How are you? Fine!")
        assert sentences == ["Hello world.", " How are you?", " Fine!"]

    def test_split_sentences_trailing_partial(self):
        engine = TTSEngine()
        assert engine.split_sentences("Hello world. Still writing") == ["Hello world."]

    def test_split_sentences_no_boundary(self):
        engine = TTSEngine()
        assert engine.split_sentences("no punctuation here") == []

    def test_loaded_flag(self):
        engine = TTSEngine()
        assert engine.loaded is False
        assert engine.active_provider is None
        assert engine.model_id == ""

    def test_synthesize_chunk_delegates(self):
        engine = TTSEngine()
        assert engine.synthesize_chunk("hi") is None

    def test_synthesize_sanitizes_before_backend(self, monkeypatch):
        seen: list[str] = []

        def fake_synthesize(self: _KokoroBackend, text: str, speed: float = 1.0) -> bytes:
            seen.append(text)
            return b"x"

        monkeypatch.setattr(_KokoroBackend, "synthesize", fake_synthesize)
        engine = TTSEngine()
        engine._backend = _KokoroBackend("af_sky", 24000)
        assert engine.synthesize("Hi **there** 😊") == b"x"
        assert seen == ["Hi there"]

    def test_falls_back_when_selected_provider_fails(self, monkeypatch):
        monkeypatch.setattr(_Qwen3Backend, "load", lambda self, model_id=None: False)

        def kokoro_load(self, model_id=None):
            self.engine = _fake_kokoro_engine([_FakeResult([0.0, 0.5])])
            return True

        monkeypatch.setattr(_KokoroBackend, "load", kokoro_load)
        engine = TTSEngine(provider="qwen3")
        engine.load_model()
        assert engine.loaded is True
        assert engine.active_provider == "kokoro"
        assert engine.provider == "qwen3"

    def test_no_fallback_when_disabled(self, monkeypatch):
        monkeypatch.setattr(_Qwen3Backend, "load", lambda self, model_id=None: False)

        def fake_get_setting(section, key, default=None):
            if key == "tts_fallback_provider":
                return "none"
            return default

        monkeypatch.setattr(tts_engine, "get_setting", fake_get_setting)
        engine = TTSEngine(provider="qwen3")
        engine.load_model()
        assert engine.loaded is False

    def test_unknown_provider_does_not_raise(self, monkeypatch):
        monkeypatch.setattr(_KokoroBackend, "load", lambda self, model_id=None: False)
        engine = TTSEngine(provider="bogus")
        engine.load_model()
        assert engine.loaded is False


def test_load_model_loads_the_backend_once(monkeypatch):
    engine = TTSEngine()
    loads: list[str] = []

    def fake_load(provider: str, model_id: str | None) -> bool:
        loads.append(provider)
        engine._backend = object()  # type: ignore[assignment]
        return True

    monkeypatch.setattr(engine, "_load", fake_load)
    engine.load_model()
    engine.load_model()
    assert loads == [engine.provider]
