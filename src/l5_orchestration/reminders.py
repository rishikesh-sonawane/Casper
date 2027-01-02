"""Timers, alarms and reminders: what was asked for, and when it is due.

Requests are read with fixed rules, so a timer is set at once and works offline.
Rows live in the SQLite database and survive a restart; the web server polls
:class:`ReminderStore` and rings what is due.
"""

# Reminders run on the user's own wall clock, so naive local times are intended.
from __future__ import annotations

import logging
import re
import sqlite3
import subprocess
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.l4_router.direct_executor import run_jxa
from src.l5_orchestration.jobs import default_db_path
from src.l5_orchestration.session import current_session
from src.shared.utils import get_setting, get_system_prompt, project_path

logger = logging.getLogger("casper.l5")

_NOTIFY_SCRIPT = r"""function run(argv) {
  const app = Application.currentApplication()
  app.includeStandardAdditions = true
  app.displayNotification(argv[0], { withTitle: 'Casper', soundName: 'Glass' })
}"""

# Built by `make menubar`. A notification from it opens Casper when clicked.
_APP = project_path("build", "Casper.app", "Contents", "MacOS", "Casper")

PENDING = "pending"
RINGING = "ringing"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    kind   TEXT NOT NULL,
    label  TEXT NOT NULL,
    due_at REAL NOT NULL,
    state  TEXT NOT NULL
)
"""

_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = {
    w: 10 * i
    for i, w in enumerate(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], 2
    )
}
_WORD_NUMBERS = {word: float(value) for value, word in enumerate(_ONES)} | {
    word: float(value) for word, value in _TENS.items()
}
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

_WORD = rf"(?:(?:{'|'.join(_TENS)})[\s-]+(?:{'|'.join(_ONES[1:10])})|{'|'.join(sorted([*_ONES, *_TENS], key=len, reverse=True))})"
_NUM = rf"(?:\d+(?:\.\d+)?|{_WORD})"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)"
_PART = (
    rf"(?:half\s+an?\s+{_UNIT}|(?:a\s+)?quarter\s+of\s+an\s+hour"
    rf"|(?:{_NUM}|an?(?:\s+couple(?:\s+of)?)?)(?:\s+and\s+a\s+half)?[\s-]*{_UNIT}(?:\s+and\s+a\s+half)?)"
)
_DURATION = rf"{_PART}(?:(?:\s*,\s*|\s+)(?:and\s+)?{_PART})*"
_DURATION_RE = re.compile(
    rf"\b(?:(?P<lead>in|after|for|of)\s+)?(?:about\s+)?(?P<d>{_DURATION})(?P<tail>\s+from\s+now)?\b",
    re.IGNORECASE,
)
_AMPM = r"(?:\s*(?P<ap>[ap])\.?\s?m\b\.?)"
_CLOCK_RE = re.compile(
    rf"\b(?:(?:at|for|by|on)\s+)?(?:"
    rf"(?P<named>noon|midday|midnight)"
    rf"|(?P<rel>half|quarter|{_NUM})(?:\s+minutes?)?\s+(?P<dir>past|to)\s+(?P<rh>{_NUM}){_AMPM.replace('<ap>', '<rap>')}?"
    rf"|(?P<h>\d{{1,2}})[:.](?P<m>\d{{2}})(?!\d){_AMPM.replace('<ap>', '<cap>')}?"
    rf"|(?P<wh>{_NUM})(?:\s+(?P<wm>{_NUM}))?(?:\s*o'?clock)?{_AMPM}"
    rf")(?!\w)"
    rf"|\b(?:at|for)\s+(?P<bh>{_NUM})(?:\s+(?P<bm>(?:{'|'.join(_TENS)})(?:[\s-]+(?:{'|'.join(_ONES[1:10])}))?|fifteen|ten))?(?:\s*o'?clock)?(?!\s*(?:\w*%|\d))\b",
    re.IGNORECASE,
)
_DAY_RE = re.compile(
    rf"\b(?:(?:on|next|this)\s+)*(?P<day>today|tonight|tomorrow|{'|'.join(_DAYS)}|(?=(?:in\s+the\s+|this\s+)?(?:morning|afternoon|evening)))"
    r"\s*(?:(?:in\s+the|this)\s+)?(?P<part>morning|afternoon|evening|night)?\b",
    re.IGNORECASE,
)
_LEAD = (
    r"^\s*(?:(?:hey|hi|ok|okay|casper|please|so|and|also|no|yeah|yes|cool|now|thanks|thank\s+you)[\s,.!]+)*"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
)
_NOUN = r"(?:timers?|alarms?|reminders?)"
_VERB = r"(?:set|start|create|add|make|put|give\s+me|i\s+need|i\s+want)"
_CREATE_RE = re.compile(
    _LEAD + rf"(?P<verb>{_VERB}\s+)?(?:(?:me|up|on)\s+)*(?:(?:an?|another|the)\s+)?(?:new\s+)?"
    r"(?P<mod>(?:[\w'-]+\s+){0,4}?)(?P<kind>timer|alarm|reminder)\b(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_REMIND_RE = re.compile(
    _LEAD + r"(?P<pre>(?:(?:in|at|on|tomorrow|tonight|next)\b.{0,40}?[\s,]+(?:please\s+)?)?)"
    r"(?:(?P<wake>wake\s+me(?:\s+up)?)|remind\s+me)\b"
    r"(?!\s+(?:what|who|whom|whose|where|when|why|how|which|of|the|if|whether)\b)(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_LIST_RE = re.compile(
    _LEAD + rf"(?:(?:what|which|show|list|read|check|tell)\b.{{0,30}}?\bmy\s+(?:\w+\s+)?{_NOUN}\b"
    rf"|(?:what|which|any)\b.{{0,20}}?\b{_NOUN}\s+(?:do\s+i\s+have|(?:are|is)\s+(?:set|running|left|active|pending))"
    rf"|(?:show|list)\s+(?:me\s+)?(?:(?:all|the|of)\s+)*{_NOUN}\b(?!\s+(?:app|function|library|class|component))"
    rf"|(?:do|have)\s+(?:i|we)\b.{{0,20}}?\b{_NOUN}\b"
    r"|how\s+(?:much(?:\s+time)?|long)\s+(?:is\s+)?(?:left|remaining)\b.{0,30}?\btimers?\b"
    r"|is\s+(?:there\s+)?(?:a|any|my)\s+timer\s+(?:running|going|set)\b)",
    re.IGNORECASE | re.DOTALL,
)
_CANCEL_RE = re.compile(
    _LEAD + r"(?:cancel|stop|delete|remove|clear|turn\s+off|dismiss|end|forget)\s+"
    rf"(?P<before>(?:[\w'-]+\s+){{0,6}}?)(?P<noun>{_NOUN})\b(?P<after>.*)$",
    re.IGNORECASE | re.DOTALL,
)
# "Write a timer app in Python" is a coding request, "review the code at 5" is not.
_CODE_RE = re.compile(
    r"\b(?:python|javascript|html|css|react|script|code|program|app|website|function)\b",
    re.IGNORECASE,
)
_CODE_REST_RE = re.compile(
    r"^\s*(?:app|function|class|component|library|script|program)\b"
    r"|\b(?:in|using|with)\s+(?:python|javascript|react|html|css)\b"
    r"|\b(?:to|for)\s+(?:my|the|this)\s+(?:app|website|page|component)\b",
    re.IGNORECASE,
)
_REPEAT_RE = re.compile(
    r"\b(?:every|each)\s+(?:(?:\d+|other|single)\s+)?(?:second|minute|hour|day|night|morning|evening|week|weekday|weekend|month|year"
    rf"|{'|'.join(_DAYS)})s?\b|\b(?:daily|weekly|monthly|hourly)(?=\s*(?:at\b|$|[.?!]))",
    re.IGNORECASE,
)
_FILLER = frozenset(
    [
        "a",
        "an",
        "all",
        "any",
        "both",
        "every",
        "my",
        "the",
        "that",
        "this",
        "to",
        "for",
        "about",
        "at",
        "called",
        "named",
        "of",
        "set",
        "please",
        "other",
    ]
)
_REPLY_FILLER = frozenset(
    [
        "a",
        "about",
        "an",
        "and",
        "at",
        "casper",
        "do",
        "for",
        "how",
        "in",
        "it",
        "let's",
        "make",
        "maybe",
        "of",
        "ok",
        "okay",
        "on",
        "please",
        "say",
        "sir",
        "thanks",
        "the",
        "uh",
        "um",
        "yes",
    ]
)


@dataclass(frozen=True)
class Reminder:
    id: int
    kind: str
    label: str
    due_at: float
    state: str = PENDING

    def public(self) -> dict[str, Any]:
        return asdict(self)


class ReminderStore:
    """One connection per call keeps it usable from any thread."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_db_path()

    def _run(self, sql: str, params: tuple[Any, ...] = ()) -> tuple[list[Any], int]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
            connection.execute(_SCHEMA)
            cursor = connection.execute(sql, params)
            return cursor.fetchall(), int(cursor.lastrowid or 0)

    def add(self, kind: str, label: str, due_at: float) -> Reminder:
        _, row_id = self._run(
            "INSERT INTO reminders (kind, label, due_at, state) VALUES (?, ?, ?, ?)",
            (kind, label, due_at, PENDING),
        )
        return Reminder(row_id, kind, label, due_at)

    def all(self) -> list[Reminder]:
        """Waiting and ringing ones, soonest first. Finished ones are deleted."""
        rows, _ = self._run("SELECT id, kind, label, due_at, state FROM reminders ORDER BY due_at")
        return [Reminder(*row) for row in rows]

    def ring_due(self, now: float) -> list[Reminder]:
        """Mark what is due as ringing and return it, each exactly once."""
        rows, _ = self._run(
            "UPDATE reminders SET state = ? WHERE state = ? AND due_at <= ? "
            "RETURNING id, kind, label, due_at, state",
            (RINGING, PENDING, now),
        )
        return [Reminder(*row) for row in rows]

    def remove(self, reminder_id: int) -> None:
        self._run("DELETE FROM reminders WHERE id = ?", (reminder_id,))


def _number(text: str) -> float:
    total = 0.0
    for word in re.split(r"[\s-]+", text.strip().lower()):
        total += _WORD_NUMBERS[word] if word in _WORD_NUMBERS else float(word)
    return total


def _seconds(duration: str) -> float:
    total = 0.0
    for match in re.finditer(_PART, duration, re.IGNORECASE):
        part = match.group(0).lower()
        unit_match = re.search(_UNIT, part)
        unit = _UNITS[unit_match.group(0)[0]] if unit_match else 3600
        if part.startswith("half"):
            amount = 0.5
        elif "quarter" in part:
            amount = 0.25
        else:
            number = re.match(_NUM, part)
            amount = _number(number.group(0)) if number else 2.0 if "couple" in part else 1.0
            amount += 0.5 if "and a half" in re.sub(r"\s+", " ", part) else 0
        total += amount * unit
    return total


def _clock(match: re.Match[str]) -> tuple[int, int, str | None] | None:
    """(hour, minute, 'a' | 'p' | None) of a spoken or written time."""
    got = match.groupdict()
    if got["named"]:
        return (0, 0, "24") if got["named"].lower() == "midnight" else (12, 0, "24")
    ap = got["ap"] or got["cap"] or got["rap"]
    if got["rel"]:
        minutes = {"half": 30.0, "quarter": 15.0}.get(got["rel"].lower()) or _number(got["rel"])
        hour, minute = int(_number(got["rh"])), int(minutes)
        if got["dir"].lower() == "to":
            hour, minute = (hour - 1) or 12, 60 - minute
    elif got["h"]:
        hour, minute = int(got["h"]), int(got["m"])
    else:
        hour = int(_number(got["wh"] or got["bh"]))
        minute = int(_number(got["wm"] or got["bm"] or "0"))
    if hour > 23 or minute > 59 or (ap and not 1 <= hour <= 12):
        return None
    return hour, minute, ap.lower() if ap else None


def _hour24(hour: int, ap: str | None, part: str, day: str, alarm: bool) -> int | None:
    """The 24-hour clock hour; None when only "whichever comes next" can decide."""
    if ap in ("a", "p"):
        return hour % 12 + (12 if ap == "p" else 0)
    if ap == "24" or not 1 <= hour <= 12:
        return hour
    if part:
        if part == "night" and hour == 12:
            return 24
        return hour % 12 + (0 if part == "morning" else 12)
    if alarm:
        return hour
    if day and day != "today":
        return hour + 12 if hour < 7 else hour
    return None


def parse_when(text: str, now: datetime, kind: str = "reply") -> tuple[datetime | None, str]:
    """The moment ``text`` names, and the text without it.

    A reminder needs "in ten minutes": in "book a 30 minute massage" the length
    is part of what to be reminded of. A timer takes a length and nothing else.
    """
    leads = {"reminder": ("in", "after"), "alarm": ("in", "after", "for")}.get(kind)
    match = next(
        (
            m
            for m in _DURATION_RE.finditer(text)
            if leads is None or m.group("tail") or (m.group("lead") or "").lower() in leads
        ),
        None,
    )
    rest, date, seconds = text, None, 0.0
    if match:
        rest = f"{text[: match.start()]} {text[match.end() :]}"
        seconds = _seconds(match.group("d"))
        # Wall-clock arithmetic is right for days and weeks, elapsed time for the rest.
        if seconds % 86400:
            return datetime.fromtimestamp(now.timestamp() + seconds), rest
        date = now + timedelta(seconds=seconds)
    if kind == "timer":
        return (date, rest) if date else (None, text)

    day_match = None if date else _DAY_RE.search(rest)
    if day_match:
        rest = f"{rest[: day_match.start()]} {rest[day_match.end() :]}"
    clock_match = _CLOCK_RE.search(rest)
    clock = _clock(clock_match) if clock_match else None
    if clock_match and clock:
        rest = f"{rest[: clock_match.start()]} {rest[clock_match.end() :]}"
    if not clock and not day_match:
        return date, rest if date else text

    day = (day_match.group("day") or "").lower() if day_match else ""
    part = (day_match.group("part") or "").lower() if day_match else ""
    if day == "tonight":
        day, part = "today", "night"
    fixed = bool(date or day)
    date = (date or now).replace(hour=0, minute=0, second=0, microsecond=0)
    if day == "tomorrow":
        date += timedelta(days=1)
    elif day in _DAYS:
        date += timedelta(days=(_DAYS.index(day) - now.weekday() - 1) % 7 + 1)

    if clock is None:
        if day == "today" and not part:
            return None, text
        hours = get_setting("reminders", "default_hours", default={}) or {}
        return date.replace(hour=int(hours.get(part or "morning", 9))), rest

    hour, minute, ap = clock
    hour24 = _hour24(hour, ap, part, "tomorrow" if match else day, kind == "alarm")
    if hour24 is None:
        options = [date + timedelta(hours=hour % 12 + half, minutes=minute) for half in (0, 12, 24)]
        return next(option for option in options if option > now), rest
    due = date + timedelta(hours=hour24, minutes=minute)
    if due <= now and not fixed:
        due += timedelta(days=1)
    return due, rest


def _label(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" ,.!?;:")
    cleaned = re.sub(
        r"^(?:(?:for\s+me|to|for|about|that|called|named|saying|and|i\s+(?:need|have)\s+to)\s+)+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(?:\s+|^)(?:at|in|for|on|to|please|and)$", "", cleaned, flags=re.IGNORECASE
    ).strip(" ,")
    return cleaned[: int(get_setting("reminders", "max_label_chars", default=160))]


def _requested(text: str) -> tuple[str, str] | None:
    """(kind, everything else that was said) when ``text`` asks for a new one."""
    match = _REMIND_RE.match(text)
    if match:
        rest = f"{match.group('pre')}{match.group('rest')}"
        if match.group("wake"):
            return "alarm", rest
        # "Remind me about my sister" with no time is a question about her.
        timed = parse_when(rest, datetime.now(), "reminder")[0] or _REPEAT_RE.search(rest)
        if timed or re.match(r"\s+to\s+\w", match.group("rest"), re.IGNORECASE):
            return "reminder", rest
        return None
    match = _CREATE_RE.match(text)
    if not match:
        return None
    mod, rest = match.group("mod"), match.group("rest")
    if _CODE_RE.search(mod) or _CODE_REST_RE.search(rest):
        return None
    if re.match(
        r"\s+(?:is|are|was|were|went|did|does|that|not)\b|\s+(?:of|on)\s+(?:what|how|why|who|where|when|our|the)\b",
        rest,
        re.IGNORECASE,
    ):
        return None
    length = _DURATION_RE.search(mod)
    if not match.group("verb"):
        # Without "set", only "timer for ten minutes" or "ten minute timer" asks for one.
        if mod.strip() and not length:
            return None
        if not re.match(r"[\s,.!?]*(?:$|(?:for|at|in|of|to|please)\b)", rest, re.IGNORECASE):
            return None
    if length:
        mod = f"{mod[: length.start()]} in {length.group('d')} {mod[length.end() :]}"
    return match.group("kind").lower(), f"{mod} {rest}"


def _is_reply(text: str) -> bool:
    """Is ``text`` only a time, answering "when?"."""
    due, rest = parse_when(text, datetime.now())
    return due is not None and not set(re.findall(r"[a-z']+", rest.lower())) - _REPLY_FILLER


def _clean(text: str) -> str:
    """The request without hesitations and the usual mishearings of a time or "to"."""
    text = re.sub(r"\b(?:u+h+|u+m+|erm?|hmm+)\b[\s,.…]*", "", text, flags=re.IGNORECASE)
    # "at 9 21 cm" is 9:21 p.m.
    text = re.sub(
        r"\b(at\s+\d{1,2})\s+([0-5]\d)(?!\d|\s*(?:seconds?|minutes?|hours?|days?|%))(\s*cm\b)?",
        lambda m: f"{m[1]}:{m[2]}{' pm' if m[3] else ''}",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(
        r"\b(remind\s+me)\s+(?:two|too)\s+(?!(?:and|seconds?|minutes?|hours?|days?|weeks?)\b)",
        r"\1 to ",
        text,
        flags=re.IGNORECASE,
    ).strip()


def is_request(text: str) -> bool:
    """Is this about setting, listing or cancelling a timer or reminder?"""
    text = _clean(text)
    session = current_session()
    if session.reminder_waiting:
        if _is_reply(text):
            return True
        session.reminder_waiting = None  # the question was not answered
    return (
        bool(_LIST_RE.match(text))
        or _asks_to_cancel(text) is not None
        or _requested(text) is not None
    )


def _asks_to_cancel(text: str) -> re.Match[str] | None:
    match = _CANCEL_RE.match(text)
    return None if not match or _CODE_RE.search(match.group("before")) else match


def _say(key: str, **values: object) -> str:
    return get_system_prompt("system_messages", f"reminder_{key}").format(**values)


def _length(seconds: float) -> str:
    left = max(1, round(seconds))
    parts = []
    for name, size in (("day", 86400), ("hour", 3600), ("minute", 60), ("second", 1)):
        count, left = divmod(left, size)
        if count:
            parts.append(f"{count} {name}{'s' if count != 1 else ''}")
    return " and ".join(parts[:2])


def _moment(due: datetime, now: datetime) -> str:
    clock = f"{due.hour % 12 or 12}:{due:%M} {'AM' if due.hour < 12 else 'PM'}"
    days = (due.date() - now.date()).days
    if days == 0:
        return f"at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    return f"on {due:%A}{'' if days < 7 else f', {due:%B} {due.day}'} at {clock}"


def _second_person(text: str) -> str:
    """ "call my mum" is read back as "call your mum"."""
    swaps = {
        "i am": "you are",
        "i'm": "you're",
        "i was": "you were",
        "i": "you",
        "my": "your",
        "me": "you",
        "mine": "yours",
        "myself": "yourself",
        "i've": "you've",
        "i'll": "you'll",
    }
    return re.sub(
        r"\b(?:i am|i was|i'm|i've|i'll|i|my|me|mine|myself)\b",
        lambda m: swaps[m.group(0).lower()],
        text,
        flags=re.IGNORECASE,
    )


def describe(reminder: Reminder, now: datetime) -> str:
    """ "the pasta timer, 4 minutes left" / "call your mum, tomorrow at 9:00 AM"."""
    due = datetime.fromtimestamp(reminder.due_at)
    if reminder.kind == "timer":
        name = f"the {reminder.label} timer" if reminder.label else "a timer"
        return f"{name}, {_length(reminder.due_at - now.timestamp())} left"
    name = _second_person(reminder.label) or (
        "an alarm" if reminder.kind == "alarm" else "a reminder"
    )
    return f"{name}, {_moment(due, now)}"


def ringing_text(reminder: Reminder) -> str:
    """What Casper says when it goes off."""
    label = _second_person(reminder.label)
    if reminder.kind == "timer":
        return _say("timer_done", label=f"{label} " if label else "").strip()
    if not label:
        return _say("alarm_done")
    return _say("due", label=label)


def handle(text: str, now: datetime | None = None) -> str | None:
    """Carry out a timer or reminder request; None when ``text`` is not one."""
    text = _clean(text)
    now = now or datetime.now()
    session = current_session()
    waiting, session.reminder_waiting = session.reminder_waiting, None
    store = ReminderStore()
    if _asks_to_cancel(text):
        return _cancel(text, store, now)
    if _LIST_RE.match(text):
        active = [r for r in store.all() if r.state == PENDING]
        # "How long is left on my timer?" is not asking about the reminders.
        if re.search(r"\btimers?\b", text, re.IGNORECASE) and not re.search(
            r"\b(?:alarms?|reminders?)\b", text, re.IGNORECASE
        ):
            active = [r for r in active if r.kind == "timer"]
            if not active:
                return _say("no_timer")
        elif not active:
            return _say("none")
        return _say("list", items="; ".join(describe(r, now) for r in active))
    wanted = _requested(text)
    if wanted:
        kind, rest = wanted
        if _REPEAT_RE.search(rest):
            return _say("no_repeat")
        due, rest = parse_when(rest, now, kind)
        label = _label(rest)
    elif waiting:
        kind, label = waiting
        due, _ = parse_when(text, now, "timer" if kind == "timer" else "reply")
    else:
        return None
    if due is None:
        session.reminder_waiting = (kind, label)
        return _say("how_long" if kind == "timer" else "when")
    limit = timedelta(days=int(get_setting("reminders", "max_days", default=366)))
    if due <= now:
        return _say("past")
    if due - now > limit:
        return _say("too_far", days=limit.days)
    store.add(kind, label, due.timestamp())
    if kind == "timer":
        length = _length(due.timestamp() - now.timestamp())
        said = _say("timer_set", label=f"{label} " if label else "", length=length)
        return said[:1].upper() + said[1:]
    if not label:
        return _say("alarm_set", when=_moment(due, now))
    return _say("set", label=_second_person(label), when=_moment(due, now))


def _cancel(text: str, store: ReminderStore, now: datetime) -> str:
    match = _asks_to_cancel(text)
    assert match is not None
    noun = match.group("noun").lower()
    kind = noun.rstrip("s")
    active = [r for r in store.all() if r.kind == kind]
    said = f"{match.group('before')} {match.group('after')}".lower()
    everything = noun.endswith("s") or bool(re.search(r"\b(?:all|every|both)\b", said))
    # "cancel my alarm for 7" names it by time, not by label.
    said = _DURATION_RE.sub(" ", said)
    clock_match = _CLOCK_RE.search(said)
    clock = _clock(clock_match) if clock_match else None
    if clock_match and clock:
        said = f"{said[: clock_match.start()]} {said[clock_match.end() :]}"
        hour, minute, ap = clock
        timed = []
        for reminder in active:
            due = datetime.fromtimestamp(reminder.due_at)
            same_hour = (
                due.hour == _hour24(hour, ap, "", "", True) if ap else due.hour % 12 == hour % 12
            )
            if same_hour and due.minute == minute:
                timed.append(reminder)
        active = timed
    words = set(re.findall(r"[a-z0-9']+", said)) - _FILLER
    if words:
        active = [r for r in active if words & set(re.findall(r"[a-z0-9']+", r.label.lower()))]
    if not active:
        return _say("not_found", kind=kind)
    if len(active) > 1 and not everything:
        return _say("which", items="; ".join(describe(r, now) for r in active))
    for reminder in active:
        store.remove(reminder.id)
    if len(active) > 1:
        return _say("cancelled_many", count=len(active), kind=kind)
    return _say("cancelled", kind=kind)


def notify(text: str) -> None:
    """Show a Mac notification, so a reminder is not missed while no page is open."""
    if not get_setting("reminders", "notify", default=True):
        return
    if _APP.is_file():
        try:
            subprocess.run(
                [str(_APP), "--notify", text], check=True, capture_output=True, timeout=10
            )
            return
        except (OSError, subprocess.SubprocessError) as exc:
            # Still show it; clicking this one opens Script Editor.
            logger.warning("Casper.app could not notify: %s", getattr(exc, "stderr", None) or exc)
    try:
        run_jxa(_NOTIFY_SCRIPT, [text])
    except Exception as exc:  # noqa: BLE001 — the page still rings
        logger.warning("Notification not shown: %s", exc)


def due_now() -> list[Reminder]:
    return ReminderStore().ring_due(time.time())
