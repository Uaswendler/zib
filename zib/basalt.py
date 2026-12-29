"""Lets Zib use a local Basalt server (Qwen4) in place of Ollama.

Zib's brain writes Ollama-style requests. This turns them into the OpenAI style
Basalt speaks, and its answers back, so the rest of Zib need not know which is running.
"""
import contextlib
import io
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator
from pathlib import Path

URL = os.environ.get("ZIB_BASALT_URL", "http://127.0.0.1:8080")
MODEL = os.environ.get("ZIB_BASALT_MODEL", "qwen4")
HOME = Path(os.environ.get("ZIB_BASALT_HOME", r"C:\AI\llm-bench\basalt\basalt-v0.12.0-windows-x64"))
CONFIG = os.environ.get("ZIB_BASALT_CONFIG", "game-coding.json")  # relative to HOME; shared with start-ai.ps1
EXE = HOME / "bin" / "basalt.exe"
CUBLAS = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "lib" / "ollama" / "cuda_v13"
READ_AHEAD_SECONDS = 15   # reading ahead only saves time, so do not queue long behind other programs
UNLOAD_TRIES = 10
UNLOAD_RETRY_SECONDS = 2


def is_chosen() -> bool:
    """True when Zib should think with Basalt. ZIB_BACKEND (basalt or ollama) overrides the guess."""
    choice = os.environ.get("ZIB_BACKEND", "").strip().lower()
    return choice == "basalt" if choice else EXE.exists()


def command() -> list[str]:
    return [str(EXE), "serve", "--config", CONFIG]


def environment() -> dict[str, str]:
    return {**os.environ, "PATH": f"{CUBLAS}{os.pathsep}{os.environ.get('PATH', '')}"}


def _message(message: dict) -> dict:
    images = message.get("images")
    if not images:
        return {"role": message["role"], "content": message["content"]}
    pictures = [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}} for image in images]
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, *pictures]}


def to_openai(body: dict) -> dict:
    """Translate one Ollama chat request."""
    options, schema = body["options"], body.get("format")
    shape = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
    return {"model": MODEL, "messages": [_message(m) for m in body["messages"]], "stream": body["stream"],
            "max_tokens": options["num_predict"], "reasoning_effort": "none",
            **({"temperature": options["temperature"]} if "temperature" in options else {}),
            **({"response_format": shape} if schema else {})}


def _error_text(error: object) -> str:
    return str(error.get("message", error)) if isinstance(error, dict) else str(error)


def read_stream(response: Iterable[bytes]) -> Iterator[bytes]:
    """Turn Basalt's event stream into Ollama's one-JSON-object-per-line stream."""
    for raw in response:
        line = raw.strip()
        if not line.startswith(b"data:") or line.endswith(b"[DONE]"):
            continue
        item = json.loads(line[5:])
        if "error" in item:
            yield json.dumps({"error": _error_text(item["error"])}).encode()
            return
        for choice in item.get("choices") or ():
            text = choice.get("delta", {}).get("content")
            if text:
                yield json.dumps({"message": {"content": text}}).encode()


def _open(path: str, body: dict, timeout: float):
    request = urllib.request.Request(f"{URL}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(request, timeout=timeout)


@contextlib.contextmanager
def chat(body: dict, timeout: float) -> Iterator[Iterable[bytes] | io.BytesIO]:
    """Send one chat request and give back an Ollama-shaped answer."""
    _require_basalt()
    with _open("/v1/chat/completions", to_openai(body), patience(body, timeout)) as response:
        if body["stream"]:
            yield read_stream(response)
            return
        data = json.load(response)
        answer = ({"error": _error_text(data["error"])} if "error" in data
                  else {"message": {"content": data["choices"][0]["message"].get("content") or ""}})
        yield io.BytesIO(json.dumps(answer).encode())


def patience(body: dict, timeout: float) -> float:
    """How long to wait: a one-token request is only reading ahead."""
    return min(timeout, READ_AHEAD_SECONDS) if body["options"]["num_predict"] == 1 else timeout


def _health() -> dict:
    try:
        with urllib.request.urlopen(f"{URL}/health", timeout=2) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:  # still starting: it says who it is in the error too
        with error:
            data = json.load(error)
    return data if isinstance(data, dict) else {}


def is_running() -> bool:
    """True only if Basalt itself answers, not just any program using the port."""
    try:
        return _health().get("service") == "basalt"
    except (OSError, ValueError):
        return False


def _require_basalt() -> None:
    """Zib sends pictures and clipboard text, so never hand them to a stranger on the port."""
    if not is_running():
        raise RuntimeError(f"Basalt is not answering at {URL}")


def unload() -> None:
    """Free the graphics card, waiting a little if it is mid-answer. The next request loads the model again."""
    _require_basalt()
    for tries_left in reversed(range(UNLOAD_TRIES)):
        try:
            with _open("/v1/unload", {"model": MODEL}, 20):
                return
        except urllib.error.HTTPError as error:
            if error.code != 409 or not tries_left:
                raise
        time.sleep(UNLOAD_RETRY_SECONDS)
