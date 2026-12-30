"""Starts and stops the local model server (Basalt or Ollama) when Zib needs it."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from zib import basalt
from zib.brain import MODEL, OLLAMA_URL
from zib.leash import Leash
from zib.paths import OLLAMA_EXE, SPEECH_ON_CPU

START_TIMEOUT_SECONDS = 45
SPARE_GPU_BYTES = (300 if SPEECH_ON_CPU else 1800) * 1024 ** 2  # room for hearing and speech, if they use the card


def is_running() -> bool:
    if basalt.is_chosen():
        return basalt.is_running()
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=2):
            return True
    except (urllib.error.URLError, OSError):
        return False


def _launch() -> subprocess.Popen:
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "creationflags": subprocess.CREATE_NO_WINDOW}
    if basalt.is_chosen():
        if not basalt.EXE.exists():
            raise RuntimeError("Basalt is not installed")
        return subprocess.Popen(basalt.command(), cwd=basalt.HOME, env=basalt.environment(), **quiet)
    if not OLLAMA_EXE.exists():
        raise RuntimeError("Ollama is not installed")
    return subprocess.Popen(
        [str(OLLAMA_EXE), "serve"], env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434",
                                         "OLLAMA_GPU_OVERHEAD": str(SPARE_GPU_BYTES)}, **quiet)


def start() -> Leash | None:
    """Start the model server for this PC only. Returns None if it was already running."""
    if is_running():
        return None
    process = _launch()
    leash = Leash(process)
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if is_running():
            return leash
        time.sleep(0.5)
    leash.kill()
    raise RuntimeError("the model server did not start")


def is_shared() -> bool:
    """True if other programs may be using the same server, so quitting must not unload it."""
    return basalt.is_chosen()


def unload_model() -> None:
    """Free the graphics card."""
    if basalt.is_chosen():
        basalt.unload()
        return
    body = json.dumps({"model": MODEL, "keep_alive": 0}).encode()
    request = urllib.request.Request(f"{OLLAMA_URL}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20):
        pass


def stop(leash: Leash | None) -> None:
    """Stop only the server Zib started, including its helper processes."""
    if leash:
        leash.kill()
