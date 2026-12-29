"""The SAFE/COMMIT safety gate for browser errands — the heart of the feature.

Every action Zib's errand loop wants to take is classified HERE before it runs. SAFE actions
(navigate within the allowed site, read, search, filter, add-to-cart, type into a non-sensitive
field) run on their own. COMMIT actions (buy, pay, checkout, submit, send, log in, enter a
credential, delete, accept terms, subscribe, book, off-site navigation) are NEVER executed
autonomously — the loop stops and parks them for a human to approve.

The model only ever *proposes*; this module decides the tier, and the control's real name comes
from the page, not from the model. When unsure, an action is COMMIT. See
docs/specs/browser-errands.md.
"""
import re
from dataclasses import dataclass

SAFE = "safe"
COMMIT = "commit"


@dataclass(frozen=True)
class Action:
    kind: str           # "click", "fill", "done" (task finished) or "give_up" (stuck)
    ref: str = ""       # which page element, from the current snapshot
    target: str = ""    # the control's real visible name/label — what the gate classifies and logs
    value: str = ""     # for "fill": the text to type
    href: str = ""      # for "click" on a link: where it leads, for the domain allowlist
    hints: str = ""     # everything else the page says about the control: type, autocomplete, id, title
    submits: bool = False  # pressing it submits a form


@dataclass(frozen=True)
class ParkedErrand:
    task: str
    url: str
    steps: tuple[str, ...] = ()
    pending: Action | None = None   # the one COMMIT action waiting for a human, if any
    reason: str = "done"            # done | committed | budget | blocked | stuck
    actions: tuple[Action, ...] = ()  # the SAFE steps actually run, so Phase 3 can replay them
    id: str = ""                      # the parked file's id, set when loaded back


# Controls that commit something — money, account state, or sending data. Never clicked alone.
_COMMIT_CLICK = re.compile(
    r"\b(buy|purchase|pay|payment|check ?out|place (\w+ )?order|(pre|re) ?order|order (now|pickup|delivery|online)|"
    r"(complete|finish|finali[sz]e) (\w+ )?(order|purchase|checkout|booking|payment|reservation)|"
    r"submit|send|post|publish|confirm|bid|book|reserve|rsvp|redeem|"
    r"sign ?in|log ?in|sign ?up|register|enroll|join|create (an |my |your )?account|"
    r"continue with (google|apple|facebook|microsoft|email)|"
    r"agree|accept|consent|subscribe|start (\w+ )?trial|upgrade|donate|"
    r"unsubscribe|opt ?out|delete|deactivate|(remove|close|cancel) (\w+ )?(account|order|subscription|membership)|"
    r"transfer|withdraw|apply now|save (card|payment|changes|settings|address)|"
    # Things that act as the user on a site Zib is signed in to.
    r"(un)?(like|follow|block|friend)|reply|comment|share|invite|report|connect|(up|down)?vote|"
    r"archive|trash|renew|activate|enable|disable|turn (on|off)|claim|request)\b|^\W*order\W*$", re.I)

# A form's submit button is a commit unless its name is plainly one of these.
_SAFE_SUBMIT = re.compile(
    r"^\W*(search|find|filter|apply filters?|sort|update (cart|bag|basket|quantity)|"
    r"add (.{0,40} )?to (my |your |the )?(cart|bag|basket|trolley))\b", re.I)

# What marks a field Zib must never type into — credentials and financial / identity data.
_SENSITIVE_FIELD = re.compile(
    r"passw(or)?d|passcode|pass ?phrase|cvv|cvc|"
    r"\b(pass|pwd|pw|pin|otp|one ?time|2fa|mfa|verification code|security code|csc|"
    r"card ?(number|num|no|holder)|(credit|debit) ?card|cc|cc ?(num|number|name|exp|csc)|expiry|expiration|"
    r"ssn|social security|tax id|passport|licen[cs]e number|routing|account ?(number|num|no)|iban|sort code)\b", re.I)
_WORD_BREAK = re.compile(r"[\s_\-]+|(?<=[a-z])(?=[A-Z])")


def _words(text: str) -> str:
    """Split identifiers like cc-number, user_pw and cardNumber into words the patterns can see."""
    return _WORD_BREAK.sub(" ", text or "").strip()


def is_sensitive_field(label: str) -> bool:
    """True for a field that holds a credential, card, or identity number — never to be typed."""
    return bool(_SENSITIVE_FIELD.search(_words(label)))


def classify(action: Action) -> str:
    """SAFE to run autonomously, or COMMIT (stop and park). Unknown or unnamed → COMMIT (fail safe)."""
    if action.kind in ("done", "give_up"):
        return SAFE  # control flow only; touches nothing on the page
    name = _words(action.target)
    if action.kind not in ("click", "fill") or not name:
        return COMMIT  # unknown action, or can't tell what the control is
    if action.kind == "fill":
        return COMMIT if is_sensitive_field(f"{name} {action.hints}") else SAFE
    if _COMMIT_CLICK.search(name) or _COMMIT_CLICK.search(_words(action.hints)):
        return COMMIT
    if action.submits and not _SAFE_SUBMIT.search(name):
        return COMMIT
    return SAFE
