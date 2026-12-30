"""Drafts social media posts for the user to edit and post themselves.

Zib only writes. Nothing here can reach a social media site, and the words stay on this PC.
"""
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from zib.brain import clean_for_speech
from zib.firewall import LEAD

log = logging.getLogger("zib.posts")
MAX_DRAFTS = 200
MAX_TOPIC = 500
MAX_EXAMPLES = 3            # approved posts shown to the model so it picks up the user's style
RECENT_SECONDS = 300.0      # after drafting, how long "the second one" means a draft
TOPIC_WAIT_SECONDS = 20.0   # after "about what?", how long the next words count as the topic
LIMITS = {"X": 280, "Bluesky": 300, "Threads": 500, "Instagram": 2200, "TikTok": 2200, "LinkedIn": 3000}

WORKING_LINE = "Fine, I'll write you something. Give me a second."
ABOUT_LINE = "A post about what?"
CANCELLED_LINE = "Fine. No post."
BROKE_LINE = "I tried to write it and got nothing usable. Ask me again."
FILE_LINE = "I can't get at my drafts file right now. Try again in a minute."
FULL_LINE = "My drafts pile is full. Delete some first. Say show my drafts."
NONE_LINE = "There aren't any drafts. Tell me what to write about."
SHOWING_LINE = "There. Your drafts."
NO_SUCH_LINE = "I didn't write that many."
TOO_LONG_LINE = "It's too long for that site, so cut it down before you use it."
NO_POSTING_LINE = "I don't post on your word alone. Say show my drafts, and press the button yourself."

_SITES = {"x": "X", "twitter": "X", "tweet": "X", "instagram": "Instagram", "insta": "Instagram", "facebook": "Facebook",
          "linkedin": "LinkedIn", "linked in": "LinkedIn", "tiktok": "TikTok", "tik tok": "TikTok", "threads": "Threads",
          "bluesky": "Bluesky", "blue sky": "Bluesky", "reddit": "Reddit", "youtube": "YouTube", "pinterest": "Pinterest"}
_SITE = "(?:" + "|".join(sorted((name for name in _SITES if name != "tweet"), key=len, reverse=True)) + r")\b"
_FILLER = (r"(?P<filler>(?:(?:an?|another|some|the|one|two|three|four|five|six|\d{1,2}|few|couple|of|new|quick|short|long|funny|fun|nice|good|"
           rf"simple|serious|professional|social|media|{_SITE})\s+)*)")
_LEADS_ON = (r"(?=\W*$|\W+(?:about|on|for|to|saying|that|announcing|telling|asking|promoting|celebrating|thanking|explaining|introducing|"
             r"describing|inviting|where|with|please)\b)")  # so "a post request" and "the post install step" are not posts
_KIND = (rf"(?:(?P<kind>tweet|post|caption|status(?: update)?)s?\b{_LEADS_ON}|"
         rf"something(?=\s+(?:(?:for|on)\s+(?:my\s+)?{_SITE}|about\b.*\s(?:for|on)\s+(?:my\s+)?{_SITE}\W*$)))")
_DRAFT = re.compile(
    LEAD + r"(?:help me )?(?:i (?:need|want) |(?P<verb>draft|write|make|create|come up with|think up|give|do|post|publish|share)(?: up)? )"
    rf"(?:me |us )?{_FILLER}{_KIND}(?P<rest>.*)$", re.I | re.S)
_DIRECT = re.compile(LEAD + r"(?P<kind>tweet|post) (?:about\b|saying\b|that (?=(?:i|we)\b))(?P<rest>.*)$", re.I | re.S)  # "tweet about my game"
_A_POST = rf"(?={_FILLER.replace('?P<filler>', '?:')}(?:tweet|post|caption)s?\b)"
_MISHEARD = tuple((re.compile(rf"^\W*{heard}", re.I), meant) for heard, meant in (  # what quiet requests have come out as
    (rf"(?:(?:it'?s|is|to|a)\W+){{0,2}}(?:draft (?:of an?|of|or an?|or|an?)|drafted(?: an?)?) {_A_POST}", "draft a "),
    (rf"(?:(?:it'?s|is) )?a writing (?:an? )?{_A_POST}", "write a "),
    (rf"(?:to|and) (?=(?:write|draft) an? {_A_POST})", ""),
    (r"(?:to|it'?s) (?=(?:show|open) (?:me )?my drafts\W*$)", "")))
_FOR_SITE = rf"(?:for|on|to)\s+(?:my\s+)?(?P<site>{_SITE})"
_SITE_FIRST = re.compile(rf"^\W*{_FOR_SITE}(?:\s+(?:page|account)\b)?", re.I)
_SITE_LAST = re.compile(rf"\W+(?:for|on)\s+(?:my\s+)?(?P<site>{_SITE})(?:\s+(?:page|account))*\W*$", re.I)  # not "to": "moving to Threads"
_ABOUT = re.compile(r"^\W*(?:about|on|for|announcing)\b\s*", re.I)
_MANNERS = re.compile(r"(?:\W+(?:please|for me|thanks|thank you))+\W*$", re.I)
_CANCEL = re.compile(r"\W*(?:(?:actually|oh|um|uh|well)\W+)*(?:no|nope|nah|nothing|stop|cancel|never ?mind|forget|don'?t)"
                     r"(?:\W+(?:never ?mind|forget|about|bother|worry|it|that|this|thanks|thank you|then|now|please|zib))*\W*", re.I)
_NOT_TOPIC = re.compile(
    LEAD + r"(?:$|(?:yes|yeah|yep|yup|sure|ok|okay)\W*$|(?:what|who|when|where|why|how|which)(?:'s|'re)?\s+(?:is|are|was|were|do|does|did|can|could|will|would|should|time|day|about|much|many|long)\b|"
    r"(?:what|who|when|where|how)'s\b|(?:is|are|do|does|did|can|could|will|would|should|have|has)\s+(?:it|i|you|we|they|he|she|there|the|that|this|my)\b|"
    r"(?:open|close|play|pause|stop|skip|turn|set|remind|scan|block|unblock|search|google|look|show|read|tell|ask|check|mute|unmute|minimize|switch|"
    r"press|type|shut|wake|volume)\b)|\?\s*$", re.I)
_ORDER = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "fifth": 4, "last": -1}
_NTH = "|".join(_ORDER)
_SHOW = re.compile(LEAD + r"(?:show|open|see|list|read|pull up|bring up|let me see|where are|what are)(?: me| up)? (?:all )?(?:of )?(?:my |the |your |those |these )?"
                   r"(?:(?:post |tweet |social media )?drafts|draft(?:ed)? (?:posts|tweets|captions))"
                   r"(?: (?:that )?you(?:'ve)? (?:wrote|made|did|have|got|written))?(?: please)?\W*$", re.I)
_READ = re.compile(LEAD + rf"(?:read|say|what'?s|what is)(?: me)?(?: out)? (?:the |my )?(?P<which>{_NTH}) (?P<noun>draft|version|one)(?: please| again)?\W*$", re.I)
_WRITTEN = r"(?:draft|post|tweet|caption|version)s?"
_PUBLISH = re.compile(
    LEAD + rf"(?:(?:post|publish|share|tweet|upload) (?:it|that|this|them|(?:the|that|this) (?:{_NTH}) one|(?:the|my|that|this) (?:\w+ ){{0,2}}{_WRITTEN}(?: about .+)?)|"
    rf"send (?:the|my|that|this) (?:\w+ )?(?:tweet|post|caption))(?:\s+(?:now|please|for me|online|{_FOR_SITE}))*\W*$", re.I)


@dataclass(frozen=True)
class Ask:
    topic: str
    site: str = ""


@dataclass(frozen=True)
class Draft:
    id: str
    text: str
    topic: str = ""
    site: str = ""
    made: float = 0.0
    is_ready: bool = False  # the user approved it
    posted: str = ""        # where it was posted, once it was


def limit_for(site: str) -> int:
    """The most letters a post can have there; 0 when there is no practical limit."""
    return LIMITS.get(site, 0)


def _as_meant(text: str) -> str:
    """Undo the ways a drafting request is commonly misheard."""
    for heard, meant in _MISHEARD:
        if heard.search(text):
            return heard.sub(meant, text, count=1)
    return text


def parse_request(text: str) -> Ask | None:
    """What they want a post about and for which site, or None if they asked for no post."""
    text = _as_meant(text)
    if direct := _DIRECT.search(text):
        return _ask(direct["rest"], "tweet" if direct["kind"].lower() == "tweet" else "")
    found = _DRAFT.search(text)
    if not found:
        return None
    kind, named = (found["kind"] or "").lower(), re.search(rf"\b{_SITE}", found["filler"], re.I)
    if kind.startswith("status") and not named:
        return None  # "a status update on the scan" is no post
    if re.search(r"\bthe\b", found["filler"], re.I) and (found["verb"] or "").lower() not in ("draft", "write", "create"):
        return None  # "I need the post"
    return _ask(found["rest"], named[0] if named else kind if kind == "tweet" else "")


def _ask(rest: str, site: str) -> Ask:
    rest = _MANNERS.sub("", rest)
    for pattern in (_SITE_FIRST, _SITE_LAST):
        if placed := pattern.search(rest):
            site, rest = placed["site"], rest[:placed.start()] + rest[placed.end():]
    return Ask(_topic(rest), _SITES.get(" ".join(site.lower().split()), ""))


def _topic(words: str) -> str:
    return " ".join(_ABOUT.sub("", words).split()).strip(" .,!?:;-")[:MAX_TOPIC]


class Drafts:
    """The saved drafts, safe to use from the window and from Zib's mind at once."""

    def __init__(self, path: Path) -> None:
        self._path, self._lock = path, threading.Lock()

    def all(self) -> tuple[Draft, ...]:
        with self._lock:
            return self._load()[0]

    def add(self, topic: str, site: str, texts: list[str]) -> tuple[Draft, ...]:
        new = tuple(Draft(uuid.uuid4().hex[:12], text, topic, site, time.time()) for text in texts)
        self._rewrite(lambda drafts: (*drafts, *new))
        return new

    def keep(self, draft: Draft) -> None:
        """Save a changed draft, putting it back if it has gone missing from the file."""
        self._rewrite(lambda drafts: tuple(draft if d.id == draft.id else d for d in drafts) if any(d.id == draft.id for d in drafts)
                      else (*drafts, draft))

    def remove(self, draft_id: str) -> None:
        self._rewrite(lambda drafts: tuple(d for d in drafts if d.id != draft_id))

    def _rewrite(self, change: Callable[[tuple[Draft, ...]], tuple[Draft, ...]]) -> None:
        with self._lock:
            drafts, has_damage = self._load()
            if has_damage:  # saving drops the entries that can't be read, so keep a copy of them
                log.warning("some drafts are damaged; keeping a copy of the file")
                shutil.copy2(self._path, self._aside())
            self._save(change(drafts))

    def _aside(self) -> Path:
        return self._path.with_name(f"posts.broken-{time.time_ns()}.json")

    def _load(self) -> tuple[tuple[Draft, ...], bool]:
        """The drafts that can be read, and whether any could not."""
        try:
            items = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(items, list):
                raise ValueError("not a list")
        except FileNotFoundError:
            return (), False
        except ValueError:
            log.warning("the drafts file is damaged; setting it aside")
            os.replace(self._path, self._aside())
            return (), False
        good = [item for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)
                and all(isinstance(item.get(key, ""), str) for key in ("topic", "site", "posted")) and isinstance(item.get("text"), str)]
        fields = Draft.__dataclass_fields__
        return tuple(Draft(**{key: value for key, value in item.items() if key in fields}) for item in good), len(good) < len(items)

    def _save(self, drafts: tuple[Draft, ...]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps([asdict(d) for d in drafts], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self._path)


class Posts:
    """Handles everything the user says about drafting posts, before Zib's own character gets involved."""

    def __init__(self, drafts: Drafts, write: Callable[[str, str, int, tuple[str, ...]], list[str]],
                 say: Callable[[str], None], show: Callable[[], None]) -> None:
        self._drafts, self._write, self._say, self._show = drafts, write, say, show
        self._latest: tuple[Draft, ...] = ()
        self._latest_at = 0.0
        self._waiting: Ask | None = None  # asked for a post without saying what about
        self._waiting_since = 0.0

    def hear(self, text: str, handled: str | None = None) -> str | None:
        """Do what they asked and return what to say, or None if it was not about drafting posts.

        Words already handled elsewhere only end a pending "about what?", and that answer is passed back.
        """
        waiting, self._waiting = self._waiting, None
        if handled:
            return handled
        if waiting and time.monotonic() - self._waiting_since > TOPIC_WAIT_SECONDS:
            waiting = None
        try:
            return self._answer(text, waiting)
        except OSError:
            log.exception("could not use the drafts file")
            return FILE_LINE

    def _answer(self, text: str, waiting: Ask | None) -> str | None:
        if _SHOW.search(_as_meant(text)):
            if not self._drafts.all():
                return NONE_LINE
            self._show()
            return SHOWING_LINE
        if _PUBLISH.search(text):
            return NO_POSTING_LINE
        is_recent = time.monotonic() - self._latest_at < RECENT_SECONDS
        if self._latest and (found := _READ.search(text)) and (is_recent or found["noun"].lower() != "one"):
            return self._read(_ORDER[found["which"].lower()])
        ask = parse_request(text)
        if ask is None and waiting:
            if _CANCEL.fullmatch(text):
                return CANCELLED_LINE
            ask = None if _NOT_TOPIC.search(text) else _ask(text, waiting.site)
            if ask and not ask.topic:
                return None
        if ask is None:
            return None
        if not ask.topic:
            self._waiting, self._waiting_since = ask, time.monotonic()
            return ABOUT_LINE
        wants_posting = re.search(LEAD + r"(?:post|publish|share|tweet)\b", text, re.I)
        return self._draft(ask) + (f" {NO_POSTING_LINE}" if wants_posting else "")

    def _draft(self, ask: Ask) -> str:
        saved = self._drafts.all()
        if len(saved) >= MAX_DRAFTS:
            return FULL_LINE
        self._say(WORKING_LINE)
        limit = limit_for(ask.site)
        examples = tuple(d.text for d in saved if d.is_ready)[-MAX_EXAMPLES:]
        try:
            texts = [text.strip() for text in self._write(ask.topic, ask.site, limit, examples) if text.strip()]
        except Exception:
            log.exception("could not draft a post")
            return BROKE_LINE
        if not texts:
            return BROKE_LINE
        fitting = [text for text in texts if not limit or len(text) <= limit]
        self._latest = self._drafts.add(ask.topic, ask.site, fitting or texts)
        log.info("drafted %d posts", len(self._latest))
        self._latest_at = time.monotonic()
        count = len(self._latest)
        intro = f"I wrote {count}. Here's the first: " if count > 1 else "Here: "
        return f"{intro}{_aloud(self._latest[0].text)}" + ("" if fitting else f" {TOO_LONG_LINE}")

    def _read(self, index: int) -> str:
        if index >= len(self._latest):
            return NO_SUCH_LINE
        current = {d.id: d for d in self._drafts.all()}.get(self._latest[index].id)
        return _aloud(current.text) if current else "You deleted that one."


def _aloud(text: str) -> str:
    """A post as he would read it out: no hashtags or emoji, and gaps said as gaps."""
    text = re.sub(r"\[([^\]]{1,40})\]", r"blank for the \1", text)
    return clean_for_speech(re.sub(r"(?:\s|^)#\w+", " ", text)) or "It's all hashtags. Look at it yourself."
