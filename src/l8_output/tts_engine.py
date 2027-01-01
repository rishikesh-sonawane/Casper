"""Layer 8: config-selectable streaming TTS (Kokoro or Qwen3-TTS).

Runs in a separate Python 3.12 venv (``.venv-tts``) because kokoro-mlx
requires Python <3.13. See ``requirements-tts.txt`` and ``docs/SETUP.md``.

``audio.tts_provider`` selects the backend; ``audio.tts_fallback_provider``
is used when the selected backend cannot load. Kokoro stays the default.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Iterator
from typing import Any

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l8.tts")

_EMOJI_RE = re.compile(
    "["
    "\U0001f000-\U0001faff"  # misc symbols, emoticons, pictographs, flags
    "\U00002600-\U000027bf"  # misc symbols + dingbats
    "\U0001f900-\U0001f9ff"  # supplemental symbols
    "\U00002b00-\U00002bff"  # misc symbols arrows
    "\U0000fe00-\U0000fe0f"  # variation selectors
    "\U00002702-\U000027b0"  # dingbats
    "]",
    re.UNICODE,
)

# Symbols that espeak-ng (kokoro's phonemizer) would read aloud as words:
#   * "asterisk"   " "quote"    ` "backtick"   # "hash"    _ "underscore"
#   ~ "tilde"      | "bar"      ^ "caret"      \ "backslash"
#   [ ] { } < >  read as "open/close bracket", etc.
_MARKDOWN_SYMBOLS_RE = re.compile(r"[\*\`#_>\|~^\\\[\]{}<>•]")
_QUOTE_RE = re.compile(r"[\"“”„‟]")
_CODE_SPAN_RE = re.compile(r"`+([^`]*)`+")
_BOLD_RE = re.compile(r"\*{1,2}([^*\n]*)\*{1,2}")
_HEADING_RE = re.compile(r"(?m)^\s*(?:#+\s*|[>*•\-]\s*)")
_URL_RE = re.compile(r"https?://[^\s<>()\"']+|www\.[^\s<>()\"']+", re.IGNORECASE)
_LIST_MARKER_RE = re.compile(r"(?m)^\s*(?:[-*+]|\d+[.)])\s+")
_DOTTED_ACRONYM_RE = re.compile(r"\b(?:[A-Z]\.){2,}")


def _url_to_spoken(url: str) -> str:
    """Reduce a URL to its speakable host: ``https://a-b.dev/x`` → ``a b dot dev``."""
    host = re.sub(r"^(?:https?://)?(?:www\.)?", "", url, flags=re.IGNORECASE)
    host = re.split(r"[/?#]", host, maxsplit=1)[0]
    host = re.sub(r":\d+$", "", host)
    host = host.rstrip(".,;:!?")
    return host.replace("-", " ").replace(".", " dot ")


def sanitize_for_speech(text: str) -> str:
    """Remove emoji/symbols/markdown that TTS would try to speak as words.

    E.g. "😊" would otherwise be spoken as "smiling face with smiling eyes"
    and "**LLaMA**" as "asterisk asterisk LLM asterisk asterisk".
    Also converts URLs to a spoken host form ("example dot com"), strips
    numbered-list markers, undots dotted acronyms (U.S.A. → USA), and
    normalizes whitespace so the result reads naturally.
    """
    text = _EMOJI_RE.sub("", text)
    text = _URL_RE.sub(lambda m: _url_to_spoken(m.group(0)), text)
    text = _LIST_MARKER_RE.sub("", text)
    text = _DOTTED_ACRONYM_RE.sub(lambda m: m.group(0).replace(".", ""), text)
    text = _CODE_SPAN_RE.sub(r"\1", text)
    text = _BOLD_RE.sub(r"\1", text)
    text = _QUOTE_RE.sub("", text)
    text = _MARKDOWN_SYMBOLS_RE.sub("", text)
    text = _HEADING_RE.sub("", text)
    return " ".join(text.split())


def _to_pcm(samples: Any, sample_rate: int, *, actual_rate: int | None = None) -> bytes | None:
    """Convert a float waveform in [-1, 1] to 16-bit PCM bytes.

    Refuses audio whose real sample rate differs from the configured rate:
    playing it at the wrong rate would change speed and pitch.
    """
    if actual_rate is not None and int(actual_rate) != int(sample_rate):
        logger.error(
            "TTS sample rate %s Hz does not match configured %s Hz; refusing audio",
            actual_rate,
            sample_rate,
        )
        return None
    import numpy as np

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


class _KokoroBackend:
    """Kokoro-82M backend via kokoro-mlx (the fallback provider)."""

    name = "kokoro"
    default_model = "mlx-community/Kokoro-82M-bf16"

    def __init__(self, voice: str, sample_rate: int) -> None:
        self.voice = voice
        self.sample_rate = sample_rate
        self.engine: Any | None = None
        self.model_id = self.default_model

    @property
    def loaded(self) -> bool:
        return self.engine is not None

    def load(self, model_id: str | None = None) -> bool:
        self.model_id = model_id or self.default_model
        try:
            from kokoro_mlx import KokoroTTS
        except ImportError:
            logger.warning("kokoro-mlx not installed (use .venv-tts)")
            return False
        try:
            self.engine = KokoroTTS.from_pretrained(self.model_id)
        except Exception as exc:  # noqa: BLE001 — any load failure activates fallback
            logger.warning("Kokoro TTS load failed: %s", exc)
            return False
        logger.info("Kokoro TTS loaded (voice=%s)", self.voice)
        return True

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None:
        if self.engine is None:
            return None
        result = self.engine.generate(
            text, voice=self.voice, speed=speed, sample_rate=self.sample_rate
        )
        return _to_pcm(result.audio, self.sample_rate)

    def synthesize_stream(self, text: str, *, speed: float = 1.0) -> Iterator[bytes]:
        if self.engine is None:
            return
        for audio in self.engine.generate_stream(
            text, voice=self.voice, speed=speed, sample_rate=self.sample_rate
        ):
            pcm = _to_pcm(audio, self.sample_rate)
            if pcm:
                yield pcm

    def list_voices(self) -> list[str]:
        if self.engine is None:
            return []
        return list(self.engine.list_voices())


class _Qwen3Backend:
    """Qwen3-TTS CustomVoice backend via mlx-audio."""

    name = "qwen3"
    default_model = "mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-6bit"

    def __init__(self, voice: str | None, sample_rate: int) -> None:
        cfg: dict[str, Any] = get_setting("audio", "qwen3", default={}) or {}
        self.voice = voice or str(cfg.get("voice", "Ryan"))
        self.instruct = str(cfg.get("instruct", "") or "")
        self.language = str(cfg.get("language", "English"))
        self.streaming_interval = float(cfg.get("streaming_interval", 0.32))
        self.sample_rate = sample_rate
        self.model_id = str(cfg.get("model", self.default_model))
        self.model: Any | None = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self, model_id: str | None = None) -> bool:
        self.model_id = model_id or self.model_id
        try:
            from mlx_audio.tts.utils import load_model
        except ImportError:
            logger.warning("mlx-audio not installed (pip install -r requirements-tts.txt)")
            return False
        try:
            self.model = load_model(self.model_id)
        except Exception as exc:  # noqa: BLE001 — any load failure activates fallback
            logger.warning("Qwen3-TTS load failed (%s): %s", self.model_id, exc)
            return False
        logger.info("Qwen3-TTS loaded (model=%s, voice=%s)", self.model_id, self.voice)
        return True

    def _generate(self, text: str, *, stream: bool) -> Any:
        assert self.model is not None
        kwargs: dict[str, Any] = {
            "text": text,
            "speaker": self.voice,
            "language": self.language,
            "stream": stream,
        }
        if self.instruct:
            kwargs["instruct"] = self.instruct
        if stream:
            kwargs["streaming_interval"] = self.streaming_interval
        return self.model.generate_custom_voice(**kwargs)

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None:
        """Synthesize one line. ``speed`` is ignored: CustomVoice has no rate control."""
        if self.model is None:
            return None
        try:
            for result in self._generate(text, stream=False):
                pcm = _to_pcm(
                    result.audio, self.sample_rate, actual_rate=getattr(result, "sample_rate", None)
                )
                if pcm:
                    return pcm
        except Exception as exc:  # noqa: BLE001 — a failed line must not crash playback
            logger.error("Qwen3-TTS synthesis failed: %s", exc)
        return None

    def synthesize_stream(self, text: str, *, speed: float = 1.0) -> Iterator[bytes]:
        """Yield the backend's chunks; offline backends yield a single chunk."""
        if self.model is None:
            return
        try:
            for result in self._generate(text, stream=True):
                pcm = _to_pcm(
                    result.audio, self.sample_rate, actual_rate=getattr(result, "sample_rate", None)
                )
                if pcm:
                    yield pcm
        except Exception as exc:  # noqa: BLE001 — a failed line must not crash playback
            logger.error("Qwen3-TTS streaming failed: %s", exc)

    def list_voices(self) -> list[str]:
        if self.model is None:
            return []
        getter = getattr(self.model, "get_supported_speakers", None)
        if getter is None:
            return []
        try:
            return list(getter())
        except Exception as exc:  # noqa: BLE001 — voice listing is best-effort
            logger.warning("Qwen3-TTS voice listing failed: %s", exc)
            return []


def _limit_mlx_cache() -> None:
    try:
        import mlx.core as mx
    except ImportError:
        return
    mx.set_cache_limit(int(get_setting("audio", "mlx_cache_mb", default=256)) * 2**20)


class TTSEngine:
    """Synthesizes speech, selecting the backend from ``audio.tts_provider``.

    The public contract is unchanged for callers: PCM16 mono at
    ``audio.tts_sample_rate``. If the selected backend cannot load, the
    configured fallback (Kokoro by default) is used instead.
    """

    def __init__(
        self,
        voice: str | None = None,
        sample_rate: int | None = None,
        provider: str | None = None,
    ) -> None:
        self.sample_rate = sample_rate or int(
            get_setting("audio", "tts_sample_rate", default=24000)
        )
        self.provider = (
            provider or str(get_setting("audio", "tts_provider", default="kokoro"))
        ).lower()
        self.fallback_provider = str(
            get_setting("audio", "tts_fallback_provider", default="kokoro")
        ).lower()
        self._voice_override = voice
        self._backend: _KokoroBackend | _Qwen3Backend | None = None
        self._active_provider: str | None = None
        # An interrupted reply can still be finishing a sentence when the next
        # one starts; the engines are not safe to call from two threads.
        self._lock = threading.RLock()
        self.voice = voice or self._configured_voice(self.provider)

    @staticmethod
    def _configured_voice(provider: str) -> str:
        if provider == "qwen3":
            cfg = get_setting("audio", "qwen3", default={}) or {}
            return str(cfg.get("voice", "Ryan"))
        return str(get_setting("audio", "tts_voice", default="af_sky"))

    def _make_backend(self, provider: str) -> _KokoroBackend | _Qwen3Backend | None:
        override = self._voice_override if provider == self.provider else None
        if provider == "kokoro":
            voice = override or str(get_setting("audio", "tts_voice", default="af_sky"))
            return _KokoroBackend(voice, self.sample_rate)
        if provider == "qwen3":
            return _Qwen3Backend(override, self.sample_rate)
        logger.warning("Unknown TTS provider %r (expected kokoro|qwen3)", provider)
        return None

    def _load(self, provider: str, model_id: str | None) -> bool:
        backend = self._make_backend(provider)
        if backend is None or not backend.load(model_id):
            return False
        self._backend = backend
        self._active_provider = backend.name
        self.voice = backend.voice
        return True

    def load_model(self, model_id: str | None = None) -> None:
        with self._lock:
            if self._backend is not None and model_id is None:
                return
            _limit_mlx_cache()
            if self._load(self.provider, model_id):
                return
            fallback = self.fallback_provider
            if fallback in ("", "none") or fallback == self.provider:
                return
            logger.warning(
                "TTS provider %r unavailable; falling back to %r", self.provider, fallback
            )
            if self._load(fallback, None):
                logger.warning("TTS is running on fallback provider %r", fallback)

    @property
    def loaded(self) -> bool:
        return self._backend is not None

    @property
    def active_provider(self) -> str | None:
        """Provider actually in use (differs from ``provider`` after a fallback)."""
        return self._active_provider

    @property
    def model_id(self) -> str:
        return self._backend.model_id if self._backend is not None else ""

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes | None:
        """Return raw PCM (PCM16 at ``sample_rate``) bytes for the given text.

        ``speed`` is a speaking-rate multiplier (>1 faster, <1 slower) used
        for emotion-based prosody. Backends without rate control ignore it.
        """
        if self._backend is None:
            return None
        text = sanitize_for_speech(text)
        if not text:
            return None
        with self._lock:
            return self._backend.synthesize(text, speed=speed)

    def list_voices(self) -> list[str]:
        """Available voices for the active backend (empty until loaded)."""
        if self._backend is None:
            return []
        return self._backend.list_voices()

    def synthesize_stream(self, text: str, *, speed: float = 1.0) -> Iterator[bytes]:
        """Yield PCM chunks, or one full chunk if the backend cannot stream."""
        if self._backend is None:
            return
        text = sanitize_for_speech(text)
        if not text:
            return
        with self._lock:
            yield from self._backend.synthesize_stream(text, speed=speed)

    def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes | None:
        """Synthesize one sentence chunk into PCM bytes."""
        return self.synthesize(text, speed=speed)

    def split_sentences(self, text: str) -> list[str]:
        """Split text into complete sentences (trailing partial is excluded).

        Used for streaming playback: complete sentences get synthesized
        immediately; the trailing partial stays buffered until it completes.
        Delegates to the shared splitter in ``src.shared.text_utils``.
        """
        from src.shared.text_utils import split_speech_sentences

        return split_speech_sentences(text)
