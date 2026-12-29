import json

import pytest

from zib import gate
from zib.browser import CannotBrowse, Element
from zib.errands import discard_parked, extract_url, load_parked, run_errand, save_parked, stage_errand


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

SHOP = [
    Element("0", "input", "Search"),
    Element("1", "button", "Add to cart"),
    Element("2", "a", "Open deal", "https://evil.test/track"),
    Element("3", "input", "Card number"),
    Element("4", "a", "Next page", "https://shop.test/item?p=2"),
    Element("9", "button", "Place order"),
]


class FakeSession:
    """A browser that records what the loop does to it, without touching the web."""

    def __init__(self, elements=None, text="page text", url="https://shop.test/item"):
        self._elements = SHOP if elements is None else list(elements)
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
        gate.Action("click", ref="4", target="Next page", href="https://shop.test/item?p=2"),
        gate.Action("done"),
    )
    result = run_errand("browse", "https://shop.test/item", session=session, propose=propose)
    assert result.reason == "done"
    assert session.clicked == ["4"]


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


def test_run_errand_records_the_safe_steps_for_replay():
    session = FakeSession()
    propose = _scripted(
        gate.Action("fill", ref="0", target="Search", value="airpods"),
        gate.Action("click", ref="1", target="Add to cart"),
        gate.Action("click", ref="9", target="Place order"),  # parks here
    )
    result = run_errand("x", "https://shop.test/item", session=session, propose=propose)
    assert result.reason == "committed"
    assert [a.target for a in result.actions] == ["Search", "Add to cart"]  # only the SAFE ones
    assert result.pending.target == "Place order"


# ---- the parked store (review surface) --------------------------------------

def test_load_parked_round_trips_actions_and_pending(tmp_path):
    errand = gate.ParkedErrand(
        "buy airpods", "https://shop.com", ("typed airpods", "clicked Add to cart"),
        gate.Action("click", target="Place order"), "committed",
        (gate.Action("fill", target="Search", value="airpods"), gate.Action("click", target="Add to cart")))
    save_parked(tmp_path, errand)
    loaded = load_parked(tmp_path)
    assert len(loaded) == 1
    got = loaded[0]
    assert got.task == "buy airpods"
    assert got.pending.target == "Place order"
    assert [a.target for a in got.actions] == ["Search", "Add to cart"]
    assert got.actions[0].value == "airpods"
    assert got.id  # carries the file id for the UI to act on


def test_load_parked_is_empty_when_nothing_is_parked(tmp_path):
    assert load_parked(tmp_path) == []


def test_discard_parked_removes_one_record(tmp_path):
    save_parked(tmp_path, gate.ParkedErrand("a", "https://shop.com", (), gate.Action("click", target="Buy"), "committed"))
    errand_id = load_parked(tmp_path)[0].id
    assert discard_parked(tmp_path, errand_id) is True
    assert load_parked(tmp_path) == []


def test_discard_parked_refuses_path_tricks(tmp_path):
    assert discard_parked(tmp_path, "../secret") is False
    assert discard_parked(tmp_path, "..\\secret") is False
    assert discard_parked(tmp_path, "") is False


# ---- staging a parked errand for a human to finish --------------------------

def _staged_session():
    return FakeSession(elements=[
        Element(ref="0", role="input", name="Search"),
        Element(ref="1", role="button", name="Add to cart"),
        Element(ref="9", role="button", name="Place order"),
    ])


def _parked_for_staging():
    return gate.ParkedErrand(
        "buy airpods", "https://shop.com", ("typed airpods", "clicked Add to cart"),
        gate.Action("click", target="Place order"), "committed",
        (gate.Action("fill", target="Search", value="airpods"), gate.Action("click", target="Add to cart")))


def test_staging_replays_the_safe_steps_and_stops_before_commit():
    session = _staged_session()
    stage_errand(_parked_for_staging(), session=session, finish=False)
    assert session.opened == "https://shop.com"
    assert session.filled == [("0", "airpods")]
    assert session.clicked == ["1"]  # Add to cart only — Place order was NOT clicked


def test_finishing_also_clicks_the_one_approved_commit():
    session = _staged_session()
    stage_errand(_parked_for_staging(), session=session, finish=True)
    assert session.clicked == ["1", "9"]  # Add to cart, then the approved Place order


def test_staging_raises_cleanly_when_a_control_is_gone():
    session = FakeSession(elements=[Element(ref="0", role="input", name="Search")])  # no Add to cart
    with pytest.raises(CannotBrowse):
        stage_errand(_parked_for_staging(), session=session, finish=False)


def test_approving_never_settles_for_a_similar_button():
    session = FakeSession(elements=[*SHOP[:2], Element("9", "button", "Place order and subscribe")])
    with pytest.raises(CannotBrowse):
        stage_errand(_parked_for_staging(), session=session, finish=True)
    assert session.clicked == ["1"]


def test_approving_refuses_when_two_buttons_share_the_name():
    session = FakeSession(elements=[*SHOP, Element("10", "button", "Place order")])
    with pytest.raises(CannotBrowse):
        stage_errand(_parked_for_staging(), session=session, finish=True)
    assert "9" not in session.clicked and "10" not in session.clicked


def test_a_recorded_step_that_now_commits_is_not_replayed():
    session = FakeSession(elements=[SHOP[0], Element("1", "button", "Add to cart", hints="Buy it now"), SHOP[-1]])
    with pytest.raises(CannotBrowse):
        stage_errand(_parked_for_staging(), session=session)
    assert session.clicked == []


def test_nothing_is_pressed_when_the_approval_was_already_used():
    def used():
        raise CannotBrowse("already dealt with")

    session = FakeSession()
    with pytest.raises(CannotBrowse):
        stage_errand(_parked_for_staging(), session=session, finish=True, on_commit=used)
    assert session.clicked == ["1"]


def test_approving_never_types_into_a_private_field():
    parked = gate.ParkedErrand("log in", "https://shop.test", (), gate.Action("fill", "3", "Card number"), "committed")
    session = FakeSession()
    with pytest.raises(CannotBrowse):
        stage_errand(parked, session=session, finish=True)
    assert session.filled == []


def test_the_gate_judges_the_live_control_not_the_models_claim():
    session = FakeSession()
    result = run_errand("x", "https://shop.test", session=session,
                        propose=_scripted(gate.Action("click", ref="9", target="Search")))
    assert result.reason == "committed" and result.pending.target == "Place order"
    assert session.clicked == []


def test_a_parked_private_value_is_not_kept():
    result = run_errand("x", "https://shop.test", session=FakeSession(),
                        propose=_scripted(gate.Action("fill", ref="3", value="4111")))
    assert result.pending.value == ""


def test_landing_on_another_site_stops_the_errand():
    session = FakeSession()
    session.open = lambda url: setattr(session, "_url", "https://evil.test/")
    result = run_errand("x", "https://shop.test", session=session, propose=_scripted())
    assert result.reason == "blocked"


def test_a_subdomain_counts_as_the_same_site():
    session = FakeSession()
    session.open = lambda url: setattr(session, "_url", "https://www.shop.test/")
    result = run_errand("x", "https://shop.test", session=session, propose=_scripted(gate.Action("done")))
    assert result.reason == "done"
