"""Only a clearly different voice is turned away; doubt lets the user interrupt."""

from __future__ import annotations

import json

import numpy as np
import pytest

from src.l1_frontend import webui_server
from src.l2_speech import voice_match

LOUD = (np.ones(16000 * 2, dtype="<i2") * 5000).tobytes()
SHORT = (np.ones(8000, dtype="<i2") * 5000).tobytes()


@pytest.fixture
def profile(monkeypatch, tmp_path):
    path = tmp_path / "voice.npy"
    np.save(path, np.array([1.0, 0.0]))
    monkeypatch.setattr(voice_match, "profile_path", lambda: path)
    monkeypatch.setattr(voice_match, "enrolled", lambda: True)


@pytest.mark.parametrize(("vector", "other"), [((1.0, 0.0), False), ((0.0, 1.0), True)])
def test_compares_with_the_enrolled_voice(profile, monkeypatch, vector, other):
    monkeypatch.setattr(voice_match, "embed", lambda audio: np.array(vector))
    assert voice_match.someone_else(LOUD) is other


def test_too_little_speech_or_a_broken_model_is_not_held_against_the_user(profile, monkeypatch):
    monkeypatch.setattr(voice_match, "embed", lambda audio: 1 / 0)
    assert voice_match.someone_else(SHORT) is None
    assert voice_match.someone_else(LOUD) is None


def test_off_until_enrolled(monkeypatch):
    monkeypatch.setattr(voice_match, "enrolled", lambda: False)
    assert voice_match.someone_else(LOUD) is None


@pytest.mark.parametrize(
    ("other", "words", "long", "stops"),
    [
        (False, "", True, True),  # you, still talking
        (True, "and now the weather", True, False),  # a TV
        (True, "no, stop", True, True),  # stop words work for anyone
        (True, "Hey Caspar", True, True),  # however it is spelled
        (False, "mm hmm", False, False),
    ],
)
async def test_who_may_talk_over_a_reply(monkeypatch, other, words, long, stops):
    sent: list[str] = []

    class Socket:
        async def send_text(self, text: str) -> None:
            sent.append(text)

    class Pipe:
        class stt:
            @staticmethod
            def transcribe(clip: bytes, *, final: bool) -> object:
                return type("Result", (), {"text": words})

        @staticmethod
        def load_models() -> None:
            pass

    monkeypatch.setattr(voice_match, "someone_else", lambda pcm: other)
    await webui_server._judge_barge_in(Socket(), Pipe(), b"", long=long)  # type: ignore[arg-type]
    assert json.loads(sent[-1])["interrupt"] is stops


async def test_a_scrap_after_another_voice_is_theirs(monkeypatch):
    sent: list[str] = []

    class Socket:
        async def send_text(self, text: str) -> None:
            sent.append(text)

    class Pipe:
        class stt:
            @staticmethod
            def transcribe(clip: bytes, *, final: bool) -> object:
                return type("Result", (), {"text": "sport."})

        @staticmethod
        def load_models() -> None:
            pass

    socket = Socket()
    for verdict, long in ((True, True), (None, False)):
        monkeypatch.setattr(voice_match, "someone_else", lambda pcm, v=verdict: v)
        await webui_server._judge_barge_in(socket, Pipe(), b"", long=long)  # type: ignore[arg-type]
    assert [json.loads(m)["interrupt"] for m in sent] == [False, False]
