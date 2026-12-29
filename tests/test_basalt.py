import io
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from zib import basalt, brain, server
from zib.memory import Memory


def sse(*items):
    return io.BytesIO("".join(f"data: {json.dumps(item)}\n\n" for item in items).encode() + b"data: [DONE]\n\n")


def test_a_zib_request_becomes_an_openai_request():
    body = brain._body([{"role": "user", "content": "hi"}], stream=False, options={"temperature": 0.5, "num_predict": 70})
    sent = basalt.to_openai(body)
    assert sent["model"] == basalt.MODEL
    assert sent["messages"] == [{"role": "user", "content": "hi"}]
    assert (sent["temperature"], sent["max_tokens"], sent["stream"]) == (0.5, 70, False)
    assert sent["reasoning_effort"] == "none"
    assert "response_format" not in sent


def test_pictures_are_sent_inline_and_never_as_a_link():
    message = {"role": "user", "content": "look", "images": ["QUJD"]}
    parts = basalt.to_openai(brain._body([message], stream=False))["messages"][0]["content"]
    assert parts == [{"type": "text", "text": "look"},
                     {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]
    assert message["images"] == ["QUJD"]  # the caller's message is untouched


def test_a_schema_is_enforced():
    sent = basalt.to_openai(brain._body([], stream=False, format=brain.REFLECT_SCHEMA))
    assert sent["response_format"]["json_schema"]["schema"] == brain.REFLECT_SCHEMA


def test_streamed_text_arrives_piece_by_piece():
    reply = sse({"choices": [{"delta": {"role": "assistant"}}]}, {"choices": [{"delta": {"content": "Ugh. "}}]},
                {"choices": [{"delta": {"content": "Hi."}}]}, {"choices": [], "usage": {}})
    assert [json.loads(line)["message"]["content"] for line in basalt.read_stream(reply)] == ["Ugh. ", "Hi."]


def test_an_error_in_the_stream_is_passed_on():
    lines = list(basalt.read_stream(sse({"error": {"message": "out of memory"}})))
    assert json.loads(lines[0]) == {"error": "out of memory"}


@pytest.fixture
def fake_basalt(monkeypatch):
    """A real local web server standing in for Basalt."""
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._send(b'{"service": "basalt", "loaded": true}')

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, body))
            if body.get("stream"):
                self._send(sse({"choices": [{"delta": {"content": "Fine. [DO: app | Spotify]"}}]}).getvalue())
            else:
                self._send(json.dumps({"choices": [{"message": {"content": "Nice hat."}}]}).encode())

        def _send(self, data):
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args): ...

    web = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.setattr(basalt, "URL", f"http://127.0.0.1:{web.server_port}")
    monkeypatch.setattr(basalt, "is_chosen", lambda: True)
    yield calls
    web.shutdown()
    web.server_close()


def test_zib_talks_and_looks_through_basalt(fake_basalt):
    said = list(brain.reply(Memory(), ({"role": "user", "content": "play music"},)))
    assert said[0] == "Fine." and said[1].kind == "do"
    assert brain.look("what's this?", "QUJD", Memory()) == ["Nice hat."]
    assert [path for path, _ in fake_basalt] == ["/v1/chat/completions"] * 2


def test_a_running_server_is_shared_and_napping_unloads_only_zibs_model(fake_basalt):
    assert server.start() is None
    server.unload_model()
    assert fake_basalt == [("/v1/unload", {"model": basalt.MODEL})]


def test_ollama_is_used_when_basalt_is_not_installed(monkeypatch, tmp_path):
    monkeypatch.delenv("ZIB_BACKEND", raising=False)
    monkeypatch.setattr(basalt, "EXE", tmp_path / "missing.exe")
    assert not basalt.is_chosen()


def test_the_backend_can_be_forced(monkeypatch, tmp_path):
    monkeypatch.setattr(basalt, "EXE", tmp_path / "missing.exe")
    monkeypatch.setenv("ZIB_BACKEND", "basalt")
    assert basalt.is_chosen()
    monkeypatch.setenv("ZIB_BACKEND", "ollama")
    assert not basalt.is_chosen()


def test_another_program_on_the_port_is_never_sent_anything(fake_basalt, monkeypatch):
    monkeypatch.setattr(basalt, "_health", lambda: {"service": "someone else"})
    assert not basalt.is_running()
    with pytest.raises(RuntimeError):
        brain.look("what's this?", "QUJD", Memory())
    with pytest.raises(RuntimeError):
        server.unload_model()
    assert fake_basalt == []


def test_napping_waits_for_a_busy_server(fake_basalt, monkeypatch):
    real_open, tries = basalt._open, []

    def busy_twice(path, body, timeout):
        tries.append(path)
        if len(tries) < 3:
            raise urllib.error.HTTPError(path, 409, "busy", None, None)
        return real_open(path, body, timeout)

    monkeypatch.setattr(basalt, "_open", busy_twice)
    monkeypatch.setattr(basalt, "UNLOAD_RETRY_SECONDS", 0)
    server.unload_model()
    assert len(tries) == 3 and len(fake_basalt) == 1


def test_reading_ahead_gives_up_sooner_than_a_reply():
    warm = brain._body([], stream=False, options={"num_predict": 1})
    assert basalt.patience(warm, 300) == basalt.READ_AHEAD_SECONDS
    assert basalt.patience(brain._body([], stream=True), 300) == 300
