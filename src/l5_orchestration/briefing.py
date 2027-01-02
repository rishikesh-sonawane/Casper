"""Today's weather and the rest of today's calendar, for the opening screen."""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from src.l4_router.direct_executor import run_jxa
from src.shared.utils import get_setting

logger = logging.getLogger("casper.l5.briefing")

_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search"
_ASKS_WEATHER = re.compile(
    r"\b(weather|temperature|forecast|rain\w*|umbrella|(hot|cold|warm) (outside|today|tomorrow))\b",
    re.IGNORECASE,
)
# "in Pune", "for New Delhi tomorrow"; not "for tomorrow" or "in the morning".
_PLACE = re.compile(
    r"\b(?:in|at|for)\s+(?!(?:the|a|an|my|this|next|today|tomorrow|tonight|now|me)\b)"
    r"([^\d?.!,]+?)(?=\s+(?:today|tomorrow|tonight|now|this|right|like|on)\b|[?.!,]|$)",
    re.IGNORECASE,
)
# WMO weather codes, as Open-Meteo reports them; the highest key not above the code wins.
_SKIES = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "cloudy",
    45: "foggy",
    51: "drizzle",
    61: "rain",
    71: "snow",
    80: "showers",
    85: "snow showers",
    95: "thunderstorms",
}

# Returns null without calendar access. Recurring events are expanded by EventKit.
_EVENTS_SCRIPT = """
ObjC.import('EventKit')
const store = $.EKEventStore.alloc.init
const status = () => Number($.EKEventStore.authorizationStatusForEntityType(0))
if (status() === 0) {
  store.requestFullAccessToEventsWithCompletion((granted, error) => {})
  for (let i = 0; i < 100 && status() === 0; i++)
    $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.2))
}
let out = null
if (status() === 3) {
  const end = new Date(); end.setHours(23, 59, 59, 0)
  const found = store.eventsMatchingPredicate(store.predicateForEventsWithStartDateEndDateCalendars(
    $.NSDate.date, $.NSDate.dateWithTimeIntervalSince1970(end.getTime() / 1000), $()))
  out = []
  for (let i = 0; i < Number(found.count); i++) {
    const e = found.objectAtIndex(i)
    out.push({title: ObjC.unwrap(e.title) || 'Untitled', start: Number(e.startDate.timeIntervalSince1970),
              all_day: Boolean(e.allDay)})
  }
}
JSON.stringify(out)
"""

_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str, seconds: float, load: Callable[[], Any]) -> Any:
    """``load()``, reused for ``seconds``. A failure is None and is retried next time."""
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < seconds:
        return hit[1]
    try:
        value = load()
    except Exception:
        logger.warning("briefing: %s unavailable", key, exc_info=True)
        return None
    if value is not None:
        _cache[key] = (time.monotonic(), value)
    return value


def sky(code: int) -> str:
    return next(words for key, words in sorted(_SKIES.items(), reverse=True) if code >= key)


def _get(url: str, params: dict[str, Any]) -> dict[str, Any]:
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=8) as response:
        data: dict[str, Any] = json.load(response)
    return data


def _forecast(latitude: Any, longitude: Any) -> dict[str, Any]:
    """Now, today and tomorrow at a point."""
    return _get(
        _FORECAST_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max",
            "forecast_days": 2,
            "timezone": "auto",
        },
    )


def _home() -> dict[str, Any] | None:
    """The user's place: as configured, looked up by city, or None when neither is set."""
    city = str(get_setting("briefing", "city", default="") or "").strip()
    latitude = get_setting("briefing", "latitude")
    longitude = get_setting("briefing", "longitude")
    if latitude is not None and longitude is not None:
        return {"city": city, "latitude": latitude, "longitude": longitude}
    return _cached(f"place:{city.casefold()}", 3600, lambda: _place(city)) if city else None


def _place(name: str) -> dict[str, Any] | None:
    found = _get(_PLACES_URL, {"name": name, "count": 1}).get("results")
    if not found:
        return None
    hit = found[0]
    return {
        "city": f"{hit['name']}, {hit.get('country', '')}",
        "latitude": hit["latitude"],
        "longitude": hit["longitude"],
    }


def _weather() -> dict[str, Any] | None:
    home = _home()
    if not home:
        return None
    data = _forecast(home["latitude"], home["longitude"])
    return {
        "city": str(home["city"] or ""),
        "temp": round(data["current"]["temperature_2m"]),
        "sky": sky(int(data["current"]["weather_code"])),
        "high": round(data["daily"]["temperature_2m_max"][0]),
        "low": round(data["daily"]["temperature_2m_min"][0]),
    }


def weather_note(text: str) -> str:
    """Live weather for a question about it, as background for the reply; else ""."""
    if not _ASKS_WEATHER.search(text):
        return ""
    named = _PLACE.search(text)
    return weather_for(named.group(1) if named else "")


def weather_for(name: str) -> str:
    """Now, today and tomorrow for ``name``, or the user's city; "" when unknown."""
    if not get_setting("briefing", "enabled", default=False):
        return ""
    name = name.strip()
    home = _home()
    mine = str(get_setting("briefing", "city", default="") or "")
    if not name and not home:
        return "NO CITY IS SET, so there is no weather to give: ask which city they mean."
    if name and name.casefold() != mine.casefold():
        place = _cached(f"place:{name.casefold()}", 3600, lambda: _place(name))
    else:
        place = home
    data = place and _cached(
        f"forecast:{place['city']}", 900, lambda: _forecast(place["latitude"], place["longitude"])
    )
    if not place or not data:
        return ""
    daily, now = data["daily"], data["current"]
    days = [
        f"{day}: {sky(int(daily['weather_code'][i]))}, high {round(daily['temperature_2m_max'][i])}, "
        f"low {round(daily['temperature_2m_min'][i])}, chance of rain "
        f"{daily['precipitation_probability_max'][i]}%"
        for i, day in enumerate(("Today", "Tomorrow"))
    ]
    return (
        f"LIVE WEATHER for {place['city']}, degrees Celsius (answer weather questions from this):\n"
        f"Now: {round(now['temperature_2m'])}, {sky(int(now['weather_code']))}\n" + "\n".join(days)
    )


def _events() -> list[dict[str, Any]] | None:
    found = json.loads(run_jxa(_EVENTS_SCRIPT, timeout_s=30) or "null")
    if found is None:
        return None
    # A holiday is often in two calendars, with either apostrophe.
    unique = {
        (e["title"].replace("\u2019", "'").casefold(), e["start"], e["all_day"]): e for e in found
    }
    return sorted(unique.values(), key=lambda e: (not e["all_day"], e["start"]))[:20]


def briefing() -> dict[str, Any]:
    """``weather`` and ``events`` are None when unknown; an empty list is a free day."""
    if not get_setting("briefing", "enabled", default=False):
        return {"weather": None, "events": None}
    return {
        "weather": _cached("weather", 900, _weather),
        "events": _cached("events", 300, _events),
    }
