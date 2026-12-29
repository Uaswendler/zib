"""Web errands: the task layer over the read-only browser driver.

Phase 1 only needs to pull a web address out of what the user said; the browsing itself
lives in `browser`. Later phases grow the see->think->act loop and the SAFE/COMMIT gate
here (see docs/specs/browser-errands.md).
"""
import re

# A full URL wins; otherwise a bare domain (reddit.com, en.wikipedia.org/wiki/X) that we make https.
_URL = re.compile(r"https?://[^\s<>\"']+", re.I)
_DOMAIN = re.compile(
    r"\b((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"(?:com|org|net|io|dev|gov|edu|co|ai|app|xyz|info|news|tv|me|us|uk|ca|de|fr|jp))"
    r"(/[^\s<>\"']*)?", re.I)
_TRAILING = ".,!?;:)]}'\"\u2019\u201d"


def _trim(url: str) -> str:
    return url.rstrip(_TRAILING)


def extract_url(text: str) -> str | None:
    """The first web address in `text`, or None. Bare domains get an https:// prefix."""
    found = _URL.search(text)
    if found:
        return _trim(found.group(0))
    domain = _DOMAIN.search(text)
    if domain:
        return _trim("https://" + domain.group(0))
    return None
