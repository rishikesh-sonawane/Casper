from __future__ import annotations

import pytest

from src.l5_orchestration import briefing


@pytest.fixture(autouse=True)
def _fresh_cache():
    briefing._cache.clear()
    yield
    briefing._cache.clear()


def test_sky_words():
    assert [briefing.sky(c) for c in (0, 2, 48, 55, 65, 82, 99)] == [
        "clear",
        "partly cloudy",
        "foggy",
        "drizzle",
        "rain",
        "showers",
        "thunderstorms",
    ]


def test_a_failure_leaves_a_gap_and_is_tried_again(monkeypatch):
    monkeypatch.setattr(briefing, "get_setting", lambda *a, default=None: True)
    calls = []

    def weather():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("offline")
        return {"temp": 30}

    monkeypatch.setattr(briefing, "_weather", weather)
    monkeypatch.setattr(briefing, "run_jxa", lambda *a, **k: "null")
    assert briefing.briefing() == {"weather": None, "events": None}
    assert briefing.briefing()["weather"] == briefing.briefing()["weather"] == {"temp": 30}
    assert len(calls) == 2


def test_all_day_events_come_first(monkeypatch):
    found = '[{"title":"b","start":20,"all_day":false},{"title":"a","start":30,"all_day":true}]'
    monkeypatch.setattr(briefing, "run_jxa", lambda *a, **k: found)
    assert [e["title"] for e in briefing._events() or []] == ["a", "b"]


def test_the_same_holiday_in_two_calendars_shows_once(monkeypatch):
    found = (
        '[{"title":"New Year\'s Day","start":1,"all_day":true},'
        '{"title":"New Year\u2019s Day","start":1,"all_day":true}]'
    )
    monkeypatch.setattr(briefing, "run_jxa", lambda *a, **k: found)
    assert len(briefing._events() or []) == 1


def test_off_means_nothing_is_fetched(monkeypatch):
    monkeypatch.setattr(briefing, "get_setting", lambda *a, default=None: False)
    monkeypatch.setattr(briefing, "run_jxa", lambda *a, **k: pytest.fail("read the calendar"))
    assert briefing.briefing() == {"weather": None, "events": None}
