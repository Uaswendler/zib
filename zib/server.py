"""Starts and stops the local Ollama server when Zib needs it."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from zib.brain import MODEL, OLLAMA_URL
from zib.leash import Leash
from zib.paths import OLLAMA_EXE

START_TIMEOUT_SECONDS = 45
SPARE_GPU_BYTES = 1800 * 1024 ** 2  # room for hearing and speech


def is_running() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=2):
            return True
    except (urllib.error.URLError, OSError):
        return False


def start() -> Leash | None:
    """Start Ollama for this PC only. Returns None if it was already running."""
    if is_running():
        return None
    if not OLLAMA_EXE.exists():
        raise RuntimeError("Ollama is not installed")
    process = subprocess.Popen(
        [str(OLLAMA_EXE), "serve"], env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434",
                                                 "OLLAMA_GPU_OVERHEAD": str(SPARE_GPU_BYTES)},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    leash = Leash(process)
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if is_running():
            return leash
        time.sleep(0.5)
    leash.kill()
    raise RuntimeError("Ollama did not start")


def unload_model() -> None:
    """Free the graphics card."""
    body = json.dumps({"model": MODEL, "keep_alive": 0}).encode()
    request = urllib.request.Request(f"{OLLAMA_URL}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20):
        pass


def stop(leash: Leash | None) -> None:
    """Stop only the server Zib started, including its helper processes."""
    if leash:
        leash.kill()
