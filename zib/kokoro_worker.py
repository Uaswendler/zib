"""Runs inside the existing Kokoro environment. Text lines in, sound out.

With --download it fetches everything the voice needs, checks that it can speak, and stops.
"""
import json
import os
import struct
import sys

IS_DOWNLOADING = "--download" in sys.argv
if not IS_DOWNLOADING:
    os.environ["HF_HUB_OFFLINE"] = "1"
output = sys.stdout.buffer
sys.stdout = sys.stderr  # libraries may print; keep the sound channel clean

import espeakng_loader  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from kokoro import KPipeline  # noqa: E402
from phonemizer.backend.espeak import wrapper as espeak  # noqa: E402

VOICE = "af_bella"
SPEED = 0.95


def allow_any_folder_name() -> None:
    """The library that sounds out unusual words cannot open a folder with an accent in its path,
    such as a Windows user called Jose with one. So work beside its data and give it the short name."""
    data = espeakng_loader.get_data_path()
    if data.isascii():
        return
    os.chdir(os.path.dirname(data))
    open_library = espeak.EspeakAPI
    espeak.EspeakAPI = lambda library, _: open_library(library, os.path.basename(data))


def send(audio: np.ndarray) -> None:
    data = audio.astype(np.float32).tobytes()
    output.write(struct.pack("<I", len(data)) + data)
    output.flush()


def main() -> None:
    allow_any_folder_name()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", device=device)
    empty = np.zeros(0, np.float32)
    for warm_up in ("Hi.", "Oh great, you again. What the hell do you want from me this time?"):
        list(pipeline(warm_up, voice=VOICE, speed=SPEED))
    if IS_DOWNLOADING:
        sound = [r.audio for r in pipeline("Zibblewock.", voice=VOICE, speed=SPEED)]  # not in the dictionary
        if not sound or not float(abs(sound[0]).max()):
            raise SystemExit("the voice made no sound")
        return
    send(empty)  # ready
    for line in sys.stdin.buffer:
        try:
            parts = [r.audio.cpu().numpy() for r in pipeline(json.loads(line), voice=VOICE, speed=SPEED) if r.audio is not None]
            send(np.concatenate(parts) if parts else empty)
        except Exception as error:
            print("speech failed:", repr(error), file=sys.stderr, flush=True)
            send(empty)


main()
