"""Roast me: one look at the screen, one brutal line, and a clip of Zib saying it.

The screenshot only ever goes to the local model. Whatever makes the clip is given the words and his voice, never
the picture, so what was on the screen can't end up in something the user shares.
"""
import getpass
import logging
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from zib import clean
from zib.firewall import LEAD
from zib.screen import CannotSeeScreen

log = logging.getLogger("zib.roast")
TRIES = 3
REMEMBERED = 6  # recent lines he is told not to repeat
WORKING_LINE = "Oh, gladly. Let me see what we're working with."
BROKE_LINE = "I looked, and for once I've got nothing. Ask me again."
PRIVATE_LINE = "That one had your private crap in it, so there's no clip. You're welcome."
SHELF_LINE = "There. Your greatest hits."
SAVED_LINE = "Saved that one. Say show my roasts, if you've got the guts to share it."
NO_CLIP_LINE = "The clip didn't work. You got the insult for free."
WAIT_FOR_SPEECH_SECONDS = 60.0  # drawing while he talks could make his voice stutter

_THEIRS = (r"(?:me|us|(?:my|this|the) (?:screen|desktop|set-?up|tabs?|browser|window|work|code|game|life|pc|computer|mess)|"
           r"what(?:ever)? i'?m (?:doing|up to|looking at|working on|playing|watching))")
_NAMES_FOR_HIM = r"(?:you )?(?:(?:little|fucking|tiny) )*(?:shit|bitch|bastard|asshole|fucker|coward|alien|dumbass)"
_END = rf"(?:\W+(?:again|please|now|then|zib|harder|properly|one more time|go on|come on|{_NAMES_FOR_HIM}))*\W*$"
_ROAST = re.compile(LEAD + rf"(?:(?:go on|come on|do your worst)\W+)*(?:roast {_THEIRS}|(?:give me|do) (?:a|another) roast){_END}", re.I)
_SHELF = re.compile(LEAD + rf"(?:show|open|play|see)(?: me)?(?: (?:my|the|your|all|of))* roasts?(?: (?:clips?|videos?|folder))?{_END}", re.I)
_PRIVATE = re.compile(
    r"\S@\S|https?:|www\.|\b[\w-]+\.(?:com|org|net|io|gov|edu|co|me|uk)\b|[a-z]:\\|\w[\\/]\w+[\\/]|"
    r"[$\u00a3\u20ac]\s?\d|\d(?:[ .,-]?\d){3,}", re.I)  # addresses, links, file paths, and anything as long as a card's last four digits
_SENSITIVE = re.compile(  # health, money, love lives, trouble with the law, and secrets
    r"\b(?:doctor|dentist|hospital|clinic|medical|medicin|medicat|prescri|diagnos|symptom|surgery|therap|psychiatr|rehab|pregnan|fertility|"
    r"cancer|disease|illness|std\b|hiv\b|depress(?:ion|ed)\b|antidepress|anxiety|suicid|test results|blood test|meds?\b|pills?\b|diabet|adhd|autis|"
    r"money|broke\b|rent\b|dollars?\b|bucks\b|euros?\b|balance\b|paypal|venmo|savings\b|wages?\b|refund|"
    r"bank|overdra|debt|loans?\b|mortgage|salary|payslip|paycheck|payday|credit (?:card|score)|bankrupt|evict|foreclos|unpaid|invoice|tax(?:es)?\b|"
    r"ex\b|exes\b|girlfriend|boyfriend|wife\b|husband|spouse|fianc|marriage|crush\b|lonely|single and|"
    r"divorc|affair\b|cheating on|break-?up|dating|tinder|grindr|hinge\b|bumble|porn|onlyfans|sexts?\b|nudes?\b|"
    r"lawyer|lawsuit|court\b|arrest|probation|custody|police|cops?\b|jail|prison|speeding|parking (?:fine|ticket)|passwords?\b|passcode|pin code)", re.I)
_HARMLESS = re.compile(r"(?<![\d$\u00a3\u20ac.,-])(?:(?:19|20)\d\d|\d{1,3}(?:,\d{3})+)(?![\d.,-]*\d)")  # a year, or a count such as 4,212


def wants_roast(text: str) -> bool:
    return bool(_ROAST.search(text))


def wants_shelf(text: str) -> bool:
    return bool(_SHELF.search(text))


def is_shareable(line: str) -> bool:
    """False if the line repeats something that looks private. The model is told not to; this is for when it does."""
    user = getpass.getuser()
    return not _SENSITIVE.search(line) and not _PRIVATE.search(_HARMLESS.sub("many", line)) and not re.search(rf"\b{re.escape(user)}\b", line, re.I)


class Roasts:
    def __init__(self, see: Callable[[], str], write: Callable[[str, tuple[str, ...]], str], say: Callable[..., None],
                 film: Callable[[str, object], None], show: Callable[[], None]) -> None:
        self._see, self._write, self._say, self._film, self._show = see, write, say, film, show
        self._earlier: tuple[str, ...] = ()

    def hear(self, text: str) -> str | None:
        """Roast them, or open the folder of clips. Returns what he said, or None if they asked for neither."""
        if wants_shelf(text):
            self._show()
            self._say(SHELF_LINE)
            return SHELF_LINE
        return self._roast() if wants_roast(text) else None

    def _roast(self) -> str:
        try:
            image = self._see()  # before he speaks, or his own bubble is in the picture
            self._say(WORKING_LINE)
            line, is_safe = self._line_for(image)
        except CannotSeeScreen as problem:
            self._say(str(problem))
            return str(problem)
        except Exception:
            log.exception("could not roast them")
            line, is_safe = "", False
        if not line:
            self._say(BROKE_LINE)
            return BROKE_LINE
        self._earlier = (*self._earlier, line)[-REMEMBERED:]
        if is_safe:
            self._say(line, on_sound=lambda sound: self._film(line, sound))
        else:
            self._say(line)
            self._say(clean.tidy(PRIVATE_LINE))
        return line

    def _line_for(self, image: str) -> tuple[str, bool]:
        """A line fit for a clip if he can manage one, else the last he came up with."""
        line = ""
        for _ in range(TRIES):
            try:
                line = self._write(image, self._earlier) or line
            except Exception:
                if not line:
                    raise
                log.warning("could not try for another line", exc_info=True)
                break
            if line and is_shareable(line):
                return line, True
        return line, False


class Studio:
    """Turns a roast into a clip in the background, once he has finished saying it."""

    def __init__(self, folder: Path, make: Callable[[str, object, Path], None], say: Callable[[str], None],
                 is_talking: Callable[[], bool]) -> None:
        self._folder, self._make, self._say, self._is_talking = folder, make, say, is_talking
        self._one_at_a_time = threading.Lock()

    def film(self, line: str, sound) -> None:
        threading.Thread(target=self._film, args=(line, sound), name="roast-clip", daemon=True).start()

    def _film(self, line: str, sound) -> None:
        with self._one_at_a_time:
            deadline = time.monotonic() + WAIT_FOR_SPEECH_SECONDS
            while self._is_talking() and time.monotonic() < deadline:
                time.sleep(0.1)
            try:
                if not len(sound):
                    raise RuntimeError("there was no voice to film")
                for leftover in self._folder.glob("*.part"):  # he was closed while making one
                    leftover.unlink(missing_ok=True)
                self._make(line, sound, self._new_path())
            except Exception:
                log.exception("could not make the clip")
                self._say(NO_CLIP_LINE)
                return
            self._say(SAVED_LINE)

    def _new_path(self) -> Path:
        name = time.strftime("roast %Y-%m-%d %H.%M.%S")
        path, count = self._folder / f"{name}.mp4", 1
        while path.exists():
            count += 1
            path = self._folder / f"{name} ({count}).mp4"
        return path
