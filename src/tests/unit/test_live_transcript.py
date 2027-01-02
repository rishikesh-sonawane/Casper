"""Sentences from a live voice test that went wrong."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.l5_orchestration import intent, reminders
from src.l5_orchestration.processor import _research_topic


@pytest.mark.parametrize(
    ("said", "at", "label"),
    [
        (
            "uh no can you uh add a reminder for me to drink water On 9:20 pm",
            (21, 20),
            "drink water",
        ),
        ("Uh, Okay remind me to drink water at 9 21 cm", (21, 21), "drink water"),
        ("Okay remind me Two Drink water at 9:21 p.m.", (21, 21), "Drink water"),
    ],
)
def test_reminders_as_spoken(said: str, at: tuple[int, int], label: str) -> None:
    assert reminders.is_request(said)
    asked = reminders._requested(reminders._clean(said))
    now = datetime(2027, 1, 1, 21, 0, tzinfo=UTC)
    assert asked
    due, rest = reminders.parse_when(asked[1], now, asked[0])
    assert due and (due.hour, due.minute) == at
    assert reminders._label(rest) == label


@pytest.mark.parametrize(
    "claim",
    [
        "I\u2019ll note a reminder for you to drink water at nine twenty pm, sir.",
        "I\u2019ve noted your reminder for 9:21 PM.",
        "I\u2019ll keep an eye on the Europa Clipper updates and let you know, sir.",
    ],
)
def test_false_promises_are_replaced(claim: str) -> None:
    assert intent._guard_save_claim(claim) != claim


def test_research_topic() -> None:
    said = (
        "Thank you. Now, can you research about the the truth Benefits Beetroot beetroot "
        "Yeah. Can you tell me about beetroot benefits"
    )
    assert _research_topic(said) == "beetroot benefits"
    assert _research_topic("research the benefits of clove") == "research the benefits of clove"
