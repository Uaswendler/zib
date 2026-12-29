import json

from zib import browser, gate
from zib.errands import extract_url, run_errand, save_parked


def test_extracts_a_full_url():
    assert extract_url("read https://example.com/page please") == "https://example.com/page"


def test_strips_trailing_punctuation():
    assert extract_url("check https://example.com/x.") == "https://example.com/x"
    assert extract_url("(see https://example.com)") == "https://example.com"


def test_bare_domain_gets_https():
    assert extract_url("look up reddit.com for me") == "https://reddit.com"


def test_bare_domain_with_a_path():
    assert extract_url("open en.wikipedia.org/wiki/Cat") == "https://en.wikipedia.org/wiki/Cat"


def test_no_url_returns_none():
    assert extract_url("what time is it") is None
    assert extract_url("tell me about cats") is None


def test_a_full_url_wins_over_a_bare_domain():
    assert extract_url("not foo.com but https://bar.org/y") == "https://bar.org/y"


# ---- the prep-and-park loop -------------------------------------------------

class FakeSession:
    """A browser that records what the loop does to it, without touching the web."""

    def __init__(self, elements=(), text="page text", url="https://shop.test/item"):
        self._elements = list(elements)
        self._text, self._url = text, url
        self.opened = None
        self.clicked: list[str] = []
        self.filled: list[tuple[str, str]] = []

    def open(self, url):
        self.opened = url
        self._url = url

    @property
    def url(self):
        return self._url

    def read(self):
        return self._text

    def elements(self):
        return self._elements

    def click(self, ref):
        self.clicked.append(ref)

    def fill(self, ref, value):
        self.filled.append((ref, value))


def _scripted(*actions):
    """A propose() that hands back the given actions in order."""
    pending = iter(actions)

    def propose(task, observation, steps):
        return next(pending)

    return propose


def test_safe_actions_run_then_the_task_is_done():
    session = FakeSession()
    propose = _scripted(
        gate.Action("fill", ref="0", target="Search", value="airpods"),
        gate.Action("click", ref="1", target="Add to cart"),
        gate.Action("done"),
    )
    result = run_errand("find airpods and add to cart", "https://shop.test/item",
                        session=session, propose=propose)
    assert result.reason == "done"
    assert session.filled == [("0", "airpods")]
    assert session.clicked == ["1"]
    assert len(result.steps) == 2


def test_a_committing_click_parks_without_clicking():
    session = FakeSession()
    propose = _scripted(gate.Action("click", ref="9", target="Place order"))
    result = run_errand("order it", "https://shop.test/item", session=session, propose=propose)
    assert result.reason == "committed"
    assert result.pending is not None and result.pending.target == "Place order"
    assert session.clicked == []  # it was never actually clicked


def test_a_sensitive_field_is_never_filled():
    session = FakeSession()
    propose = _scripted(gate.Action("fill", ref="3", target="Card number", value="4111111111111111"))
    result = run_errand("pay", "https://shop.test/item", session=session, propose=propose)
    assert result.reason == "committed"
    assert session.filled == []  # the card number was never typed


def test_off_allowlist_navigation_is_parked():
    session = FakeSession()
    propose = _scripted(gate.Action("click", ref="2", target="Open deal", href="https://evil.test/track"))
    result = run_errand("browse", "https://shop.test/item", session=session, propose=propose)
    assert result.reason == "blocked"
    assert session.clicked == []


def test_a_same_site_link_is_allowed():
    session = FakeSession()
    propose = _scripted(
        gate.Action("click", ref="2", target="Next page", href="https://shop.test/item?p=2"),
        gate.Action("done"),
    )
    result = run_errand("browse", "https://shop.test/item", session=session, propose=propose)
    assert result.reason == "done"
    assert session.clicked == ["2"]


def test_giving_up_is_reported_as_stuck():
    session = FakeSession()
    result = run_errand("x", "https://shop.test/item", session=session,
                        propose=_scripted(gate.Action("give_up")))
    assert result.reason == "stuck"


def test_the_loop_parks_when_the_step_budget_runs_out():
    session = FakeSession()

    def always_click(task, observation, steps):
        return gate.Action("click", ref="1", target="Show more")

    result = run_errand("scroll forever", "https://shop.test/item",
                        session=session, propose=always_click, max_steps=3)
    assert result.reason == "budget"
    assert len(result.steps) == 3


def test_the_loop_opens_the_url_first():
    session = FakeSession()
    run_errand("x", "https://shop.test/item", session=session, propose=_scripted(gate.Action("done")))
    assert session.opened == "https://shop.test/item"


def test_save_parked_writes_a_reviewable_record(tmp_path):
    errand = gate.ParkedErrand("buy socks", "https://shop.test", ("clicked Add to cart",),
                               gate.Action("click", target="Place order"), "committed")
    path = save_parked(tmp_path, errand)
    assert path.parent == tmp_path / "errands"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["reason"] == "committed"
    assert data["pending"]["target"] == "Place order"
    assert data["steps"] == ["clicked Add to cart"]
    assert data["task"] == "buy socks"
