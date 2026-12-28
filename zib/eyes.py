"""Zib's sight: one webcam frame, on demand, kept in memory and never saved."""
import base64
import logging
import threading
import time

MAX_SIDE = 512          # shrink before the model sees it: faster, fewer tokens
JPEG_QUALITY = 80
WARMUP_FRAMES = 6       # the first frames after opening are dark while exposure settles
OPEN_TIMEOUT_SECONDS = 4.0
log = logging.getLogger(__name__)


class CannotSee(Exception):
    """Holds a line Zib can say about why he couldn't look."""


class Eyes:
    """The camera is off until the user switches sight on, and even then it only
    opens for the moment of a look, so the webcam light is honest."""

    def __init__(self) -> None:
        self.is_on = False  # the user's switch; nothing opens the camera while this is False
        self._lock = threading.Lock()

    def look(self) -> str:
        """Open the camera, grab one fresh frame, close it. Returns a JPEG as base64."""
        if not self.is_on:
            raise CannotSee("My eyes are off. Switch them on in my menu if you want me staring at you.")
        with self._lock:  # never two captures, and never overlapping opens of one device
            frame = self._grab()
        return self._encode(frame)

    def _grab(self):
        import cv2
        camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        try:
            if not camera.isOpened():
                raise CannotSee("I can't get to your camera. Something else is hogging it.")
            deadline, frame = time.monotonic() + OPEN_TIMEOUT_SECONDS, None
            for _ in range(WARMUP_FRAMES):
                got, picture = camera.read()
                if got:
                    frame = picture
                elif time.monotonic() > deadline:
                    break
            if frame is None:
                raise CannotSee("Camera gave me nothing. Is the lens covered?")
            return frame
        finally:
            camera.release()  # light goes back off immediately

    @staticmethod
    def _encode(frame) -> str:
        import cv2
        height, width = frame.shape[:2]
        scale = MAX_SIDE / max(height, width)
        if scale < 1:
            frame = cv2.resize(frame, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA)
        ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not ok:
            raise CannotSee("Couldn't make sense of what the camera gave me.")
        return base64.b64encode(buffer.tobytes()).decode()
