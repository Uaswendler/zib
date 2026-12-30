"""The only three things Zib can ask of Bluesky: sign in, create a post, and check whether a post exists.

There is no code here to delete, reply, like, follow, message or change an account.
"""
import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

URL = "https://bsky.social"
MAX_LETTERS, MAX_BYTES = 300, 3000
TIMEOUT_SECONDS = 20
_COLLECTION = "app.bsky.feed.post"
_LINK = re.compile(r"https?://[^\s<>\"']+", re.I)


class Refused(Exception):
    """Bluesky said no, so nothing happened. `status` is its HTTP status."""

    def __init__(self, status: int, name: str) -> None:
        super().__init__(f"{status} {name}")
        self.status, self.name = status, name


class Lost(Exception):
    """No clear answer came back, so it may or may not have happened."""


@dataclass(frozen=True)
class Session:
    did: str
    handle: str
    token: str

    @property
    def scope(self) -> str:
        """What the password behind this session may do, or "" if the token doesn't say."""
        try:
            middle = self.token.split(".")[1]
            return str(json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))["scope"])
        except (IndexError, ValueError, KeyError, TypeError):
            return ""

    def __repr__(self) -> str:  # so the token can't end up in a log
        return f"Session({self.handle})"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect would carry the sign-in somewhere else


_opener = urllib.request.build_opener(_NoRedirects)


class Bluesky:
    def __init__(self, url: str = URL) -> None:
        self._url = url

    def sign_in(self, handle: str, password: str) -> Session:
        found = self._ask("com.atproto.server.createSession", {"identifier": handle, "password": password})
        try:
            return Session(str(found["did"]), str(found["handle"]), str(found["accessJwt"]))
        except KeyError as problem:
            raise Lost("the sign-in answer was incomplete") from problem

    def create(self, session: Session, key: str, text: str) -> None:
        record = {"$type": _COLLECTION, "text": text, "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        if marks := links_in(text):
            record["facets"] = marks
        self._ask("com.atproto.repo.createRecord", {"repo": session.did, "collection": _COLLECTION, "rkey": key, "record": record}, session.token)

    def find(self, session: Session, key: str) -> str | None:
        """The words of the post with this key, or None if there is no such post."""
        where = urllib.parse.urlencode({"repo": session.did, "collection": _COLLECTION, "rkey": key})
        try:
            return str(self._ask(f"com.atproto.repo.getRecord?{where}", None, session.token)["value"]["text"])
        except Refused as problem:
            if problem.name == "RecordNotFound":
                return None
            raise Lost("could not check for the post") from problem
        except (KeyError, TypeError) as problem:
            raise Lost("the answer was incomplete") from problem

    def _ask(self, what: str, body: dict | None, token: str = "") -> dict:
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
        request = urllib.request.Request(f"{self._url}/xrpc/{what}", None if body is None else json.dumps(body).encode(), headers)
        try:
            with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as problem:
            if 400 <= problem.code < 500 and problem.code != 408:
                raise Refused(problem.code, _name_of(problem)) from None
            raise Lost(f"HTTP {problem.code}") from None
        except (OSError, ValueError) as problem:  # dropped, timed out, or not JSON
            raise Lost(type(problem).__name__) from None
        except Exception as problem:  # http.client's own errors, such as a cut-off answer
            raise Lost(type(problem).__name__) from None
        if not isinstance(answer, dict):
            raise Lost("the answer was not what Bluesky sends")
        return answer


def _name_of(problem: urllib.error.HTTPError) -> str:
    try:
        return str(json.loads(problem.read(2000))["error"])[:60]
    except Exception:
        return ""


def links_in(text: str) -> list[dict]:
    """Bluesky only makes a link clickable when told which bytes it covers."""
    marks = []
    for found in _LINK.finditer(text):
        link = found[0].rstrip(".,;:!?]}")
        while link.endswith(")") and link.count(")") > link.count("("):  # keep the one in .../X_(y)
            link = link[:-1].rstrip(".,;:!?]}")
        start = len(text[:found.start()].encode("utf-8"))
        marks.append({"index": {"byteStart": start, "byteEnd": start + len(link.encode("utf-8"))},
                      "features": [{"$type": "app.bsky.richtext.facet#link", "uri": link}]})
    return marks
