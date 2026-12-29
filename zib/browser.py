"""A read-only web page reader for Zib: fetch a page and hand back its text.

Phase 1 of the browser-errands feature (see docs/specs/browser-errands.md): Zib opens a
PUBLIC web page the user points him at and reads it. He does not log in, click through,
submit, or buy anything — that is the safety gate of a later phase. Playwright is imported
lazily inside the live fetch, so the app runs fine until a page is actually requested.
"""
from collections.abc import Callable
from urllib.parse import urlparse

MAX_PAGE_CHARS = 6000  # keep a page comfortably inside the model's context window
NAV_TIMEOUT_MS = 20000


class CannotBrowse(Exception):
    """Raised with a blunt, user-facing message when a page can't be read."""


def is_safe_url(url: str) -> bool:
    """Only plain http(s) web addresses — never file:, javascript:, data:, etc."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def tidy_page(text: str, limit: int = MAX_PAGE_CHARS) -> str:
    """Collapse a page's whitespace and cap its length, so it fits the model."""
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= limit else collapsed[:limit].rstrip() + " …"


def fetch_page(url: str, *, timeout_ms: int = NAV_TIMEOUT_MS) -> tuple[str, str]:
    """Load a page in a headless browser and return (title, visible text). LIVE — hits the web."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise CannotBrowse(
            "My web browser isn't installed. Run: pip install playwright, then playwright install chromium."
        ) from error
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(headless=True)
            try:
                page = browser.new_context().new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                title = page.title()
                text = page.evaluate("() => (document.body && document.body.innerText) || ''")
            finally:
                browser.close()
    except CannotBrowse:
        raise
    except Exception as error:  # Playwright raises many types; any of them means "couldn't read it"
        raise CannotBrowse("Couldn't load that page. It's down, slow, or blocking me.") from error
    return title or "", text or ""


def read_page(url: str, fetch: Callable[[str], tuple[str, str]] = fetch_page) -> tuple[str, str]:
    """Validate the URL, fetch it, and return (title, tidied text). `fetch` is injectable for tests."""
    if not is_safe_url(url):
        raise CannotBrowse("That's not a web link I can open.")
    title, text = fetch(url)
    return title.strip(), tidy_page(text)
