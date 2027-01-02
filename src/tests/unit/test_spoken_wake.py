""" "Hey Casper" from the transcriber (roadmap 1.9)."""

import pytest

from src.l2_speech.wake_word_detector import VAD_BYTES, SpokenWakeDetector

LOUD, QUIET = b"\x01" * VAD_BYTES, bytes(VAD_BYTES)


class Vad:
    threshold = 0.5
    loaded = True

    def process_frame(self, frame: bytes) -> float:
        return 1.0 if any(frame) else 0.0


def hear(said: str, audio: bytes) -> tuple[bool, int]:
    calls: list[int] = []

    def transcribe(clip: bytes) -> str:
        calls.append(len(clip))
        return said

    detector = SpokenWakeDetector(transcribe, Vad())
    woke = False
    for at in range(0, len(audio), 2560):
        woke = detector.process_frame(audio[at : at + 2560]) or woke
    return woke, len(calls)


@pytest.mark.parametrize("said", ["Hey, Caspar.", "hey casper", "Hey Casper, what time is it?"])
def test_the_phrase_wakes(said):
    assert hear(said, LOUD * 25 + QUIET * 20) == (True, 1)


@pytest.mark.parametrize(
    "said",
    ["Hey Jasper", "hey caster", "hey guys", "Casper is a friendly ghost", "I said hey Casper", ""],
)
def test_other_words_do_not(said):
    assert hear(said, LOUD * 25 + QUIET * 20) == (False, 2)  # heard twice, then let go


def test_a_quiet_room_is_never_transcribed_and_long_talk_only_once():
    assert hear("hey casper", QUIET * 500) == (False, 0)
    assert hear("blah", LOUD * 600 + QUIET * 20) == (False, 2)


def test_a_miss_is_tried_again_at_a_steady_volume():
    said = iter(["heck as per", "hey casper"])
    detector = SpokenWakeDetector(lambda _: next(said), Vad())
    assert detector.process_frame(LOUD * 20 + QUIET * 20)


def test_it_can_wake_twice():
    detector = SpokenWakeDetector(lambda _: "hey casper", Vad())
    once = LOUD * 20 + QUIET * 20
    assert [detector.process_frame(once), detector.process_frame(once)] == [True, True]
