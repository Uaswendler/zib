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


@dataclass(frozen=True)
class ParkedErrand:
    task: str
    url: str
    steps: tuple[str, ...] = ()
    pending: Action | None = None   # the one COMMIT action waiting for a human, if any
    reason: str = "done"            # done | committed | budget | blocked | stuck


# Controls that commit something — money, account state, or sending data. Never clicked alone.
_COMMIT_CLICK = re.compile(
    r"\b(buy|purchase|pay|pay now|payment|checkout|check ?out|place (the )?order|order now|"
    r"complete (the )?(order|purchase|checkout)|proceed to (checkout|payment)|continue to (checkout|payment)|"
    r"submit|send|post|publish|confirm|place (a )?bid|\bbid\b|book( now)?|reserve|"
    r"sign ?in|log ?in|sign ?up|register|create account|continue with (google|apple|facebook|microsoft|email)|"
    r"agree|i agree|accept|i accept|consent|subscribe|start (free )?trial|upgrade|donate|"
    r"unsubscribe|opt ?out|delete|remove account|close account|transfer|withdraw|apply now|"
    r"add payment|save card|save payment)\b", re.I)

# Field labels Zib must never type into — credentials and financial / identity data.
_SENSITIVE_FIELD = re.compile(
    r"\b(password|passcode|pass ?phrase|\bpin\b|otp|one.?time|2fa|mfa|verification code|security code|"
    r"card number|credit card|debit card|cardholder|\bcvv\b|\bcvc\b|\bcsc\b|expiry|expiration|"
    r"ssn|social security|tax id|passport|licen[cs]e number|routing|account number|iban|sort code)\b", re.I)


def is_sensitive_field(label: str) -> bool:
    """True for a field that holds a credential, card, or identity number — never to be typed."""
    return bool(_SENSITIVE_FIELD.search(label or ""))


def classify(action: Action) -> str:
    """SAFE to run autonomously, or COMMIT (stop and park). Unknown or unnamed → COMMIT (fail safe)."""
    if action.kind in ("done", "give_up"):
        return SAFE  # control flow only; touches nothing on the page
    if action.kind == "fill":
        return COMMIT if is_sensitive_field(action.target) else SAFE
    if action.kind == "click":
        name = (action.target or "").strip()
        if not name:
            return COMMIT  # can't tell what the control does → don't click it
        return COMMIT if _COMMIT_CLICK.search(name) else SAFE
    return COMMIT  # unknown action kind
