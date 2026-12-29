"""Web errands: the task layer over the browser driver.

`extract_url` (Phase 1) pulls a web address out of what the user said. `run_errand` (Phase 2)
is the see->think->act loop: it observes the page, asks the model for ONE next action, runs it
through the SAFE/COMMIT gate, and PARKS the moment anything would commit — it never buys, pays,
submits, sends, or logs in on its own. See docs/specs/browser-errands.md.
"""
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from zib import browser, gate

MAX_STEPS = 12          # how many actions the loop may take before it parks as "ran out"
OBSERVE_CHARS = 2000    # how much page text the model sees each step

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


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _describe(action: gate.Action) -> str:
    """A short, human line for the step log / parked record."""
    if action.kind == "fill":
        return f'typed "{action.value}" into "{action.target}"'
    if action.kind == "click":
        return f'clicked "{action.target}"'
    return action.kind


def run_errand(task: str, url: str, *, session, propose: Callable[[str, dict, tuple[str, ...]], gate.Action],
               classify: Callable[[gate.Action], str] = gate.classify,
               allowed_hosts: set[str] | None = None, max_steps: int = MAX_STEPS) -> gate.ParkedErrand:
    """Drive `session` toward `task`, one gated action at a time. Never runs a COMMIT action.

    `propose` (the model) only suggests; `classify` (the gate) decides. `session` and `propose`
    are injected so tests use fakes — no live browser or model in the test suite.
    """
    allowed = allowed_hosts or {_host(url)}
    steps: list[str] = []
    session.open(url)
    for _ in range(max_steps):
        observation = {
            "url": session.url,
            "text": browser.tidy_page(session.read(), OBSERVE_CHARS),
            "elements": [e._asdict() for e in session.elements()],
        }
        action = propose(task, observation, tuple(steps))
        if action.kind == "done":
            return gate.ParkedErrand(task, url, tuple(steps), None, "done")
        if action.kind == "give_up":
            return gate.ParkedErrand(task, url, tuple(steps), None, "stuck")
        if classify(action) == gate.COMMIT:
            return gate.ParkedErrand(task, url, tuple(steps), action, "committed")
        if action.kind == "click" and action.href and _host(action.href) and _host(action.href) not in allowed:
            return gate.ParkedErrand(task, url, tuple(steps), action, "blocked")  # off-allowlist navigation
        try:
            if action.kind == "click":
                session.click(action.ref)
            elif action.kind == "fill":
                session.fill(action.ref, action.value)
            else:
                return gate.ParkedErrand(task, url, tuple(steps), None, "stuck")  # unknown action kind
        except Exception:
            return gate.ParkedErrand(task, url, tuple(steps), None, "stuck")
        steps.append(_describe(action))
    return gate.ParkedErrand(task, url, tuple(steps), None, "budget")


def _as_dict(errand: gate.ParkedErrand) -> dict:
    pending = errand.pending
    return {"task": errand.task, "url": errand.url, "steps": list(errand.steps), "reason": errand.reason,
            "pending": None if pending is None else
            {"kind": pending.kind, "target": pending.target, "value": pending.value, "href": pending.href}}


def save_parked(home: Path, errand: gate.ParkedErrand) -> Path:
    """Persist a parked errand under <home>/errands/ for the review surface (Phase 3)."""
    folder = home / "errands"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{int(time.time() * 1000)}.json"
    path.write_text(json.dumps(_as_dict(errand), ensure_ascii=False, indent=2), encoding="utf-8")
    return path
