"""Web errands: the task layer over the browser driver.

`extract_url` (Phase 1) pulls a web address out of what the user said. `run_errand` (Phase 2)
is the see->think->act loop: it observes the page, asks the model for ONE next action, runs it
through the SAFE/COMMIT gate, and PARKS the moment anything would commit — it never buys, pays,
submits, sends, or logs in on its own. See docs/specs/browser-errands.md.
"""
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlparse

from zib import browser, clean, gate

MAX_STEPS = 12          # how many actions the loop may take before it parks as "ran out"
OBSERVE_CHARS = 2000    # how much page text the model sees each step
log = logging.getLogger(__name__)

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


def _is_on_site(url: str, allowed: set[str]) -> bool:
    """True when `url` is on an allowed host or a subdomain of one (www. is ignored)."""
    host = _host(url)
    sites = {site.removeprefix("www.") for site in allowed}
    return any(host == site or host.endswith("." + site) for site in sites if site)


def _bind(action: gate.Action, elements) -> gate.Action | None:
    """The action with every fact the gate judges taken from the live control, never from the model."""
    live = next((e for e in elements if e.ref == action.ref), None)
    if live is None:
        return None
    return replace(action, target=live.name, href=live.href, hints=live.hints, submits=live.submits)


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
    done: list[gate.Action] = []  # the SAFE actions actually run, kept for replay in Phase 3

    def park(pending: gate.Action | None, reason: str) -> gate.ParkedErrand:
        return gate.ParkedErrand(task, url, tuple(steps), pending, reason, tuple(done))

    session.open(url)
    for _ in range(max_steps):
        if not _is_on_site(session.url, allowed):
            return park(None, "blocked")  # a redirect or a click took us off the site
        elements = session.elements()
        observation = {
            "url": session.url,
            "text": browser.tidy_page(session.read(), OBSERVE_CHARS),
            "elements": [e._asdict() for e in elements],
        }
        action = propose(task, observation, tuple(steps))
        if action.kind == "done":
            return park(None, "done")
        if action.kind == "give_up":
            return park(None, "stuck")
        action = _bind(action, elements) if action.kind in ("click", "fill") else None
        if action is None:
            return park(None, "stuck")  # an unknown action, or a control that isn't there
        if classify(action) == gate.COMMIT:
            return park(replace(action, value=""), "committed")  # never keep what it wanted to type
        if action.kind == "click" and _host(action.href) and not _is_on_site(action.href, allowed):
            return park(action, "blocked")  # off-allowlist navigation
        try:
            if action.kind == "click":
                session.click(action.ref)
            else:
                session.fill(action.ref, action.value)
        except Exception:
            log.exception("could not %s", _describe(action))
            return park(None, "stuck")
        steps.append(_describe(action))
        done.append(action)
    return park(None, "budget")


def _action_dict(action: gate.Action) -> dict:
    return {"kind": action.kind, "ref": action.ref, "target": action.target,
            "value": action.value, "href": action.href}


def _action_from(data: dict) -> gate.Action:
    return gate.Action(kind=data.get("kind", ""), ref=data.get("ref", ""), target=data.get("target", ""),
                       value=data.get("value", ""), href=data.get("href", ""))


def _as_dict(errand: gate.ParkedErrand) -> dict:
    return {"task": errand.task, "url": errand.url, "steps": list(errand.steps), "reason": errand.reason,
            "pending": None if errand.pending is None else _action_dict(errand.pending),
            "actions": [_action_dict(a) for a in errand.actions]}


def _from_dict(data: dict, errand_id: str) -> gate.ParkedErrand:
    pending = data.get("pending")
    return gate.ParkedErrand(
        data.get("task", ""), data.get("url", ""), tuple(data.get("steps", ())),
        _action_from(pending) if pending else None, data.get("reason", "done"),
        tuple(_action_from(a) for a in data.get("actions", ())), errand_id)


def save_parked(home: Path, errand: gate.ParkedErrand) -> Path:
    """Persist a parked errand under <home>/errands/ for the review surface."""
    folder = home / "errands"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{int(time.time() * 1000)}.json"
    path.write_text(json.dumps(_as_dict(errand), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_parked(home: Path) -> list[gate.ParkedErrand]:
    """Every parked errand waiting for a human, oldest first. Each carries its id."""
    folder = home / "errands"
    if not folder.is_dir():
        return []
    out: list[gate.ParkedErrand] = []
    for path in sorted(folder.glob("*.json")):
        try:
            out.append(_from_dict(json.loads(path.read_text(encoding="utf-8")), path.stem))
        except (ValueError, OSError):
            log.warning("skipped an unreadable parked errand: %s", path.name)
    return out


def discard_parked(home: Path, errand_id: str) -> bool:
    """Delete one parked errand by id. Refuses anything that isn't a plain id (no path tricks)."""
    if not errand_id or "/" in errand_id or "\\" in errand_id or "." in errand_id:
        return False
    try:
        (home / "errands" / f"{errand_id}.json").unlink()
        return True
    except OSError:
        return False


def _find_live(session, action: gate.Action, *, must_be_only: bool) -> gate.Action:
    """The recorded control as it is on the page NOW, matched by its exact name."""
    named = [e for e in session.elements() if e.name.strip().lower() == action.target.strip().lower()]
    if len(named) > 1 and not must_be_only:
        named = [e for e in named if e.ref == action.ref]  # same name AND same place as last time
    if len(named) != 1:
        raise browser.CannotBrowse(f'I can\'t tell which button is "{action.target}" anymore. The page changed. '
                                   "Do this one yourself.")
    return _bind(replace(action, ref=named[0].ref), named)


def stage_errand(parked: gate.ParkedErrand, *, session, finish: bool = False,
                 on_commit: Callable[[], None] = lambda: None) -> None:
    """Reopen the page and redo the recorded SAFE steps, so a human can finish.

    When `finish`, also press the ONE button the user approved. `on_commit` runs just before that
    press; if it raises, nothing is pressed. Every control goes back through the gate as it is now.
    """
    if finish and (parked.pending is None or parked.pending.kind != "click"):
        raise browser.CannotBrowse("That one needs you to type something private. Finish it yourself.")
    allowed = {_host(parked.url)}

    def stay_on_site(url: str) -> None:
        if not _is_on_site(url, allowed):
            raise browser.CannotBrowse("It sent me off to some other site, so I stopped.")

    session.open(parked.url)
    for recorded in parked.actions:
        stay_on_site(session.url)
        live = _find_live(session, recorded, must_be_only=False)
        if gate.classify(live) == gate.COMMIT:
            raise browser.CannotBrowse(f'"{live.target}" does something else now, so I stopped.')
        if live.kind == "fill":
            session.fill(live.ref, live.value)
        else:
            stay_on_site(live.href or session.url)
            session.click(live.ref)
    stay_on_site(session.url)
    if finish:
        live = _find_live(session, parked.pending, must_be_only=True)
        stay_on_site(live.href or session.url)
        on_commit()
        session.click(live.ref)


def parked_line(errand: gate.ParkedErrand) -> str:
    """How Zib reports a prep-and-park errand out loud — blunt, and honest about what he did NOT do."""
    count = len(errand.steps)
    steps = f"{count} step{'s' if count != 1 else ''}"
    if errand.reason == "committed":
        target = errand.pending.target if errand.pending else "the final button"
        if errand.pending and errand.pending.kind == "fill":
            return (f"I got as far as '{target or 'a blank field'}' and stopped. " + clean.tidy("I don't type private shit. ") +
                    f"{steps} done, parked for you to finish.")
        return (f"Okay, I set it all up and stopped dead at '{target}' — that's the part that actually commits. "
                f"{steps} done, parked for you. Click that one yourself; I'm not pulling that trigger alone.")
    if errand.reason == "blocked":
        return "It tried to shove me off to some other site, so I stopped. Not walking into that blind."
    if errand.reason == "budget":
        return clean.tidy(f"I worked at it {steps} and ran out of patience before finishing. Wasn't going to just start clicking shit.")
    if errand.reason == "stuck":
        return "Got stuck on that page and couldn't make it work. Figures."
    return (f"Did what I could without buying or sending anything — {steps}, all set up."
            if count else "Nothing on that page needed doing, genius.")
