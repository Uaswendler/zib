import base64
import sys
import types

import numpy as np
import pytest

from zib.eyes import CannotSee, Eyes


class FakeCamera:
    def __init__(self, frames, opened=True):
        self._frames, self._opened, self.released = list(frames), opened, False

    def isOpened(self):
        return self._opened

    def read(self):
        if self._frames:
            return True, self._frames.pop(0)
        return False, None

    def release(self):
        self.released = True


def fake_cv2(camera):
    captured = {}

    def imencode(ext, frame, params):
        captured["shape"] = frame.shape
        return True, np.frombuffer(b"JPEGBYTES", np.uint8)

    module = types.SimpleNamespace(
        CAP_DSHOW=700, INTER_AREA=3, IMWRITE_JPEG_QUALITY=1,
        VideoCapture=lambda index, backend: camera,
        resize=lambda frame, size, interpolation: np.zeros((size[1], size[0], 3), np.uint8),
        imencode=imencode)
    return module, captured


def install(monkeypatch, camera):
    module, captured = fake_cv2(camera)
    monkeypatch.setitem(sys.modules, "cv2", module)
    return captured


def test_camera_stays_shut_until_sight_is_switched_on(monkeypatch):
    camera = FakeCamera([np.zeros((480, 640, 3), np.uint8)])
    install(monkeypatch, camera)
    with pytest.raises(CannotSee):
        Eyes().look()
    assert not camera.released  # it was never even opened


def test_a_look_returns_base64_and_always_closes_the_camera(monkeypatch):
    camera = FakeCamera([np.full((480, 640, 3), 50, np.uint8)] * 6)
    captured = install(monkeypatch, camera)
    eyes = Eyes()
    eyes.is_on = True
    data = eyes.look()
    assert base64.b64decode(data) == b"JPEGBYTES"
    assert camera.released
    assert max(captured["shape"][:2]) == 512  # shrunk before the model sees it


def test_a_covered_or_dead_camera_is_reported_not_crashed(monkeypatch):
    install(monkeypatch, FakeCamera([], opened=True))
    eyes = Eyes()
    eyes.is_on = True
    with pytest.raises(CannotSee):
        eyes.look()


def test_a_camera_in_use_is_reported(monkeypatch):
    camera = FakeCamera([], opened=False)
    install(monkeypatch, camera)
    eyes = Eyes()
    eyes.is_on = True
    with pytest.raises(CannotSee):
        eyes.look()
    assert camera.released
