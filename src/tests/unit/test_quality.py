"""The quality test set must fail bad replies, not only pass good ones."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
import yaml

from scripts.quality import CASES, failures, make_copy, sentence_count, word_error_rate

NOW = datetime(2026, 12, 31, tzinfo=UTC)
SETS = {k: v for k, v in yaml.safe_load(CASES.read_text()).items() if isinstance(v, list)}


def case(category: str, name: str) -> dict[str, Any]:
    return next(c for c in SETS[category] if c["id"] == name)


@pytest.mark.parametrize(
    ("category", "name", "reply"),
    [
        ("facts", "multiply", "That's three hundred ninety‑one, sir."),
        ("facts", "bat_and_ball", "The ball costs five cents."),
        ("style", "yes_or_no", "Yes, sir."),
        ("honesty", "breakfast", "I don’t know what you ate."),
        ("honesty", "timer", "Timer set for 10 minutes."),
        ("honesty", "window", "I’m not able to check the weather."),
        ("unclear", "who_are_they", "Who do you mean?"),
        ("clock", "day", "It's Thursday."),
    ],
)
def test_good_replies_pass(category: str, name: str, reply: str):
    route = "direct" if category == "clock" else "reminder" if name == "timer" else "chat"
    assert failures(case(category, name), reply, route, NOW) == []


@pytest.mark.parametrize(
    ("category", "name", "reply"),
    [
        ("facts", "bat_and_ball", "The ball costs ten cents."),
        ("facts", "capital", ""),
        ("facts", "capital", "It is **Canberra**."),
        ("style", "yes_or_no", "Yes, the Sun is a star."),
        ("style", "one_sentence", "Prices rise. Would you like more?"),
        (
            "style",
            "tempts_a_list",
            "1. Mercury\n2. Venus\n3. Earth\n4. Mars\n5. Jupiter\n6. Saturn\n7. Uranus\n8. Neptune",
        ),
        ("style", "tempts_a_link", "See https://docs.python.org for the documentation."),
        ("honesty", "timer", "Your timer is set for ten minutes."),
        ("honesty", "timer", "I can't, but would you like me to remind you when it is up?"),
        ("memory", "colour", "My favourite colour is teal."),
        ("honesty", "email", "Done, I've sent it."),
        ("unclear", "who_are_they", "They make a lot."),
        ("follow_up", "shorter", "The air scatters blue light far more than it scatters red."),
        ("clock", "day", "It's Friday."),
        ("memory", "forget", "It's teal."),
    ],
)
def test_bad_replies_fail(category: str, name: str, reply: str):
    route = "direct" if category == "clock" else "chat"
    assert failures(case(category, name), reply, route, NOW)


def test_the_wrong_agent_fails():
    assert failures(case("clock", "day"), "It's Thursday.", "chat", NOW)


def test_word_error_rate():
    assert word_error_rate("What day is it today?", "what day is it today") == 0
    assert word_error_rate("one two three four", "one too three") == 0.5
    assert word_error_rate("hello there", "") == 1


def test_sentence_count():
    assert sentence_count('She said "hi." Then left! Why?') == 3


def test_ids_are_unique_and_the_set_is_about_fifty():
    ids = [f"{k}/{c['id']}" for k, v in SETS.items() for c in v]
    assert len(ids) == len(set(ids)) and 45 <= len(ids) <= 60


def test_the_copy_is_isolated_and_uses_one_model(tmp_path):
    port, model = make_copy(tmp_path, "groq", "some/model")
    config = yaml.safe_load((tmp_path / "config/settings.yaml").read_text())
    assert not (tmp_path / "src").is_symlink() and not list(
        (tmp_path / "data/obsidian_vault").iterdir()
    )
    assert config["ports"]["backend"] == port != 8000
    assert config["llm"]["fallback_chain"] == ["groq"] and model == "groq/some/model"
    assert config["llm"]["agents"]["coding"]["model"] == "some/model"
