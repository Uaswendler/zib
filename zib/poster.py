"""Posts to Bluesky, and holds every limit on it.

Only the button in the drafts window calls this, after the user has seen the exact words. Neither the model nor
anything said out loud can reach it. If its own records can't be read, it refuses rather than forget the limits.
"""
import json
import logging
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

from zib import keys as windows_keys
from zib.bluesky import MAX_BYTES, MAX_LETTERS, Bluesky, Lost, Refused, Session

log = logging.getLogger("zib.poster")
DAILY_LIMIT = 5
DAY_SECONDS = 24 * 3600
KEY_NAME = "Zib Bluesky app password"
_APP_PASSWORD = re.compile(r"[a-z0-9]{4}(?:-[a-z0-9]{4}){3}")
_HANDLE = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_GAP = re.compile(r"\[[^\]\n]{1,40}\]")
_TID_LETTERS = "234567abcdefghijklmnopqrstuvwxyz"

NOT_CONNECTED = "Connect Bluesky first: right-click Zib and choose Connect Bluesky."
SWITCHED_OFF = "Posting is switched off. Right-click Zib to turn it back on."
APP_PASSWORDS = "https://bsky.app/settings/app-passwords"
_TOO_POWERFUL = {"com.atproto.access": "That's your real password. Make an app password for Zib instead.",
                 "com.atproto.appPassPrivileged": "That app password can read your messages. Make one without that box ticked."}
UNSURE = "Bluesky didn't answer, so I can't tell whether it went out. Look at your Bluesky page. If you try again, I'll check first."


class CannotPost(Exception):
    """Why it was not posted, in words for the user."""


class Poster:
    def __init__(self, folder: Path, site: Bluesky | None = None, keys=windows_keys, is_blocked: Callable[[], bool] = lambda: False) -> None:
        self._settings_file, self._record_file = folder / "posting.json", folder / "posted.jsonl"
        self._site, self._keys, self._is_blocked, self._lock = site or Bluesky(), keys, is_blocked, threading.Lock()

    # ---- the account

    @property
    def account(self) -> str:
        """The connected account's name, or "" if there is none."""
        return self._settings().get("handle", "")

    @property
    def is_on(self) -> bool:
        return bool(self.account) and self._settings().get("is_on") is True

    def set_on(self, is_on: bool) -> None:
        settings = self._settings()
        try:
            if not settings:
                raise OSError("the posting settings can't be read")
            self._save_settings({**settings, "is_on": is_on})
        except OSError:
            log.exception("could not change the posting switch")
            raise CannotPost(f"I couldn't change that. Posting is still {'off' if is_on else 'on'}. Try again in a moment.") from None

    def connect(self, handle: str, password: str) -> None:
        handle, password = handle.strip().lstrip("@").lower(), password.strip()
        handle = handle if "." in handle or not handle else f"{handle}.bsky.social"
        if not _HANDLE.fullmatch(handle):
            raise CannotPost("That doesn't look like a Bluesky name. It should be like name.bsky.social.")
        if not _APP_PASSWORD.fullmatch(password):
            raise CannotPost("That isn't an app password. They look like abcd-efgh-ijkl-mnop. Never give Zib your real password.")
        session = self._sign_in(handle, password)
        if problem := _TOO_POWERFUL.get(session.scope):
            raise CannotPost(problem)
        try:
            self._keys.save(KEY_NAME, password)
            self._save_settings({"handle": session.handle, "is_on": True})
        except OSError:
            log.exception("could not save the Bluesky connection")
            self.disconnect()
            raise CannotPost("Windows didn't save that, so Bluesky isn't connected. Try again in a moment.") from None
        log.info("connected Bluesky")

    def disconnect(self) -> None:
        """Forget the account and its password. Losing either one is enough to stop posting, so try both."""
        failed = False
        for forget in (lambda: self._settings_file.unlink(missing_ok=True), lambda: self._keys.delete(KEY_NAME)):
            try:
                forget()
            except OSError:
                log.exception("could not finish disconnecting Bluesky")
                failed = True
        if failed:
            raise CannotPost(f"I couldn't forget everything about Bluesky. To be sure, delete Zib's app password at {APP_PASSWORDS}.")
        log.info("disconnected Bluesky")

    # ---- posting

    def problem_with(self, draft_id: str, text: str) -> str:
        """Why this can't be posted now, or "" if it can."""
        if not self.account:
            return NOT_CONNECTED
        if not self.is_on:
            return SWITCHED_OFF
        if self._is_blocked():
            return "Claude is using the mouse right now. Wait until it's done, so the click is really yours."
        if not text.strip():
            return "The post is empty."
        if gap := _GAP.search(text):
            return f"Fill in or remove {gap[0]} first."
        if len(text) > MAX_LETTERS or len(text.encode("utf-8")) > MAX_BYTES:
            return f"It's too long. Bluesky allows {MAX_LETTERS} letters and this has {len(text)}."
        attempts = self._attempts()
        others = [a for a in attempts.values() if a["draft"] != draft_id and a["status"] != "failed"]  # "failed" is a definite no
        recent = [a for a in others if time.time() - a["at"] < DAY_SECONDS]
        if any(a["status"] == "posted" and a["text"] == text for a in others):
            return "You already posted exactly those words."
        if any(a["text"] == text for a in recent):
            return "Those words may already have gone out from another draft. Look at your Bluesky page, or try that draft again."
        if len(recent) >= DAILY_LIMIT:
            return f"That's {DAILY_LIMIT} posts in a day, which is the limit. Try again tomorrow."
        return ""

    def post(self, draft_id: str, text: str) -> str:
        """Post exactly this and return its address, or raise CannotPost."""
        with self._lock:
            if problem := self.problem_with(draft_id, text):
                raise CannotPost(problem)
            earlier = next((a for a in reversed(self._attempts().values()) if a["draft"] == draft_id), None)
            if earlier and earlier["status"] == "posted":
                if earlier["text"] == text:
                    return earlier["url"]
                raise CannotPost("You already posted an earlier version of this draft.")
            session = self._sign_in(self.account, self._password())
            # Keeping one key per draft means a late or repeated attempt can never become a second post.
            attempt = {"key": earlier["key"] if earlier else _new_key(), "draft": draft_id, "text": text}
            if earlier and (url := self._find(session, attempt)):
                return url
            return self._send(session, attempt, is_retry=earlier is not None)

    def _send(self, session: Session, attempt: dict, is_retry: bool) -> str:
        self._note({**attempt, "status": "sending"})  # before sending, so a crash can't hide a post from the limit
        try:
            self._site.create(session, attempt["key"], attempt["text"])
        except Refused as problem:
            if is_retry and (url := self._find(session, attempt)):  # refused because the first try landed late
                return url
            self._note({**attempt, "status": "failed"})
            log.warning("Bluesky refused a post: %s", problem)
            raise CannotPost("Bluesky says too many requests. Nothing was posted. Wait a while." if problem.status == 429
                             else "Bluesky refused it. Nothing was posted.") from None
        except Lost as problem:
            log.warning("no clear answer about a post: %s", problem)
            if url := self._find(session, attempt):
                return url
            self._note({**attempt, "status": "unknown"})  # it could still land late, so it counts
            raise CannotPost("Bluesky didn't answer properly. It doesn't look like it went out. Try again in a minute.") from None
        return self._posted(session, attempt)

    def _find(self, session: Session, attempt: dict) -> str:
        """The address of an earlier attempt that did go out, or "" if it did not."""
        try:
            words = self._site.find(session, attempt["key"])
        except Lost:
            raise CannotPost(UNSURE) from None
        if words is None:
            return ""
        url = self._posted(session, {**attempt, "text": words})
        if words != attempt["text"]:
            raise CannotPost(f"An earlier version of this draft did go out, so I didn't post the new words. It's at {url}")
        return url

    def _posted(self, session: Session, attempt: dict) -> str:
        url = f"https://bsky.app/profile/{session.handle}/post/{attempt['key']}"
        self._note({**attempt, "status": "posted", "url": url})
        log.info("posted to Bluesky")
        return url

    def _sign_in(self, handle: str, password: str) -> Session:
        try:
            return self._site.sign_in(handle, password)
        except Refused as problem:
            raise CannotPost("Bluesky says too many sign-ins. Wait a while." if problem.status == 429 else
                             "Bluesky didn't accept that name and app password.") from None
        except Lost:
            raise CannotPost("I couldn't reach Bluesky. Nothing was posted.") from None

    def _password(self) -> str:
        try:
            password = self._keys.load(KEY_NAME)
        except OSError:
            log.exception("could not read the saved app password")
            password = ""
        if not password:
            raise CannotPost(NOT_CONNECTED)
        return password

    # ---- what it keeps on disk

    def _settings(self) -> dict:
        try:
            found = json.loads(self._settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}  # not connected, so nothing can be posted
        return found if isinstance(found, dict) and isinstance(found.get("handle"), str) else {}

    def _save_settings(self, settings: dict) -> None:
        temporary = self._settings_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(settings), encoding="utf-8")
        os.replace(temporary, self._settings_file)

    def _attempts(self) -> dict[str, dict]:
        """The latest word on every post ever tried, by its key, oldest first."""
        try:
            entries = [json.loads(line) for line in self._record_file.read_text(encoding="utf-8").splitlines() if line.strip()]
            found: dict[str, dict] = {}
            for entry in entries:
                known = {name: entry[name] for name in ("key", "draft", "text", "status", "at")}
                found[known["key"]] = {**known, "url": entry.get("url", ""), "at": float(known["at"])}
            return found
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError):
            raise CannotPost(f"My record of past posts can't be read, so I won't post. It's {self._record_file}.") from None

    def _note(self, entry: dict) -> None:
        try:
            with self._record_file.open("a", encoding="utf-8") as file:
                file.write(json.dumps({**entry, "at": time.time()}, ensure_ascii=False) + "\n")
                file.flush()
                os.fsync(file.fileno())
        except OSError:
            log.exception("could not write the record of posts")
            if entry["status"] == "sending":
                raise CannotPost("I can't write down what I post, so I won't. Nothing was posted.") from None


def _new_key() -> str:
    """A Bluesky post key: the time in microseconds and a random tail, in its own alphabet."""
    number = (time.time_ns() // 1000 << 10) | secrets.randbelow(1024)
    return "".join(_TID_LETTERS[number >> shift & 31] for shift in range(60, -1, -5))
