"""Zib's voice: Kokoro speech, pitched up to sound small."""
import json
import logging
import queue
import struct
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from zib.leash import Leash
from zib.paths import HOME, KOKORO_PYTHON

KOKORO_RATE = 24000
OUTPUT_RATE = 48000
PITCH = 1.22
BLOCK = 960  # 20 ms
ECHO_TAIL_SECONDS = 0.25
SILENT_READ_SECONDS_PER_WORD = 0.3
log = logging.getLogger(__name__)


def pitch_up(audio: np.ndarray, pitch: float = PITCH) -> np.ndarray:
    """Resample for playback; a higher pitch also makes it a little quicker."""
    if not len(audio):
        return audio
    count = int(len(audio) * OUTPUT_RATE / (KOKORO_RATE * pitch))
    return np.interp(np.linspace(0, len(audio) - 1, count), np.arange(len(audio)), audio).astype(np.float32)


class Voice:
    """Turns sentences into sound in the background, in order."""

    def __init__(self, on_sentence: Callable[[str], None], on_level: Callable[[float], None]) -> None:
        self._on_sentence, self._on_level = on_sentence, on_level
        self._texts: queue.Queue = queue.Queue()
        self._sounds: queue.Queue = queue.Queue(maxsize=3)
        self._lock = threading.Lock()
        self._waiting = 0
        self._quiet_since = 0.0
        self._process: subprocess.Popen | None = None
        self._leash: Leash | None = None
        self.has_sounded = False  # True once this reply is audible
        self.turn = 0
        self.is_muted = False

    @property
    def is_busy(self) -> bool:
        """True while speaking, plus a short tail so Zib never hears itself."""
        with self._lock:
            return self._waiting > 0 or time.monotonic() - self._quiet_since < ECHO_TAIL_SECONDS

    def start(self) -> None:
        for target in (self._synthesize, self._play):
            threading.Thread(target=target, name=target.__name__, daemon=True).start()
        with open(HOME / "voice.log", "wb") as errors:
            self._process = subprocess.Popen(
                [str(KOKORO_PYTHON), str(Path(__file__).with_name("kokoro_worker.py"))],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                creationflags=subprocess.CREATE_NO_WINDOW)
        self._leash = Leash(self._process)
        self._receive()

    def begin_reply(self) -> None:
        self.has_sounded = False

    def say(self, text: str) -> None:
        with self._lock:
            self._waiting += 1
        self._texts.put((self.turn, text))

    def hush(self) -> None:
        """Stop talking now and drop anything queued."""
        self.turn += 1

    def _receive(self) -> np.ndarray:
        size = self._process.stdout.read(4)
        if len(size) < 4:
            raise RuntimeError("the voice program stopped; see voice.log")
        return np.frombuffer(self._process.stdout.read(struct.unpack("<I", size)[0]), np.float32)

    def _speak(self, text: str) -> np.ndarray:
        self._process.stdin.write(json.dumps(text).encode() + b"\n")
        self._process.stdin.flush()
        return pitch_up(self._receive())

    def _synthesize(self) -> None:
        while True:
            turn, text = self._texts.get()
            sound = np.zeros(0, np.float32)
            if turn == self.turn and not self.is_muted:
                try:
                    started = time.monotonic()
                    sound = self._speak(text)
                    log.info("made %.1fs of speech in %.2fs", len(sound) / OUTPUT_RATE, time.monotonic() - started)
                except (OSError, RuntimeError, AttributeError):
                    log.exception("could not speak")
            self._sounds.put((turn, text, sound))

    def _play(self) -> None:
        while True:
            turn, text, sound = self._sounds.get()
            try:
                if turn == self.turn:
                    self._on_sentence(text)
                    self._output(turn, text, sound)
            except Exception:
                log.exception("could not play sound")
            finally:
                self._on_level(0.0)
                with self._lock:
                    self._waiting -= 1
                    self._quiet_since = time.monotonic()

    def _output(self, turn: int, text: str, sound: np.ndarray) -> None:
        if not len(sound) or self.is_muted:
            deadline = time.monotonic() + len(text.split()) * SILENT_READ_SECONDS_PER_WORD
            while time.monotonic() < deadline and turn == self.turn:
                time.sleep(0.05)
            return
        import sounddevice as sd
        self.has_sounded = True
        with sd.OutputStream(OUTPUT_RATE, BLOCK, channels=1, dtype="float32", latency="low") as stream:
            for start in range(0, len(sound), BLOCK):
                if turn != self.turn or self.is_muted:
                    stream.abort()
                    return
                block = sound[start:start + BLOCK]
                self._on_level(min(1.0, float(np.sqrt(np.mean(block ** 2))) * 7))
                stream.write(block.reshape(-1, 1))

    def close(self) -> None:
        self.hush()
        if self._leash:
            self._leash.kill()
