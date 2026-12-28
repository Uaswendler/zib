"""Zib's screen-sight: one screenshot, on demand, kept in memory and never saved.

Like the camera, screen-sight stays off until the user switches it on, and even
then it grabs a single frame only at the moment of a look. The frame goes only to
the local model, so what is on the screen never leaves the PC.
"""
import base64
import logging
import threading

MAX_SIDE = 1024         # larger than the camera so on-screen text stays legible, but small enough to stay quick
JPEG_QUALITY = 80
log = logging.getLogger(__name__)


class CannotSeeScreen(Exception):
    """Holds a line Zib can say about why he couldn't look at the screen."""


class Screen:
    def __init__(self) -> None:
        self.is_on = False  # the user's switch; nothing captures the screen while this is False
        self._lock = threading.Lock()

    def grab(self) -> str:
        """Take one screenshot of the main monitor. Returns a JPEG as base64."""
        if not self.is_on:
            raise CannotSeeScreen("My screen-sight's off. Switch it on in my menu if you want me reading your screen.")
        with self._lock:
            frame = self._shot()
        return self._encode(frame)

    def _shot(self):
        import mss
        import numpy as np
        with mss.mss() as grabber:
            monitors = grabber.monitors  # [0] is every screen joined; [1] is the primary one
            target = monitors[1] if len(monitors) > 1 else monitors[0]
            shot = grabber.grab(target)
        return np.asarray(shot)  # BGRA, shape (height, width, 4)

    @staticmethod
    def _encode(frame) -> str:
        import cv2
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        height, width = frame.shape[:2]
        scale = MAX_SIDE / max(height, width)
        if scale < 1:
            frame = cv2.resize(frame, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA)
        ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not ok:
            raise CannotSeeScreen("Couldn't make sense of what was on your screen.")
        return base64.b64encode(buffer.tobytes()).decode()
