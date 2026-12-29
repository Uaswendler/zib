"""The review window and what happens when a parked errand is approved."""
import os
import threading
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from zib import app as app_module
from zib import errands, gate
from zib.browser import Element


class Window:
    """A shop page with one button to press."""
    url = "https://shop.test/"

    def __init__(self, breaks=False):
        self.breaks, self.pressed = breaks, 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def open(self, url): ...
    def wait_until_closed(self): ...

    def elements(self):
        return [Element("0", "button", "Place order")]

    def click(self, ref):
        self.pressed += 1
        if self.breaks:
            raise TimeoutError("lost the page")


@pytest.fixture
def parked(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "HOME", tmp_path)
    errands.save_parked(tmp_path, gate.ParkedErrand(
        "socks", "https://shop.test/", (), gate.Action("click", "0", "Place order"), "committed"))
    return errands.load_parked(tmp_path)[0]


def finish(monkeypatch, parked, window, commit):
    said = []
    monkeypatch.setattr(app_module.browser, "Session", lambda **_: window)
    zib = SimpleNamespace(bridge=SimpleNamespace(said=SimpleNamespace(emit=said.append)))
    app_module.Zib._finish_errand(zib, parked, commit)
    for thread in threading.enumerate():
        if thread.name == "errand-finish":
            thread.join(5)
    return said


def test_one_approval_presses_once(tmp_path, monkeypatch, parked):
    window = Window()
    finish(monkeypatch, parked, window, True)
    finish(monkeypatch, parked, window, True)
    assert window.pressed == 1
    assert errands.load_parked(tmp_path) == []


def test_a_press_that_goes_wrong_cannot_be_approved_again(tmp_path, monkeypatch, parked):
    said = finish(monkeypatch, parked, Window(breaks=True), True)
    assert "Check the site" in said[-1]
    assert errands.load_parked(tmp_path) == []


def test_handing_over_presses_nothing(monkeypatch, parked):
    window = Window()
    finish(monkeypatch, parked, window, False)
    assert window.pressed == 0


def test_approve_is_off_when_the_last_step_is_typing():
    qt = QApplication.instance() or QApplication([])
    typing = gate.ParkedErrand("log in", "https://shop.test", (), gate.Action("fill", target="Password"), "committed", id="1")
    press = gate.ParkedErrand("socks", "https://shop.test", (), gate.Action("click", target="Buy"), "committed", id="2")
    dialog = app_module.ParkedErrandsDialog([typing, press], lambda *a: None, lambda i: None)
    assert qt and not dialog._approve.isEnabled()
    dialog._discard()
    assert dialog._selected().id == "2" and dialog._approve.isEnabled()
