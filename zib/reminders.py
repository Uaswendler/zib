"""Reminders and timers Zib keeps for the user. One readable JSON file.

A reminder is just a time to speak up and the thing to say. Parsing "in 20
minutes" or "at 9pm" into a real moment happens here, where it can be tested,
not in the model, which is bad at clock math.
"""
import json
import os
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

MAX_REMINDERS = 50
MAX_TEXT_CHARS = 120

_UNIT_SECONDS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60,
                 "h": 3600, "hr": 3600, "hour": 3600, "d": 86400, "day": 86400}
# "in 20 minutes", "20 min", "5m", "in 2 hours"
_RELATIVE = re.compile(r"(?:in\s+)?(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|[smhd])\b", re.I)
# "at 9pm", "9:30", "tomorrow at 8am", "at 21:00"
_ABSOLUTE = re.compile(r"(tomorrow\s+)?(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", re.I)


@dataclass(frozen=True)
class Reminder:
    due: float
    text: str


def _unit(word: str) -> int:
    word = word.lower()
    return _UNIT_SECONDS[word] if word in _UNIT_SECONDS else _UNIT_SECONDS[word.rstrip("s")]


def parse_when(phrase: str, now: float) -> float | None:
    """Turn a time phrase into an absolute epoch, or None if it can't be read."""
    phrase = " ".join(phrase.split()).strip().lower()
    if not phrase:
        return None
    relative = _RELATIVE.fullmatch(phrase)
    if relative:
        return now + int(relative.group(1)) * _unit(relative.group(2))
    absolute = _ABSOLUTE.fullmatch(phrase)
    if absolute:
        return _at_clock_time(absolute, now)
    return None


def _at_clock_time(match: re.Match, now: float) -> float | None:
    tomorrow, hour, minute, meridiem = match.groups()
    hour, minute = int(hour), int(minute or 0)
    if meridiem:
        hour = hour % 12 + (12 if meridiem.lower() == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    base = datetime.fromtimestamp(now)
    target = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if tomorrow:
        target += timedelta(days=1)
    elif target.timestamp() <= now:
        target += timedelta(days=1)  # that time already passed today, so mean the next one
    return target.timestamp()


def add(items: tuple[Reminder, ...], reminder: Reminder) -> tuple[Reminder, ...]:
    text = " ".join(reminder.text.split())[:MAX_TEXT_CHARS] or "the thing you forgot"
    kept = (*items, Reminder(reminder.due, text))
    return tuple(sorted(kept, key=lambda r: r.due))[-MAX_REMINDERS:]


def due(items: tuple[Reminder, ...], now: float) -> tuple[tuple[Reminder, ...], tuple[Reminder, ...]]:
    """Split into (ready to fire now, still waiting)."""
    ready = tuple(r for r in items if r.due <= now)
    waiting = tuple(r for r in items if r.due > now)
    return ready, waiting


def humanize(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 90:
        return "in a minute"
    if seconds < 3600:
        return f"in {round(seconds / 60)} minutes"
    if seconds < 86400:
        return f"in about {round(seconds / 3600)} hours"
    return f"in {round(seconds / 86400)} days"


def load(path: Path) -> tuple[Reminder, ...]:
    if not path.exists():
        return ()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return tuple(Reminder(float(r["due"]), str(r["text"])) for r in data)
    except (ValueError, TypeError, KeyError, OSError):
        return ()


def save(path: Path, items: tuple[Reminder, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps([asdict(r) for r in items], indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
