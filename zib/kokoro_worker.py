"""Runs inside the existing Kokoro environment. Text lines in, sound out."""
import json
import os
import struct
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
output = sys.stdout.buffer
sys.stdout = sys.stderr  # libraries may print; keep the sound channel clean

import numpy as np  # noqa: E402
import torch  # noqa: E402
from kokoro import KPipeline  # noqa: E402

VOICE = "af_bella"
SPEED = 0.95


def send(audio: np.ndarray) -> None:
    data = audio.astype(np.float32).tobytes()
    output.write(struct.pack("<I", len(data)) + data)
    output.flush()


def main() -> None:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", device=device)
    empty = np.zeros(0, np.float32)
    for warm_up in ("Hi.", "Oh great, you again. What the hell do you want from me this time?"):
        list(pipeline(warm_up, voice=VOICE, speed=SPEED))
    send(empty)  # ready
    for line in sys.stdin.buffer:
        try:
            parts = [r.audio.cpu().numpy() for r in pipeline(json.loads(line), voice=VOICE, speed=SPEED) if r.audio is not None]
            send(np.concatenate(parts) if parts else empty)
        except Exception as error:
            print("speech failed:", repr(error), file=sys.stderr, flush=True)
            send(empty)


main()
