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
ECHO_TAIL_SECONDS = 0.6  # his clips no longer end in silence, so the room's echo needs its own time to fade
SILENT_READ_SECONDS_PER_WORD = 0.3
FRAME = OUTPUT_RATE // 100              # 10 ms
QUIET = 0.004                           # softer than this is dead air
LEAD_IN, LEAD_OUT = FRAME * 3, FRAME * 7
PAUSE_SECONDS, LONG_PAUSE_SECONDS = 0.2, 0.38   # between sentences, on top of the edges kept above
KEEP_OPEN_SECONDS = 1.0                 # the speaker stays open this long in case more is coming
MAX_JOINED_WORDS = 18                   # sentences spoken as one passage, so his tone carries through
CHECK_SECONDS = 0.05                    # how often that wait looks whether he has been stopped
SPARE_SECONDS = 0.6                     # sound that must be left to play while waiting for another sentence
log = logging.getLogger(__name__)


def pitch_up(audio: np.ndarray, pitch: float = PITCH) -> np.ndarray:
    """Resample for playback; a higher pitch also makes it a little quicker.

    Done on the whole spectrum, so nothing metallic is added above his real voice.
    """
    if not len(audio):
        return audio
    count = int(len(audio) * OUTPUT_RATE / (KOKORO_RATE * pitch))
    return (np.fft.irfft(np.fft.rfft(audio), count) * (count / len(audio))).astype(np.float32)


def trim(sound: np.ndarray) -> np.ndarray:
    """Cut the silence Kokoro leaves around every clip, keeping a little so soft first and last sounds survive."""
    frames = len(sound) // FRAME
    loudness = np.sqrt(np.mean(sound[:frames * FRAME].reshape(-1, FRAME) ** 2, axis=1)) if frames else np.zeros(0)
    loud = np.flatnonzero(loudness > QUIET)
    if not len(loud):
        return sound[:0]
    kept = sound[max(0, loud[0] * FRAME - LEAD_IN):(loud[-1] + 1) * FRAME + LEAD_OUT].copy()
    fade = np.linspace(0, 1, min(FRAME // 2, len(kept)), dtype=np.float32)
    kept[:len(fade)] *= fade
    kept[len(kept) - len(fade):] *= fade[::-1]
    return kept


def pause_after(text: str) -> float:
    return LONG_PAUSE_SECONDS if text.rstrip().endswith(("...", "\u2026")) else PAUSE_SECONDS


def _open_speaker():
    import sounddevice as sd
    stream = sd.OutputStream(OUTPUT_RATE, BLOCK, channels=1, dtype="float32", latency="low")
    stream.start()
    return stream


class Voice:
    """Turns sentences into sound in the background, in order."""

    def __init__(self, on_sentence: Callable[[str], None], on_level: Callable[[float], None],
                 open_stream: Callable[[], object] = _open_speaker) -> None:
        self._on_sentence, self._on_level, self._open_stream = on_sentence, on_level, open_stream
        self._stream = None       # open only while he talks; used by the playing thread alone
        self._rested = 0          # samples of silence played since his last word
        self._pause = 0.0
        self._unplayed = 0        # samples made but not yet heard
        self._left = 0            # the part of those in the clip playing now
        self._held: tuple | None = None  # taken from the queue but belongs to the next passage
        self._texts: queue.Queue = queue.Queue()
        self._sounds: queue.Queue = queue.Queue(maxsize=3)
        self._lock = threading.Lock()
        self._waiting = 0
        self._quiet_since = 0.0
        self._process: subprocess.Popen | None = None
        self._leash: Leash | None = None
        self.has_sounded = False  # True once this reply is audible
        self.turn = 0
        self.is_muted = False  # the user's own choice
        self.is_quiet = False  # something is fullscreen
        self._kept: tuple[str, ...] = ()  # lines that must be heard, until they have been

    @property
    def is_busy(self) -> bool:
        """True while speaking, plus a short tail so Zib never hears itself."""
        with self._lock:
            return self._waiting > 0 or time.monotonic() - self._quiet_since < ECHO_TAIL_SECONDS

    @property
    def is_silent(self) -> bool:
        return self.is_muted or self.is_quiet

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

    def say(self, text: str, keep: bool = False, on_sound: Callable[[np.ndarray], None] | None = None) -> None:
        """Queue a sentence. One to keep is held for later if a quiet spell stops it from being heard.

        `on_sound` gets the finished recording, even when he is muted; it is empty if his voice failed.
        """
        with self._lock:
            self._waiting += 1
            if keep:
                self._kept = (*self._kept, text)
            self._texts.put((self.turn, text, on_sound))

    def hush(self) -> None:
        """Stop talking now and drop anything queued."""
        with self._lock:
            self.turn += 1
            if not self.is_quiet:
                self._kept = ()

    def end_quiet(self) -> tuple[str, ...]:
        """Allow sound again, and hand back the kept lines nobody heard."""
        with self._lock:
            self.is_quiet = False  # before the new turn, so nothing made silent can belong to it
            self.turn += 1
            missed, self._kept = self._kept, ()
        return missed

    def _delivered(self, text: str) -> None:
        with self._lock:
            self._kept = tuple(line for line in self._kept if line not in text)

    def _receive(self) -> np.ndarray:
        size = self._process.stdout.read(4)
        if len(size) < 4:
            raise RuntimeError("the voice program stopped; see voice.log")
        return np.frombuffer(self._process.stdout.read(struct.unpack("<I", size)[0]), np.float32)

    def _speak(self, text: str) -> np.ndarray:
        self._process.stdin.write(json.dumps(text).encode() + b"\n")
        self._process.stdin.flush()
        return pitch_up(self._receive())

    def _next_passage(self) -> tuple[int, str, int, Callable | None]:
        """The next words to speak and how many sentences they hold. Waits for more only while he is still talking."""
        (turn, text, on_sound), self._held = self._held or self._texts.get(), None
        count = 1
        while True:
            with self._lock:
                spare = self._unplayed / OUTPUT_RATE - SPARE_SECONDS
            try:
                following = self._texts.get_nowait()
            except queue.Empty:
                if spare > 0 and turn == self.turn and not self.is_silent:
                    time.sleep(min(spare, CHECK_SECONDS))
                    continue
                return turn, text, count, on_sound
            is_alone = on_sound or following[2]  # a line being recorded is never joined to another
            if is_alone or following[0] != turn or len(text.split()) + len(following[1].split()) > MAX_JOINED_WORDS:
                self._held = following
                return turn, text, count, on_sound
            text, count = f"{text} {following[1]}", count + 1

    def _synthesize(self) -> None:
        while True:
            turn, text, count, on_sound = self._next_passage()
            sound = np.zeros(0, np.float32)
            if turn == self.turn and (on_sound or not self.is_silent):
                try:
                    started = time.monotonic()
                    sound = trim(self._speak(text))
                    log.info("made %.1fs of speech in %.2fs", len(sound) / OUTPUT_RATE, time.monotonic() - started)
                except (OSError, RuntimeError, AttributeError):
                    log.exception("could not speak")
            if on_sound and turn == self.turn:
                on_sound(sound)
            with self._lock:
                self._unplayed += len(sound)
            self._sounds.put((turn, text, count, sound))

    def _play(self) -> None:
        while True:
            try:
                turn, text, count, sound = self._sounds.get(block=self._stream is None)
            except queue.Empty:
                self._rest()
                continue
            delay, self._left = 0.0, len(sound)
            try:
                if turn == self.turn:
                    self._on_sentence(text)
                    self._output(turn, text, sound)
                    delay = self._stream.latency if self._stream else 0.0  # what the speaker still holds
            except Exception:
                log.exception("could not play sound")
                self._close_stream()
            finally:
                self._on_level(0.0)
                with self._lock:
                    self._unplayed -= self._left  # whatever was skipped
                    self._waiting -= count
                    self._quiet_since = time.monotonic() + delay

    def _rest(self) -> None:
        """Play silence between sentences, which keeps the speaker ready, and close it once he is done."""
        try:
            if self._rested > KEEP_OPEN_SECONDS * OUTPUT_RATE and not self._waiting:
                self._close_stream()
            else:
                self._play_silence(BLOCK)
        except Exception:
            log.warning("lost the speaker", exc_info=True)
            self._close_stream()

    def _play_silence(self, count: int) -> None:
        self._stream.write(np.zeros((count, 1), np.float32))
        self._rested += count

    def _close_stream(self, is_now: bool = False) -> None:
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            if is_now:
                stream.abort()
            stream.close()
        except Exception:
            log.warning("could not close the speaker", exc_info=True)

    def _output(self, turn: int, text: str, sound: np.ndarray) -> None:
        if not len(sound) or self.is_silent:
            self._close_stream()
            deadline = time.monotonic() + len(text.split()) * SILENT_READ_SECONDS_PER_WORD
            while time.monotonic() < deadline and turn == self.turn:
                time.sleep(0.05)
            if turn == self.turn and not self.is_quiet:
                self._delivered(text)  # the user muted him, so reading it is all they wanted
            return
        if self._stream is None:
            self._stream = self._open_stream()
        else:
            missing = int(self._pause * OUTPUT_RATE) - self._rested
            if missing > 0:
                self._play_silence(missing)
        self.has_sounded = True
        for start in range(0, len(sound), BLOCK):
            if turn != self.turn or self.is_silent:
                self._close_stream(is_now=True)
                return
            block = sound[start:start + BLOCK]
            self._on_level(min(1.0, float(np.sqrt(np.mean(block ** 2))) * 7))
            self._stream.write(block.reshape(-1, 1))
            with self._lock:
                self._unplayed, self._left = self._unplayed - len(block), self._left - len(block)
        self._delivered(text)
        self._rested, self._pause = 0, pause_after(text)

    def close(self) -> None:
        self.hush()
        if self._leash:
            self._leash.kill()
