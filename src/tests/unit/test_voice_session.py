"""Unit tests for the streaming voice session (B2 endpointing, B3 partials)."""

from __future__ import annotations

import struct
from typing import Any

import pytest

from src.l2_speech.voice_session import VoiceSession, is_backchannel
from src.shared.data_structures import STTResult

FRAME = struct.pack("<512h", *([100] * 512))
SILENCE = struct.pack("<512h", *([0] * 512))


class FakeSTT:
    def __init__(self, partials: list[str] | None = None) -> None:
        self.partials = list(partials or ["hel", "hello casper"])
        self.begun = 0
        self.ended = 0
        self.chunks = 0

    def load_model(self) -> None:
        pass

    def begin(self) -> None:
        self.begun += 1

    def add_audio(self, pcm: bytes) -> str:
        self.chunks += 1
        return self.partials[min(self.chunks - 1, len(self.partials) - 1)]

    def end(self, *, final: bool = True) -> STTResult:
        self.ended += 1
        return STTResult(text="hello casper", confidence=0.9, is_final=final)


class FakeVAD:
    def __init__(self, speech: bool = True) -> None:
        self.speech = speech

    def load_model(self) -> None:
        pass

    def process_frame(self, pcm: bytes) -> float:
        if self.speech:
            # distinguish the two fixtures by content so endpointing is testable
            return 0.9 if any(pcm) else 0.0
        return 0.0


class FakePipe:
    def __init__(self, stt, vad) -> None:
        self.stt = stt
        self.vad = vad

    def load_models(self) -> None:
        pass


class FakeDetector:
    """Returns scripted end-of-turn probabilities (or None to simulate failure)."""

    def __init__(self, scores: list[float | None], *, loaded: bool = True) -> None:
        self.scores = list(scores)
        self.threshold = 0.5
        self.calls = 0
        self.last_pcm = b""
        self._loaded = loaded

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load_model(self) -> bool:
        return self._loaded

    def predict(self, pcm: bytes) -> float | None:
        self.calls += 1
        self.last_pcm = pcm
        return self.scores.pop(0) if self.scores else None


def test_partial_transcripts_are_returned_while_speaking():
    stt = FakeSTT()
    session = VoiceSession(FakePipe(stt, FakeVAD()), provider="heuristic")
    partial, final = session.add_pcm(FRAME)
    assert partial == "hel"
    assert final is None
    assert stt.begun == 1


def test_endpoint_after_silence_finalizes_once():
    stt = FakeSTT()
    session = VoiceSession(
        FakePipe(stt, FakeVAD()),
        provider="heuristic",
        silence_frames=2,
        min_speech_frames=1,
        short_utterance_words=0,
    )
    session.add_pcm(FRAME)
    partial, final = session.add_pcm(SILENCE)
    assert partial
    assert final is None
    partial, final = session.add_pcm(SILENCE)
    assert final is not None and final.text == "hello casper"
    assert stt.ended == 1
    # further audio after finalization starts a fresh session, never double-finalizes
    session.add_pcm(FRAME)
    assert stt.ended == 1


def test_short_transcript_waits_longer_before_endpoint():
    stt = FakeSTT(partials=["hey guys"])
    session = VoiceSession(
        FakePipe(stt, FakeVAD()),
        provider="heuristic",
        silence_frames=2,
        min_speech_frames=1,
        short_utterance_words=3,
        short_utterance_silence_frames=4,
    )
    session.add_pcm(FRAME)
    for _ in range(3):
        _, final = session.add_pcm(SILENCE)
        assert final is None
    _, final = session.add_pcm(SILENCE)
    assert final is not None and final.text == "hello casper"


def test_silence_before_speech_does_not_trigger_endpoint():
    stt = FakeSTT()
    vad = FakeVAD(speech=False)
    session = VoiceSession(
        FakePipe(stt, vad), provider="heuristic", silence_frames=1, min_speech_frames=1
    )
    for _ in range(5):
        _, final = session.add_pcm(SILENCE)
        assert final is None
    assert stt.ended == 0


def test_force_finalize_without_silence():
    stt = FakeSTT()
    session = VoiceSession(FakePipe(stt, FakeVAD()), provider="heuristic")
    session.add_pcm(FRAME)
    final = session.finish()
    assert final.text == "hello casper"
    assert stt.ended == 1


def _smart_session(stt: FakeSTT, detector: FakeDetector, **kwargs: Any) -> VoiceSession:
    options: dict[str, Any] = {
        "provider": "smart_turn",
        "detector": detector,
        "min_speech_frames": 1,
        "short_utterance_words": 0,
        "vad_stop_ms": 64,
        "max_wait_ms": 3000,
    }
    options.update(kwargs)
    return VoiceSession(FakePipe(stt, FakeVAD()), **options)


def test_smart_turn_complete_at_first_pause_finalizes():
    stt = FakeSTT()
    detector = FakeDetector([0.9])
    session = _smart_session(stt, detector)
    session.add_pcm(FRAME)
    assert detector.calls == 0
    _, final = session.add_pcm(SILENCE)
    assert final is None and detector.calls == 0  # pause under vad_stop_ms
    _, final = session.add_pcm(SILENCE)
    assert final is not None and final.text == "hello casper"
    assert detector.calls == 1
    assert session.last_finalize_reason == "smart_turn_complete"


def test_smart_turn_incomplete_keeps_listening_then_completes():
    stt = FakeSTT()
    detector = FakeDetector([0.1, 0.9])
    session = _smart_session(stt, detector)
    session.add_pcm(FRAME)
    for _ in range(2):
        _, final = session.add_pcm(SILENCE)
    assert final is None
    assert session._pause_evaluated is True
    # the user resumes speaking, then finishes the thought
    session.add_pcm(FRAME)
    assert session._pause_evaluated is False
    _, final = session.add_pcm(SILENCE)
    assert final is None
    _, final = session.add_pcm(SILENCE)
    assert final is not None
    assert detector.calls == 2


def test_smart_turn_incomplete_then_max_wait_finalizes():
    stt = FakeSTT()
    detector = FakeDetector([0.1])
    session = _smart_session(stt, detector, max_wait_ms=0)
    session.add_pcm(FRAME)
    for _ in range(2):
        _, final = session.add_pcm(SILENCE)
    assert final is None
    _, final = session.add_pcm(SILENCE)
    assert final is not None
    assert session.last_finalize_reason == "max_wait"


def test_short_utterance_waits_through_the_short_window():
    stt = FakeSTT(partials=["hey guys"])
    detector = FakeDetector([0.1])
    session = _smart_session(
        stt,
        detector,
        max_wait_ms=0,
        short_utterance_words=3,
        short_utterance_max_wait_ms=5000,
    )
    session.add_pcm(FRAME)
    for _ in range(20):
        _, final = session.add_pcm(SILENCE)
        assert final is None
    assert stt.ended == 0


def test_missing_model_falls_back_to_the_heuristic():
    stt = FakeSTT()
    detector = FakeDetector([], loaded=False)
    session = _smart_session(
        stt, detector, silence_frames=2, min_speech_frames=1, short_utterance_words=0
    )
    session.add_pcm(FRAME)
    assert session._smart_turn_active is False
    _, final = session.add_pcm(SILENCE)
    assert final is None
    _, final = session.add_pcm(SILENCE)
    assert final is not None
    assert detector.calls == 0
    assert session.last_finalize_reason == "heuristic"


def test_inference_failure_mid_turn_uses_the_heuristic():
    stt = FakeSTT()
    detector = FakeDetector([None])
    session = _smart_session(
        stt, detector, silence_frames=2, min_speech_frames=1, short_utterance_words=0
    )
    session.add_pcm(FRAME)
    for _ in range(2):
        _, final = session.add_pcm(SILENCE)
    assert final is not None
    assert detector.calls == 1
    assert session._smart_turn_active is False
    assert session.last_finalize_reason == "heuristic"


def test_turn_buffer_is_trimmed_to_max_audio():
    stt = FakeSTT()
    session = _smart_session(stt, FakeDetector([0.9]), max_audio_s=0.032)
    session.add_pcm(FRAME)
    session.add_pcm(FRAME)
    session.add_pcm(FRAME)
    assert len(session._turn_audio) == 1024
    assert bytes(session._turn_audio) == FRAME


def test_cancel_clears_the_turn_buffer_and_detector_state():
    session = _smart_session(FakeSTT(), FakeDetector([0.9]))
    session.add_pcm(FRAME)
    session.cancel()
    assert session._turn_audio == bytearray()
    assert session._pause_evaluated is False
    assert session._incomplete_since is None
    _, final = session.add_pcm(FRAME)
    assert final is None


@pytest.mark.asyncio
async def test_add_pcm_async_runs_the_turn_off_the_event_loop():
    stt = FakeSTT()
    session = _smart_session(stt, FakeDetector([0.9]))
    partial, final = await session.add_pcm_async(FRAME)
    assert partial == "hel"
    assert final is None
    _, final = await session.add_pcm_async(SILENCE)
    _, final = await session.add_pcm_async(SILENCE)
    assert final is not None


def test_an_open_mic_in_silence_keeps_only_the_last_second():
    session = VoiceSession(FakePipe(FakeSTT(), FakeVAD()), provider="heuristic")
    for _ in range(200):
        session.add_pcm(SILENCE)
    assert len(session.audio) == 32000
    for _ in range(100):
        session.add_pcm(FRAME)
    assert len(session.audio) > 100 * len(FRAME)


def test_the_first_half_of_a_question_is_kept_whole_and_transcribed_first():
    stt = FakeSTT()
    earlier = FRAME * 100
    session = VoiceSession(FakePipe(stt, FakeVAD()), provider="heuristic", earlier=earlier)
    session.add_pcm(SILENCE)
    assert bytes(session.audio) == earlier + SILENCE
    assert stt.chunks == 2


@pytest.mark.parametrize(
    "said, ignored",
    [
        ("Mm-hmm.", True),
        ("M.M.H.M", True),
        ("Aha!", True),
        ("Yeah, okay.", True),
        ("I see.", True),
        ("", True),
        ("Stop.", False),
        ("Okay, stop.", False),
        ("No.", False),
        ("What about the moon?", False),
    ],
)
def test_only_listening_noises_are_ignored(said, ignored):
    assert is_backchannel(said) is ignored
