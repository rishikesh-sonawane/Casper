"""Sentences from a live voice test that went wrong."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.l3_llm.llm_processor import LLMProcessor
from src.l5_orchestration import intent, reminders
from src.l5_orchestration.conductor import Conductor
from src.l5_orchestration.processor import _research_topic
from src.l6_agents.research.plan import assemble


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


def test_chat_sees_a_stored_fact_the_meaning_search_misses(monkeypatch) -> None:
    from src.l7_memory.vault_memory import VaultMemory

    vault = VaultMemory()
    vault.write_fact("My cousin Arun works in Indore.")
    monkeypatch.setattr(VaultMemory, "search_text", lambda self, query, top_k=None: [])
    assert "Indore" in intent._retrieve_context("where does my cousin work?")


def test_keep_me_posted_is_not_a_research_follow_up() -> None:
    Conductor().research_threads.upsert(
        key="europa",
        topic="the Europa Clipper",
        query="the Europa Clipper",
        answer="It flew by Earth.",
        sources=[],
    )
    assert (
        Conductor().research_refinement(
            "keep me posted on the Europa Clipper", previous_agent="chat"
        )
        is None
    )


def test_words_before_the_fact_line_are_not_stored(monkeypatch) -> None:
    reply = "[calm] My dentist is Dr Rao. FACT: My dentist is Dr Rao. | NOTE: NONE"
    monkeypatch.setattr(LLMProcessor, "generate", lambda self, prompt: reply)
    fact, _ = intent._extract_store_target("remember that my dentist is Dr Rao")
    assert fact == "My dentist is Dr Rao."


def test_the_report_title_drops_the_request_word() -> None:
    assert assemble("research the history of the kite", [], []).startswith(
        "# the history of the kite\n"
    )


def test_chat_does_not_get_an_ordinary_note_for_sharing_a_word(monkeypatch) -> None:
    from src.l7_memory.vault_memory import VaultMemory

    vault = VaultMemory()
    vault.vault_path.mkdir(parents=True, exist_ok=True)
    (vault.vault_path / "Salary.md").write_text("cousin loan of 90000\n")
    monkeypatch.setattr(VaultMemory, "search_text", lambda self, query, top_k=None: [])
    assert "90000" not in intent._retrieve_context("where does my cousin work?")


def test_words_after_the_fact_line_do_not_become_a_note_name(monkeypatch) -> None:
    reply = "FACT: My aunt works in Kochi. | NOTE: NONE\n\n[calm] I have noted that."
    monkeypatch.setattr(LLMProcessor, "generate", lambda self, prompt: reply)
    assert intent._extract_store_target("remember that my aunt works in Kochi") == (
        "My aunt works in Kochi.",
        None,
    )
