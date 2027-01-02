"""A weather question gets live figures, for home or the place it names."""

import pytest

from src.l5_orchestration import briefing
from src.shared.utils import settings

DATA = {
    "current": {"temperature_2m": 31.4, "weather_code": 0},
    "daily": {
        "temperature_2m_max": [35, 34],
        "temperature_2m_min": [21, 22],
        "weather_code": [0, 61],
        "precipitation_probability_max": [0, 80],
    },
}


@pytest.fixture
def asked(monkeypatch):
    places: list[str] = []
    monkeypatch.setattr(briefing, "_cache", {})
    monkeypatch.setattr(briefing, "_forecast", lambda lat, lon: DATA)

    def place(name: str) -> dict[str, object]:
        places.append(name)
        return {"city": name, "latitude": 1, "longitude": 2}

    monkeypatch.setattr(briefing, "_place", place)
    monkeypatch.setitem(
        settings(),
        "briefing",
        {"enabled": True, "city": "Silvassa", "latitude": 20, "longitude": 73},
    )
    return places


@pytest.mark.parametrize(
    "said, place",
    [
        ("what's the weather today?", None),
        ("what's the weather in Silvassa today?", None),
        ("will it rain in Pune tomorrow?", "Pune"),
        ("temperature in New Delhi", "New Delhi"),
        ("should I take an umbrella for tomorrow?", None),
    ],
)
def test_the_named_place_or_home(asked, said, place):
    note = briefing.weather_note(said)
    assert "Now: 31, clear" in note and "Tomorrow: rain" in note
    assert asked == ([place] if place else [])


def test_other_questions_get_nothing(asked):
    assert briefing.weather_note("what is the capital of France?") == ""
    assert briefing.weather_note("I have a cold") == ""


def test_no_city_set(asked, monkeypatch):
    monkeypatch.setitem(settings(), "briefing", {"enabled": True, "city": ""})
    assert "ask which city" in briefing.weather_note("what's the weather today?")
    assert briefing._weather() is None
    assert "Now: 31" in briefing.weather_note("will it rain in Pune?")


def test_city_alone_is_looked_up(asked, monkeypatch):
    monkeypatch.setitem(settings(), "briefing", {"enabled": True, "city": "Goa"})
    assert "LIVE WEATHER for Goa" in briefing.weather_note("what's the weather today?")
    assert asked == ["Goa"]
