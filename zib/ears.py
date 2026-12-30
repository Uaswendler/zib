"""Microphone listening. Audio stays in memory and is never saved."""
import logging
import os
import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from zib.paths import CUDA_LIBRARIES, SPEECH_ON_CPU

SAMPLE_RATE = 16000
BLOCK = 480  # 30 ms
START_BLOCKS = 3
SOFT_END_BLOCKS = 12  # 0.36 s: check whether the sentence sounds finished
HARD_END_BLOCKS = 28  # 0.84 s: they are done, finished-sounding or not
PRE_ROLL_BLOCKS = 12
MIN_BLOCKS = 8
MAX_BLOCKS = 500  # 15 s
NOISE_FACTOR = 3.0
MIN_LEVEL = 0.0012
TARGET_PEAK = 0.5
MAX_GAIN = 60.0
# "Zib, draft a post" is often heard as "it's a draft of post", so words like these get a second listen with a hint.
# Never hint at them the first time: background noise then comes out as the hint itself, and he starts drafting.
HINT, DRAFT_HINT = "Zib", "Zib, draft a post, tweet, drafts"
_DRAFTING = re.compile(r"\b(?:draft\w*|tweets?|posts?|captions?)\b", re.I)
ATTENTION_SECONDS = 25.0
# The user faces the webcam, whose mic hears them; the Realtek jack barely does. Override with ZIB_MIC.
PREFERRED_MIC = os.environ.get("ZIB_MIC", "FHD Camera")

NAMES = "zibb?|zip|zeb|zibby|sib|jib|xib|zid"  # his name, and what it gets misheard as
_NAME = re.compile(rf"\b({NAMES})\b", re.I)
_UNFINISHED = re.compile(r"\b(and|but|or|so|um|uh|the|a|an|to|of|my|because|like|with|if|i)[.,]?$|\.\.\.$|\u2026$", re.I)
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Cut:
    audio: np.ndarray
    is_final: bool
    was_checked: bool = False  # a soft cut already covered this same speech


def choose_microphone(sd) -> int | None:
    """Index of the input device named like PREFERRED_MIC, or None for the system default."""
    if not PREFERRED_MIC:
        return None
    want = PREFERRED_MIC.casefold()
    for index, info in enumerate(sd.query_devices()):
        if info["max_input_channels"] > 0 and want in info["name"].casefold():
            log.info("listening on mic [%d] %s", index, info["name"])
            return index
    log.info("mic %r not found; using the system default", PREFERRED_MIC)
    return None


def sounds_finished(text: str) -> bool:
    return text.endswith((".", "?", "!")) and not _UNFINISHED.search(text)


def boost(audio: np.ndarray) -> np.ndarray:
    """Bring a quiet microphone up to a normal level."""
    peak = float(np.abs(audio).max(initial=0.0))
    return audio * min(MAX_GAIN, max(1.0, TARGET_PEAK / peak)) if peak else audio


def is_for_zib(text: str, seconds_since_chat: float) -> bool:
    """React to its name, or to anything said during an active chat."""
    return bool(_NAME.search(text)) or seconds_since_chat < ATTENTION_SECONDS


class Segmenter:
    """Cuts a stream of audio blocks into spoken sentences."""

    def __init__(self) -> None:
        self._noise = MIN_LEVEL / NOISE_FACTOR
        self.reset()

    def reset(self) -> None:
        self._recent: deque[np.ndarray] = deque(maxlen=PRE_ROLL_BLOCKS)
        self._speech: list[np.ndarray] = []
        self._loud = 0
        self._quiet = 0

    @property
    def spoken_blocks(self) -> int:
        """Length of the speech so far, not counting the lead-in and pause."""
        return max(0, len(self._speech) - self._quiet - PRE_ROLL_BLOCKS + START_BLOCKS)

    def feed(self, block: np.ndarray) -> Cut | None:
        level = float(np.sqrt(np.mean(block ** 2)))
        is_loud = level > max(MIN_LEVEL, self._noise * NOISE_FACTOR)
        if not self._speech:
            self._wait_for_speech(block, level, is_loud)
            return None
        self._speech.append(block)
        self._quiet = 0 if is_loud else self._quiet + 1
        is_too_long = len(self._speech) >= MAX_BLOCKS
        if self._quiet != SOFT_END_BLOCKS and self._quiet < HARD_END_BLOCKS and not is_too_long:
            return None
        audio = np.concatenate(self._speech)
        spoken = self.spoken_blocks
        if self._quiet == SOFT_END_BLOCKS and not is_too_long:
            return Cut(audio, is_final=False) if spoken >= MIN_BLOCKS else None
        if is_too_long:
            self._noise = max(self._noise, level / 2)  # steady loud noise, not speech
        was_checked = self._quiet >= SOFT_END_BLOCKS
        self.reset()
        return Cut(audio, True, was_checked) if spoken >= MIN_BLOCKS else None

    def _wait_for_speech(self, block: np.ndarray, level: float, is_loud: bool) -> None:
        self._recent.append(block)
        self._loud = self._loud + 1 if is_loud else 0
        if not is_loud:
            self._noise = 0.95 * self._noise + 0.05 * level
        if self._loud >= START_BLOCKS:
            self._speech = list(self._recent)


def _cpu_model():
    from faster_whisper import WhisperModel
    return WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=8, local_files_only=True)


def load_model():
    """Prefer the graphics card; fall back to a smaller model on the processor."""
    if SPEECH_ON_CPU:
        return _cpu_model()
    if CUDA_LIBRARIES.exists():
        os.add_dll_directory(str(CUDA_LIBRARIES))
        os.environ["PATH"] = f"{CUDA_LIBRARIES};{os.environ['PATH']}"
    from faster_whisper import WhisperModel
    try:
        model = WhisperModel("small.en", device="cuda", compute_type="int8_float16", local_files_only=True)
        list(model.transcribe(np.zeros(SAMPLE_RATE, np.float32), beam_size=1)[0])
        return model
    except Exception:
        log.exception("hearing cannot use the graphics card; using the processor")
        return _cpu_model()


class Ears:
    def __init__(self, on_text: Callable[[str], None], is_blocked: Callable[[], bool],
                 on_level: Callable[[float], None] = lambda level: None,
                 on_start: Callable[[], bool] = lambda: False,
                 is_careful: Callable[[], bool] = lambda: False) -> None:
        self._on_text, self._on_level = on_text, on_level
        self._on_start, self._is_careful = on_start, is_careful
        self._is_blocked = is_blocked
        self._blocks: queue.Queue[np.ndarray] = queue.Queue(maxsize=400)
        self._stop = threading.Event()
        self._stream = None
        self._thread = threading.Thread(target=self._run, name="ears", daemon=True)
        self._model = None
        self._session = 0  # changes whenever the microphone closes
        self._device: int | None | bool = False  # False until resolved, then an index or None

    def start(self) -> None:
        self._model = load_model()
        self._thread.start()

    def set_open(self, is_open: bool) -> None:
        """Really open or close the microphone, so Windows' mic light is honest."""
        if is_open and self._stream is None:
            import sounddevice as sd
            if self._device is False:
                self._device = choose_microphone(sd)
            try:
                stream = sd.InputStream(SAMPLE_RATE, BLOCK, channels=1, dtype="float32",
                                        callback=self._capture, device=self._device)
                stream.start()
            except Exception:
                if self._device is None:
                    raise
                log.exception("could not open mic %r; falling back to the system default", PREFERRED_MIC)
                self._device = None
                stream = sd.InputStream(SAMPLE_RATE, BLOCK, channels=1, dtype="float32", callback=self._capture)
                stream.start()
            self._stream = stream
        elif not is_open and self._stream is not None:
            self._session += 1
            stream, self._stream = self._stream, None
            stream.close()

    def _capture(self, data, _frames, _time, _status) -> None:
        try:
            self._blocks.put_nowait(data[:, 0].copy())
        except queue.Full:
            pass  # transcription is behind; dropping old noise is fine

    def transcribe(self, audio: np.ndarray) -> str:
        text = self._listen(audio, HINT)
        return (self._listen(audio, DRAFT_HINT) or text) if _DRAFTING.search(text) else text

    def _listen(self, audio: np.ndarray, hint: str) -> str:
        segments, _ = self._model.transcribe(
            boost(audio), beam_size=1, vad_filter=True, without_timestamps=True, condition_on_previous_text=False, hotwords=hint)
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()

    def _run(self) -> None:
        segmenter, session, held, has_cut_in = Segmenter(), self._session, "", False
        while not self._stop.is_set():
            try:
                block = self._blocks.get(timeout=0.3)
            except queue.Empty:
                continue
            if session != self._session:
                session, held, has_cut_in = self._session, "", False
                segmenter.reset()
                self._discard_queued()
                continue
            if self._is_blocked():
                segmenter.reset()
                held, has_cut_in = "", False
                continue
            self._on_level(float(np.abs(block).max()))
            cut = segmenter.feed(block)
            if segmenter.spoken_blocks == MIN_BLOCKS and not has_cut_in:
                has_cut_in = self._on_start()  # they are still talking; Zib should wait
            if cut is None:
                if has_cut_in and not segmenter.spoken_blocks:
                    has_cut_in = False
                    self._on_text("")  # it was only noise; carry on
                continue
            try:
                if not cut.was_checked:
                    held = self._timed_transcribe(cut.audio)
                if not cut.is_final and (self._is_careful() or not sounds_finished(held)):
                    continue
                segmenter.reset()
                text, held = held, ""
                if (text or has_cut_in) and session == self._session:
                    self._on_text(text)
                has_cut_in = False
            except Exception:
                held = ""
                segmenter.reset()
                log.exception("could not transcribe")

    def _timed_transcribe(self, audio: np.ndarray) -> str:
        started = time.monotonic()
        text = self.transcribe(audio)
        log.info("transcribed %.1fs of audio in %.2fs, peak %.4f, %d words", len(audio) / SAMPLE_RATE,
                 time.monotonic() - started, float(np.abs(audio).max()), len(text.split()))
        return text

    def _discard_queued(self) -> None:
        while True:
            try:
                self._blocks.get_nowait()
            except queue.Empty:
                return

    def close(self) -> None:
        self._stop.set()
        self.set_open(False)
