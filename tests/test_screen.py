import base64
import sys
import types

import numpy as np
import pytest

from zib.screen import CannotSeeScreen, Screen


class FakeGrabber:
    def __init__(self, monitors, shot):
        self.monitors, self._shot, self.grabbed = monitors, shot, None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def grab(self, target):
        self.grabbed = target
        return self._shot


def _fake_cv2():
    captured = {}

    def imencode(ext, frame, params):
        captured["shape"] = frame.shape
        return True, np.frombuffer(b"SCREENJPEG", np.uint8)

    module = types.SimpleNamespace(
        COLOR_BGRA2BGR=1, INTER_AREA=3, IMWRITE_JPEG_QUALITY=1,
        cvtColor=lambda frame, code: frame[:, :, :3],
        resize=lambda frame, size, interpolation: np.zeros((size[1], size[0], 3), np.uint8),
        imencode=imencode)
    return module, captured


def install(monkeypatch, grabber):
    module, captured = _fake_cv2()
    monkeypatch.setitem(sys.modules, "mss", types.SimpleNamespace(mss=lambda: grabber))
    monkeypatch.setitem(sys.modules, "cv2", module)
    return captured


def test_the_screen_stays_unseen_until_screen_sight_is_switched_on(monkeypatch):
    grabber = FakeGrabber([{"all": 1}, {"primary": 1}], np.zeros((1080, 1920, 4), np.uint8))
    install(monkeypatch, grabber)
    with pytest.raises(CannotSeeScreen):
        Screen().grab()
    assert grabber.grabbed is None  # nothing was ever captured


def test_a_grab_returns_base64_shrunk_from_the_primary_monitor(monkeypatch):
    grabber = FakeGrabber([{"all": 1}, {"primary": 1}], np.full((1080, 1920, 4), 40, np.uint8))
    captured = install(monkeypatch, grabber)
    screen = Screen()
    screen.is_on = True
    data = screen.grab()
    assert base64.b64decode(data) == b"SCREENJPEG"
    assert max(captured["shape"][:2]) == 1024          # shrunk before the model sees it
    assert grabber.grabbed == {"primary": 1}           # the primary monitor, not the joined virtual one


def test_a_single_monitor_is_still_captured(monkeypatch):
    grabber = FakeGrabber([{"all": 1}], np.full((600, 800, 4), 10, np.uint8))  # only the joined [0] entry
    install(monkeypatch, grabber)
    screen = Screen()
    screen.is_on = True
    assert screen.grab()                                # no IndexError
    assert grabber.grabbed == {"all": 1}
