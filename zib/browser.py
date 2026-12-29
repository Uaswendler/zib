"""Zib's web browser (see docs/specs/browser-errands.md).

`read_page` reads a PUBLIC page in a throwaway browser that is signed in to nothing. `Session` is
for errands: it uses Zib's own saved profile, separate from the user's Chrome, holding only the
sign-ins the user made there by hand. Playwright is imported lazily, so the app runs without it.
"""
import logging
import shutil
import threading
from collections.abc import Callable
from typing import NamedTuple
from urllib.parse import urlparse

from zib.paths import BROWSER_PROFILE

MAX_PAGE_CHARS = 6000  # keep a page comfortably inside the model's context window
NAV_TIMEOUT_MS = 20000
ACTION_TIMEOUT_MS = 10000
SETTLE_MS = 500
BUSY_LINE = "I've already got my browser open. Close that window or let me finish first."
_in_use = threading.Lock()  # two browsers on one profile would corrupt it
log = logging.getLogger(__name__)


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
    hints: str = ""  # the control's other markings (type, autocomplete, id, title...), for the gate
    submits: bool = False  # pressing it submits a form


# Collect visible, interactive elements and tag each with a fresh ref. No side effects; read-only DOM.
_COLLECT_JS = r"""() => {
  const out = [];
  const nodes = document.querySelectorAll('a,button,input,textarea,select,[role=button],[onclick]');
  let i = 0;
  for (const el of nodes) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    el.setAttribute('data-zib-ref', String(i));
    const at = (key) => el.getAttribute(key) || '';
    const type = (el.type || at('type') || '').toLowerCase();
    const isButton = !['TEXTAREA', 'SELECT'].includes(el.tagName) &&
                     (el.tagName !== 'INPUT' || ['submit', 'button', 'image', 'reset'].includes(type));
    const label = Array.from(el.labels || []).map(l => l.innerText).join(' ');
    // A field is named by its label, never by what is typed in it.
    const name = (isButton ? at('aria-label') || el.innerText || el.value || at('title') || at('alt')
                           : at('aria-label') || label || at('placeholder') || at('name') || at('title')
                 ).toString().trim().replace(/\s+/g, ' ').slice(0, 120);
    const hints = (isButton ? [el.innerText, el.value, at('title'), at('alt')]
                            : [type, at('autocomplete'), at('name'), el.id, at('placeholder'), label, at('title')]
                  ).filter(Boolean).join(' ').slice(0, 400);
    out.push({ref: String(i), role: (el.getAttribute('role') || el.tagName).toLowerCase(), name: name,
              href: el.tagName === 'A' ? (el.href || '') : '',
              kind: at('type').toLowerCase(), hints: hints,
              submits: ['submit', 'image'].includes(type) && !!el.form});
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
        self._play = self._context = self._page = None
        self._is_closed = self._has_profile = False

    def __enter__(self) -> "Session":
        sync_playwright = _import_playwright()
        if not _in_use.acquire(blocking=False):
            raise CannotBrowse(BUSY_LINE)
        self._has_profile = True
        try:
            BROWSER_PROFILE.mkdir(parents=True, exist_ok=True)
            self._play = sync_playwright().start()
            # The full browser even when hidden, so it can read the sign-ins made in the visible one.
            self._context = self._play.chromium.launch_persistent_context(
                str(BROWSER_PROFILE), channel="chromium", headless=self._headless)
            self._context.on("close", self._note_closed)
            self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        except Exception as error:
            log.exception("could not start the browser")
            self.__exit__(None, None, None)
            raise CannotBrowse("Couldn't start my browser. Figures.") from error
        return self

    def __exit__(self, *exc) -> None:
        try:
            for close in (self._context and self._context.close, self._play and self._play.stop):
                try:
                    if close:
                        close()
                except Exception:  # usually the user closed the window first
                    log.debug("the browser was already closed", exc_info=True)
        finally:
            self._context = self._play = self._page = None
            if self._has_profile:
                self._has_profile = False
                _in_use.release()

    def _note_closed(self, *_) -> None:
        self._is_closed = True

    @property
    def url(self) -> str:
        return self._page.url if self._page else ""

    def open(self, url: str) -> None:
        if not is_safe_url(url):
            raise CannotBrowse("That's not a web link I can open.")
        self._page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)

    def elements(self) -> list[Element]:
        raw = self._page.evaluate(_COLLECT_JS)
        return [Element(**e) for e in raw]

    def read(self) -> str:
        return self._page.evaluate("() => (document.body && document.body.innerText) || ''") or ""

    def click(self, ref: str) -> None:
        self._page.click(f'[data-zib-ref="{ref}"]', timeout=self._timeout)
        try:  # let any page load it caused get going, so the next look isn't at a half-gone page
            self._page.wait_for_timeout(SETTLE_MS)
            self._page.wait_for_load_state("domcontentloaded", timeout=self._timeout)
        except Exception:
            log.info("the page did not settle after a click", exc_info=True)

    def fill(self, ref: str, value: str) -> None:
        self._page.fill(f'[data-zib-ref="{ref}"]', value, timeout=self._timeout)

    def screenshot(self) -> bytes:
        return self._page.screenshot()

    def wait_until_closed(self, poll_ms: int = 500) -> None:
        """Block until the human closes the window. Waits through Playwright, because a plain sleep
        would stop it from ever hearing that the window closed."""
        while not self._is_closed and self._context.pages:
            try:
                self._context.pages[0].wait_for_timeout(poll_ms)
            except Exception:  # that tab closed mid-wait; the loop checks whether any are left
                log.debug("a tab closed while waiting", exc_info=True)


def has_sign_ins() -> bool:
    return BROWSER_PROFILE.is_dir()


def forget_sign_ins() -> None:
    """Delete Zib's browser profile, signing him out of everything on this PC."""
    if not _in_use.acquire(blocking=False):
        raise CannotBrowse(BUSY_LINE)
    try:
        if BROWSER_PROFILE.is_dir():
            shutil.rmtree(BROWSER_PROFILE)
    except OSError as error:
        log.exception("could not delete the browser profile")
        raise CannotBrowse("I couldn't delete all my sign-ins. Close my browser and try again.") from error
    finally:
        _in_use.release()
