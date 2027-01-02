"""The backup transcriber runs only for dropped speech; names are spelled right."""

from __future__ import annotations

from src.l2_speech import backup_stt
from src.l2_speech.voice_session import VoiceSession
from src.shared.data_structures import STTResult


class _Pipe:
    class stt:
        text = ""

        @classmethod
        def end(cls, *, final: bool = True) -> STTResult:
            return STTResult(text=cls.text, confidence=1.0, is_final=final)

    vad = None


def _finish(monkeypatch, heard: str, speech_frames: int) -> tuple[str, int]:
    asked: list[bytes] = []

    def backup(pcm: bytes) -> str:
        asked.append(pcm)
        return "hey kasper"

    monkeypatch.setattr(backup_stt, "transcribe", backup)
    _Pipe.stt.text = heard
    session = VoiceSession(_Pipe(), min_speech_frames=5, provider="heuristic")
    session._speech_frames = speech_frames
    return session.finish().text, len(asked)


def test_speech_that_came_out_empty_is_transcribed_again(monkeypatch):
    assert _finish(monkeypatch, "", 10) == ("hey Casper", 1)


def test_words_and_silence_are_left_alone(monkeypatch):
    assert _finish(monkeypatch, "Casp, save that", 10) == ("Casper, save that", 0)
    assert _finish(monkeypatch, "", 0) == ("", 0)


def test_spelling_leaves_other_words_alone():
    assert backup_stt.fix_spelling("Casperian caspase") == "Casperian caspase"
