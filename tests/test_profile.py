"""Zib's own saved browser profile. A stand-in Playwright: nothing here opens a real browser."""
import threading
from types import SimpleNamespace

import pytest

from zib import app as app_module
from zib import browser, gate


class FakePage:
    def __init__(self, context):
        self.context, self.waits = context, 0

    def wait_for_timeout(self, ms):
        self.waits += 1
        if self.waits == 2:  # the user closes the window
            self.context.closed()
            raise RuntimeError("target closed")


class FakeContext:
    def __init__(self):
        self.pages, self.was_closed = [], False
        self.pages.append(FakePage(self))

    def on(self, event, call):
        self.closed = call

    def close(self):
        self.was_closed = True


@pytest.fixture
def launched(tmp_path, monkeypatch):
    calls, context = [], FakeContext()

    def launch(folder, **options):
        calls.append((folder, options))
        return context

    play = SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=launch), stop=lambda: None)
    monkeypatch.setattr(browser, "BROWSER_PROFILE", tmp_path / "browser")
    monkeypatch.setattr(browser, "_import_playwright", lambda: lambda: SimpleNamespace(start=lambda: play))
    return SimpleNamespace(calls=calls, context=context, play=play)


def test_hidden_and_visible_errands_share_zibs_own_profile(tmp_path, launched):
    for headless in (True, False):
        with browser.Session(headless=headless):
            pass
    assert [c[0] for c in launched.calls] == [str(tmp_path / "browser")] * 2
    assert {c[1]["channel"] for c in launched.calls} == {"chromium"}  # same program, so sign-ins carry over
    assert launched.context.was_closed


def test_only_one_browser_uses_the_profile_at_a_time(launched):
    with browser.Session():
        with pytest.raises(browser.CannotBrowse, match="already got my browser open"):
            with browser.Session():
                pass
        with pytest.raises(browser.CannotBrowse):
            browser.forget_sign_ins()
    with browser.Session():
        pass  # free again


def test_a_failed_launch_frees_the_profile(launched):
    def broken(*a, **k):
        raise OSError("no browser")

    works, launched.play.chromium.launch_persistent_context = launched.play.chromium.launch_persistent_context, broken
    with pytest.raises(browser.CannotBrowse):
        with browser.Session():
            pass
    launched.play.chromium.launch_persistent_context = works
    with browser.Session():
        pass


def test_waiting_ends_when_the_user_closes_the_window(launched):
    with browser.Session(headless=False) as session:
        waiting = threading.Thread(target=session.wait_until_closed, daemon=True)
        waiting.start()
        waiting.join(5)
        assert not waiting.is_alive()


def test_forgetting_deletes_only_the_profile(tmp_path, launched):
    (tmp_path / "memory.json").write_text("{}")
    with browser.Session():
        (tmp_path / "browser" / "Cookies").write_text("x")
    assert browser.has_sign_ins()
    browser.forget_sign_ins()
    assert not browser.has_sign_ins() and (tmp_path / "memory.json").exists()


@pytest.mark.parametrize("answer, is_kept", [("No", True), ("Yes", False)])
def test_forgetting_asks_first(monkeypatch, launched, answer, is_kept):
    box = app_module.QMessageBox
    monkeypatch.setattr(box, "question", lambda *a: getattr(box.StandardButton, answer))
    with browser.Session():
        pass
    app_module.Zib._forget_sign_ins(SimpleNamespace(face=SimpleNamespace(say=lambda line: None)))
    assert browser.has_sign_ins() is is_kept


def test_the_sign_in_window_is_left_entirely_to_the_user(monkeypatch):
    used = []

    class Hands_off:
        def __enter__(self): return self
        def __exit__(self, *exc): return False
        def __getattr__(self, name): return lambda *a: used.append(name)

    monkeypatch.setattr(app_module.browser, "Session", lambda headless: Hands_off())
    said = []
    app_module.Zib._sign_in_to_sites(SimpleNamespace(bridge=SimpleNamespace(said=SimpleNamespace(emit=said.append))))
    for thread in threading.enumerate():
        if thread.name == "site-sign-in":
            thread.join(5)
    assert used == ["wait_until_closed"] and len(said) == 2


def test_acting_as_the_user_on_a_signed_in_site_is_parked():
    for name in ["Like", "Follow", "Unfollow", "Reply", "Share", "Upvote", "Save changes", "Archive", "Turn off"]:
        assert gate.classify(gate.Action("click", target=name)) == gate.COMMIT, name
    for name in ["Comments", "Followers", "Archived orders", "Save for later", "Next"]:
        assert gate.classify(gate.Action("click", target=name)) == gate.SAFE, name
