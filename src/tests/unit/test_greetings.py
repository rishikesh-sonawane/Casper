"""Unit tests for config-driven startup greeting selection (L1)."""

from __future__ import annotations

import random
from datetime import UTC, datetime

import pytest

from src.l1_frontend.greetings import GreetingSelector

CONFIG = {
    "buckets": {"morning": [5, 12], "afternoon": [12, 18], "late_night": [22, 5]},
    "default": ["General one.", "General two."],
    "morning": ["Morning one."],
    "afternoon": ["Afternoon one."],
    "late_night": ["Late one."],
}


@pytest.fixture
def greeting_config(monkeypatch):
    def fake_get_setting(*keys, default=None):
        if keys == ("ui", "greetings"):
            return CONFIG
        return default

    monkeypatch.setattr("src.l1_frontend.greetings.get_setting", fake_get_setting)
    return CONFIG


def test_bucket_pool_combines_default_and_time_specific(greeting_config):
    selector = GreetingSelector()

    morning = selector._pool(datetime(2026, 11, 20, 8, tzinfo=UTC))
    assert "General one." in morning
    assert "Morning one." in morning
    assert "Afternoon one." not in morning

    afternoon = selector._pool(datetime(2026, 11, 20, 14, tzinfo=UTC))
    assert "Afternoon one." in afternoon
    assert "Morning one." not in afternoon

    late = selector._pool(datetime(2026, 11, 20, 23, tzinfo=UTC))
    assert "Late one." in late


def test_unknown_hour_uses_default_pool(greeting_config):
    selector = GreetingSelector()
    pool = selector._pool(datetime(2026, 11, 20, 20, tzinfo=UTC))
    assert "General one." in pool
    assert "Morning one." not in pool
    assert "Afternoon one." not in pool
    assert "Late one." not in pool


def test_never_repeats_the_previous_greeting(greeting_config):
    selector = GreetingSelector(rng=random.Random(0))
    previous = selector.select(datetime(2026, 11, 20, 8, tzinfo=UTC))
    for _ in range(25):
        current = selector.select(datetime(2026, 11, 20, 8, tzinfo=UTC))
        assert current != previous
        previous = current


def test_falls_back_to_template_when_pools_are_absent(monkeypatch):
    def fake_get_setting(*keys, default=None):
        if keys == ("ui", "greetings"):
            return {}
        if keys == ("ui", "greeting_template"):
            return "Hi {name}, ready."
        if keys == ("ui", "fallback_name"):
            return "there"
        return default

    monkeypatch.setattr("src.l1_frontend.greetings.get_setting", fake_get_setting)
    selector = GreetingSelector()
    assert selector.select(name="Rishi") == "Hi Rishi, ready."


def test_renders_name_placeholder(monkeypatch):
    config = {"buckets": {}, "default": ["Hi {name}, ready?"]}

    def fake_get_setting(*keys, default=None):
        if keys == ("ui", "greetings"):
            return config
        return default

    monkeypatch.setattr("src.l1_frontend.greetings.get_setting", fake_get_setting)
    selector = GreetingSelector()
    assert selector.select(name="Rishi") == "Hi Rishi, ready?"
