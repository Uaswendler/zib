"""Keeps a smaller brain from acting on small talk.

Small models are good at doing what was asked but add an action to nearly every reply: told
"you're ugly", one tried to close Notepad. So with a smaller brain an action only runs if the
user's own words could be asking for it. ZIB_CAREFUL=1 switches this on; the installer sets it.
"""
import os
import re
import time
from dataclasses import replace
from datetime import datetime

from zib.claude import Request
from zib.reminders import parse_when

IS_ON = os.environ.get("ZIB_CAREFUL", "").strip() == "1"
TEMPERATURE = 0.6
HINT = """

Before you answer, decide: did their LAST message ask you to do something? Usually it did not. Greetings, feelings, insults, jokes, sums and questions about them or you are just talk: answer in one or two short sentences with NO bracket at all. Use a bracket only for a clear request, and copy times exactly as they said them ("at 9pm")."""

_ASKS = {kind: re.compile(rf"\b(?:{words})", re.I) for kind, words in {
    "do": r"open|clos|launch|fire up|load|get me|start|run\b|play|paus|resum|skip|next|previous|stop|(?:un)?mut|volume|loud|quiet|turn|switch|minimi|maximi|typ(?:e|ing)\b|"
          r"exit|kill|lower|crank|silenc|sound|hit|writ|enter|bring|put|refresh|reload|scroll|zoom|get rid|back\b|spotify|"
          r"press|copy|paste|undo|save|go to|take me|pull up|bring up|put on|search|google|look up|youtube|show me|shut|quit|hide|new tab",
    "remind": r"remind|ping|count ?down|let me miss|noon|midnight|timer|alarm|wake me|nudge|forget|in \w+ (?:minute|hour|second)|at \d|tomorrow|tonight",
    "look": r"look|check|colou?r|shirt|outfit|see|watch|camera|webcam|wear|face|hair|holding|behind me|room",
    "readscreen": r"screen|monitor|that\b|wrong|see|look|read|this|here|window|tab|page|error|says?|doing|working on|playing",
    "clip": r"cop(?:y|ied)|clipboard|paste",
    "security": r"hack|watching me|track|secur|virus|malware|firewall|safe|intrud|attack|protect|ports?\b|spy|threat|scan|update|breach",
    "errand": r"page|site|web|https?|www|link|article|\w+\.(?:com|org|net|io)|sign|book|order|buy|cart|find|set up|look|search",
    "screen": r"click|sort|connect|updat|empty|log\b|select|scroll|clean|setting|chang|turn|fill|set\b|install|mov|renam|drag|enabl|disabl|check|uncheck|creat|add|delet",
    "ask": r"who|headline|forecast|google|search|check|any |what|when|where|why|how|which|is|are|does|did|will|can|weather|news|price|scor|latest|tell me|find out|look up",
    "code": r"cod|whip up|automat|program|script|app\b|website|game|build|writ|mak|creat|fix|bug|debug|page|tool",
    "duet": r"e?mail|messag|agenda|have (?:on )?today|inbox|calendar|meeting|appointment|schedul|duet|account|drive\b|doc",
}.items()}
_YES = re.compile(r"^\W*(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|do it|go (?:ahead|on|for it)|fine|alright)\b", re.I)
_MOOD_NOTE = re.compile(r"\n\(Your mood: .*\)\s*$", re.S)  # persona.with_mood adds it; they are not the user's words
_UNIT = r"(second|sec|minute|min|hour|hr)s?\b"
_LENGTH = re.compile(rf"\b(?:in|for|timer) (\d+|an?|half an) {_UNIT}(?! and\b)|\b(\d+)[ -]{_UNIT} timer", re.I)
_CLOCK = re.compile(r"(\btomorrow )?\b(?:at )?(\d{1,2})(:\d\d)? ?([ap])\.?m\b\.?( tomorrow\b)?|"
                    r"(\btomorrow )?\bat (\d{1,2})(:\d\d)?\b(?! ?[ap]\.?m\b)(?! ?%)( tomorrow\b)?", re.I)
_OTHER_DAY = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day|\bday after|\bdays?\b|\bweek|\bmonth|\bevery\b|\d\.\d|\band a half", re.I)
_NIGHT = re.compile(r"\b(?:tonight|evening|afternoon)\b", re.I)
_MORNING = re.compile(r"\bmorning\b", re.I)
UNASKED_LINE = "Hm. Say that again?"  # its whole answer was an action nobody asked for
_RECENT = 3  # after "yes", what was offered counts as the user's words


def _words(message: dict) -> str:
    return _MOOD_NOTE.sub("", message["content"])


def is_asked_for(kind: str, history: tuple[dict, ...]) -> bool:
    """True if the user's words could be asking for this kind of action."""
    if kind not in _ASKS or not history:
        return True
    words = _words(history[-1])
    if _YES.match(words):
        words = " ".join(_words(message) for message in history[-_RECENT:])
    return bool(_ASKS[kind].search(words))


def _half_of_day(hour: int, minute: int, said: str, now: datetime) -> str:
    """am or pm for a bare "at 6": what they hinted at, or else whichever comes next."""
    if _NIGHT.search(said):
        return "pm"
    if _MORNING.search(said):
        return "am"
    minutes_until = (hour % 12 * 60 + minute - now.hour * 60 - now.minute) % (24 * 60)
    return "am" if 0 < minutes_until <= 12 * 60 else "pm"


def _time_in(said: str, now: datetime) -> str:
    """The time in the user's words, written the way reminders reads it. Empty unless it is plain what they meant."""
    lengths, clocks = _LENGTH.findall(said), _CLOCK.findall(said)
    if _OTHER_DAY.search(said) or len(lengths) + len(clocks) != 1:
        return ""
    if lengths:
        amount, unit = lengths[0][:2] if lengths[0][0] else lengths[0][2:]
        if amount.lower() == "half an":
            return "in 30 minutes" if unit.lower() in ("hour", "hr") else ""
        return f"in {amount if amount.isdigit() else 1} {unit}"
    before, hour, minutes, half, after, bare_before, bare_hour, bare_minutes, bare_after = clocks[0]
    is_tomorrow = bool(before or after or bare_before or bare_after)
    hour, minutes = hour or bare_hour, minutes or bare_minutes
    if not half and 1 <= int(hour) <= 12:
        if is_tomorrow and not (_NIGHT.search(said) or _MORNING.search(said)):
            return ""
        half = _half_of_day(int(hour), int(minutes[1:] or 0), said, now)
    suffix = f"{half[0].lower()}m" if half else ""
    return f"{'tomorrow ' if is_tomorrow else ''}at {hour}{minutes}{suffix}"


def with_their_time(request: Request, history: tuple[dict, ...], now: datetime | None = None) -> Request:
    """Small models get reminder times wrong ("9pm" became "in 1 hour"), so use the time the user said."""
    if request.kind != "remind" or "|" not in request.text or not history:
        return request
    when = _time_in(_words(history[-1]), now or datetime.now())
    if not when or parse_when(when, time.time()) is None:
        return request
    return replace(request, text=f"{when} | {request.text.split('|', 1)[1].strip()}")
