"""A read-only web page reader for Zib: fetch a page and hand back its text.

Phase 1 of the browser-errands feature (see docs/specs/browser-errands.md): Zib opens a
PUBLIC web page the user points him at and reads it. He does not log in, click through,
submit, or buy anything — that is the safety gate of a later phase. Playwright is imported
lazily inside the live fetch, so the app runs fine until a page is actually requested.
"""
from collections.abc import Callable
from typing import NamedTuple
from urllib.parse import urlparse

MAX_PAGE_CHARS = 6000  # keep a page comfortably inside the model's context window
NAV_TIMEOUT_MS = 20000
ACTION_TIMEOUT_MS = 10000


class CannotBrowse(Exception):
    """Raised with a blunt, user-facing message when a page can't be read."""


def _import_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise CannotBrowse(
            "My web browser isn't installed. Run: pip install playwright, then playwright install chromium."
        ) from error
    return sync_playwright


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
    sync_playwright = _import_playwright()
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


class Element(NamedTuple):
    ref: str    # a handle for this element in the CURRENT snapshot (stale after the page changes)
    role: str   # link, button, textbox…
    name: str   # the visible label / text — what the gate classifies
    href: str = ""
    kind: str = ""  # an <input>'s type, e.g. text, search, password


# Collect visible, interactive elements and tag each with a fresh ref. No side effects; read-only DOM.
_COLLECT_JS = """() => {
  const out = [];
  const nodes = document.querySelectorAll('a,button,input,textarea,select,[role=button],[onclick]');
  let i = 0;
  for (const el of nodes) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    el.setAttribute('data-zib-ref', String(i));
    const name = (el.getAttribute('aria-label') || el.innerText || el.value ||
                  el.getAttribute('placeholder') || el.getAttribute('name') ||
                  el.getAttribute('title') || el.getAttribute('alt') || '').trim().slice(0, 120);
    out.push({ref: String(i), role: (el.getAttribute('role') || el.tagName).toLowerCase(), name: name,
              href: el.tagName === 'A' ? (el.href || '') : '',
              kind: (el.getAttribute('type') || '').toLowerCase()});
    i++;
  }
  return out;
}"""


class Session:
    """A live, interactive browser page for an errand, used only by the errand loop.

    It is pure mechanism — open, observe, click, fill, read. It does NOT decide what is safe;
    `gate.classify` does, and the loop only ever hands this SAFE actions. Use as a context manager.
    """

    def __init__(self, *, headless: bool = True, timeout_ms: int = ACTION_TIMEOUT_MS) -> None:
        self._headless, self._timeout = headless, timeout_ms
        self._play = self._browser = self._page = None

    def __enter__(self) -> "Session":
        sync_playwright = _import_playwright()
        try:
            self._play = sync_playwright().start()
            self._browser = self._play.chromium.launch(headless=self._headless)
            self._page = self._browser.new_context().new_page()
        except CannotBrowse:
            raise
        except Exception as error:
            self.__exit__(None, None, None)
            raise CannotBrowse("Couldn't start my browser. Figures.") from error
        return self

    def __exit__(self, *exc) -> None:
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
        if self._play is not None:
            try:
                self._play.stop()
            except Exception:
                pass
        self._browser = self._play = self._page = None

    @property
    def url(self) -> str:
        return self._page.url if self._page else ""

    def open(self, url: str) -> None:
        if not is_safe_url(url):
            raise CannotBrowse("That's not a web link I can open.")
        self._page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)

    def elements(self) -> list[Element]:
        raw = self._page.evaluate(_COLLECT_JS)
        return [Element(ref=e["ref"], role=e["role"], name=e["name"], href=e["href"], kind=e["kind"]) for e in raw]

    def read(self) -> str:
        return self._page.evaluate("() => (document.body && document.body.innerText) || ''") or ""

    def click(self, ref: str) -> None:
        self._page.click(f'[data-zib-ref="{ref}"]', timeout=self._timeout)

    def fill(self, ref: str, value: str) -> None:
        self._page.fill(f'[data-zib-ref="{ref}"]', value, timeout=self._timeout)

    def screenshot(self) -> bytes:
        return self._page.screenshot()
