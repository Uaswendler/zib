import base64
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from zib import poster as po
from zib.bluesky import Bluesky, links_in
from zib.poster import CannotPost, Poster
from zib.posts import Drafts

PASSWORD = "abcd-efgh-ijkl-mnop"


def make_token(scope):
    return "head." + base64.urlsafe_b64encode(json.dumps({"scope": scope}).encode()).decode().rstrip("=") + ".sig"


TOKEN = make_token("com.atproto.appPass")


class PretendBluesky:
    """A tiny Bluesky on this PC. `break_with` makes the next createRecord misbehave."""

    def __init__(self):
        self.calls, self.records, self.break_with, self.token, self.wait = [], {}, "", TOKEN, 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): ...

            def answer(self, status, body, **headers):
                data = json.dumps(body).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.calls.append(self.path.split("?")[0])
                key = self.path.rsplit("rkey=", 1)[-1]
                if outer.break_with == "dark":
                    return self.answer(502, {})
                if key in outer.records:
                    return self.answer(200, {"uri": "at://did:plc:me/app.bsky.feed.post/" + key, "value": outer.records[key]})
                self.answer(400, {"error": "RecordNotFound", "message": "gone"})

            def do_POST(self):
                outer.calls.append(self.path)
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path.endswith("createSession"):
                    time.sleep(outer.wait)
                    if body["password"] != PASSWORD:
                        return self.answer(401, {"error": "AuthenticationRequired", "message": "Invalid identifier or password"})
                    return self.answer(200, {"accessJwt": outer.token, "refreshJwt": "r", "did": "did:plc:me", "handle": body["identifier"]})
                assert self.headers["Authorization"] == f"Bearer {outer.token}"
                if outer.break_with == "refuse":
                    return self.answer(400, {"error": "InvalidRequest", "message": "nope"})
                if outer.break_with == "limit":
                    return self.answer(429, {"error": "RateLimitExceeded", "message": "slow down"})
                if outer.break_with == "redirect":
                    return self.answer(302, {}, Location="http://127.0.0.1:1/steal")
                if outer.break_with != "vanish":
                    outer.records[body["rkey"]] = body["record"]
                if outer.break_with in ("vanish", "silent", "dark"):
                    self.close_connection = True
                    return self.connection.close()
                self.answer(200, {"uri": f"at://did:plc:me/app.bsky.feed.post/{body['rkey']}", "cid": "c"})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


class FakeKeys:
    def __init__(self): self.kept = {}
    def save(self, name, secret): self.kept[name] = secret
    def load(self, name): return self.kept.get(name, "")
    def delete(self, name): self.kept.pop(name, None)


@pytest.fixture
def site():
    pretend = PretendBluesky()
    yield pretend
    pretend.server.shutdown()
    pretend.server.server_close()


@pytest.fixture
def poster(site, tmp_path):
    made = Poster(tmp_path, Bluesky(site.url), FakeKeys())
    made.connect("@Me.bsky.social", PASSWORD)
    site.calls.clear()
    return made


# ---- posting

def test_it_posts_exactly_the_words_it_was_given(site, poster):
    url = poster.post("a", "Hello caf\u00e9 \U0001f431\nline two")
    (key, record), = site.records.items()
    assert record["text"] == "Hello caf\u00e9 \U0001f431\nline two" and record["$type"] == "app.bsky.feed.post"
    assert url == f"https://bsky.app/profile/me.bsky.social/post/{key}" and len(key) == 13


def test_only_sign_in_and_create_are_ever_called(site, poster):
    poster.post("a", "Hi")
    assert site.calls == ["/xrpc/com.atproto.server.createSession", "/xrpc/com.atproto.repo.createRecord"]


def test_links_are_marked_by_bytes():
    text = "caf\u00e9 https://example.com/a?b=1. Bye (https://x.org)"
    marks = links_in(text)
    assert [m["features"][0]["uri"] for m in marks] == ["https://example.com/a?b=1", "https://x.org"]
    assert links_in("see https://en.org/X_(y).")[0]["features"][0]["uri"] == "https://en.org/X_(y)"
    first = marks[0]["index"]
    assert text.encode()[first["byteStart"]:first["byteEnd"]] == b"https://example.com/a?b=1"


# ---- the limits

@pytest.mark.parametrize("text,word", [("", "empty"), ("x" * 301, "300"), ("Play it at [link]", "[link]"), ("\U0001f468\u200d\U0001f469" * 120, "300")])
def test_unfinished_or_oversized_posts_are_refused(site, poster, text, word):
    with pytest.raises(CannotPost, match=word.replace("[", r"\[")):
        poster.post("a", text)
    assert not site.calls


def test_a_daily_limit(site, poster, monkeypatch):
    for n in range(po.DAILY_LIMIT):
        poster.post(str(n), f"post {n}")
    with pytest.raises(CannotPost, match=str(po.DAILY_LIMIT)):
        poster.post("more", "one more")
    assert len(site.records) == po.DAILY_LIMIT
    later = time.time() + po.DAY_SECONDS + 1
    monkeypatch.setattr(po.time, "time", lambda: later)
    poster.post("more", "one more")


def test_the_off_switch_survives_a_restart(site, poster, tmp_path):
    poster.set_on(False)
    again = Poster(tmp_path, Bluesky(site.url), poster._keys)
    assert again.account == "me.bsky.social" and not again.is_on
    with pytest.raises(CannotPost, match="off"):
        again.post("a", "Hi")
    assert not site.calls


def test_nothing_is_posted_while_something_else_controls_the_mouse(site, tmp_path):
    made = Poster(tmp_path, Bluesky(site.url), FakeKeys(), is_blocked=lambda: True)
    made.connect("me.bsky.social", PASSWORD)
    with pytest.raises(CannotPost, match="mouse"):
        made.post("a", "Hi")
    assert not site.records


@pytest.mark.parametrize("name", ["posted.jsonl", "posting.json"])
def test_damaged_records_stop_posting_rather_than_reset_the_limit(site, poster, tmp_path, name):
    poster.post("a", "Hi")
    (tmp_path / name).write_text("{nope", encoding="utf-8")
    fresh = Poster(tmp_path, Bluesky(site.url), poster._keys)
    with pytest.raises(CannotPost):
        fresh.post("b", "Again")
    assert len(site.records) == 1


def test_the_same_words_are_not_posted_twice(site, poster):
    url = poster.post("a", "Hi")
    assert poster.post("a", "Hi") == url
    with pytest.raises(CannotPost, match="already"):
        poster.post("b", "Hi")
    assert len(site.records) == 1


# ---- when it goes wrong

def test_a_refusal_is_plain_and_can_be_retried(site, poster):
    site.break_with = "refuse"
    with pytest.raises(CannotPost, match="Nothing was posted"):
        poster.post("a", "Hi")
    site.break_with = ""
    assert poster.post("a", "Hi") and len(site.records) == 1


def test_a_lost_answer_is_checked_and_found(site, poster):
    site.break_with = "silent"
    assert poster.post("a", "Hi").endswith(next(iter(site.records)))


def test_a_post_that_never_arrived_says_so_and_retries_once_only(site, poster):
    site.break_with = "vanish"
    with pytest.raises(CannotPost, match="doesn't look like"):
        poster.post("a", "Hi")
    site.break_with = ""
    poster.post("a", "Hi")
    assert len(site.records) == 1


def test_a_crash_while_sending_is_checked_before_trying_again(site, poster, monkeypatch):
    real = poster._note
    monkeypatch.setattr(poster, "_note", lambda entry: real(entry) if entry["status"] == "sending" else (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        poster.post("a", "Hi")
    monkeypatch.setattr(poster, "_note", real)
    poster.post("a", "Hi")
    assert len(site.records) == 1


def test_the_sign_in_token_never_follows_a_redirect(site, poster):
    site.break_with = "redirect"
    with pytest.raises(CannotPost):
        poster.post("a", "Hi")


def test_rate_limits_are_explained(site, poster):
    site.break_with = "limit"
    with pytest.raises(CannotPost, match="too many"):
        poster.post("a", "Hi")


@pytest.mark.parametrize("trouble", ["dark", "vanish"])
def test_words_that_may_have_gone_out_are_not_posted_from_another_draft(site, poster, trouble):
    site.break_with = trouble
    with pytest.raises(CannotPost):
        poster.post("a", "Hi")
    site.break_with = ""
    with pytest.raises(CannotPost, match="may already"):
        poster.post("b", "Hi")
    poster.post("a", "Hi")
    assert len(site.records) == 1


def test_posts_that_may_have_gone_out_count_toward_the_limit(site, poster):
    site.break_with = "vanish"
    for n in range(po.DAILY_LIMIT):
        with pytest.raises(CannotPost):
            poster.post(str(n), f"post {n}")
    site.break_with = ""
    with pytest.raises(CannotPost, match="limit"):
        poster.post("more", "one more")


def test_an_edited_retry_is_not_called_posted_when_the_old_words_went_out(site, poster):
    site.break_with = "dark"
    with pytest.raises(CannotPost, match="can't tell"):
        poster.post("a", "old words")
    site.break_with = ""
    for _ in range(2):
        with pytest.raises(CannotPost, match="earlier version"):
            poster.post("a", "new words")
    assert [r["text"] for r in site.records.values()] == ["old words"]


def test_the_off_switch_and_disconnect_admit_failure(poster, monkeypatch):
    def locked(*args, **kwargs):
        raise PermissionError("locked")
    with monkeypatch.context() as patch:
        patch.setattr(po.os, "replace", locked)
        with pytest.raises(CannotPost, match="still on"):
            poster.set_on(False)
    monkeypatch.setattr(poster._keys, "delete", locked)
    with pytest.raises(CannotPost, match="app-passwords"):
        poster.disconnect()
    assert not poster.is_on  # even so, nothing can be posted


# ---- signing in

@pytest.mark.parametrize("scope,word", [("com.atproto.access", "real password"), ("com.atproto.appPassPrivileged", "messages")])
def test_passwords_that_can_do_too_much_are_refused(site, tmp_path, scope, word):
    made, site.token = Poster(tmp_path, Bluesky(site.url), FakeKeys()), make_token(scope)
    with pytest.raises(CannotPost, match=word):
        made.connect("me", PASSWORD)
    assert not made.account and not made._keys.kept


@pytest.mark.parametrize("handle,password", [("me.bsky.social", "MyRealPassword1!"), ("", PASSWORD), ("me/../x", PASSWORD), ("me.bsky.social", "")])
def test_only_a_name_and_an_app_password_are_accepted(site, tmp_path, handle, password):
    made = Poster(tmp_path, Bluesky(site.url), FakeKeys())
    with pytest.raises(CannotPost):
        made.connect(handle, password)
    assert not site.calls and not made.account


def test_a_wrong_password_connects_nothing(site, tmp_path):
    made = Poster(tmp_path, Bluesky(site.url), FakeKeys())
    with pytest.raises(CannotPost, match="didn't accept"):
        made.connect("me", "aaaa-bbbb-cccc-dddd")
    assert not made.account and not made._keys.kept


def test_the_password_is_only_in_the_key_store(site, poster, tmp_path, caplog):
    site.break_with = "refuse"
    with pytest.raises(CannotPost):
        poster.post("a", "Hi")
    assert PASSWORD in poster._keys.kept.values() and PASSWORD not in caplog.text and TOKEN not in caplog.text
    assert not any(PASSWORD in p.read_text(encoding="utf-8") for p in tmp_path.iterdir())


@pytest.mark.parametrize("part", ["_save_settings", "_keys.save"])
def test_a_half_saved_connection_is_undone(site, tmp_path, monkeypatch, part):
    def fail(*args):
        raise OSError("full")
    made = Poster(tmp_path, Bluesky(site.url), FakeKeys())
    monkeypatch.setattr(*((made, part) if part == "_save_settings" else (made._keys, "save")), fail)
    with pytest.raises(CannotPost, match="isn't connected"):
        made.connect("me", PASSWORD)
    assert not made.account and not made._keys.kept


def test_disconnecting_forgets_the_password(site, poster):
    poster.disconnect()
    assert not poster.account and not poster._keys.kept
    with pytest.raises(CannotPost, match="Connect"):
        poster.post("a", "Hi")


def test_windows_key_storage_round_trip():
    from zib import keys
    name = f"Zib test {os.getpid()}"
    try:
        assert keys.load(name) == ""
        keys.save(name, "s\u00e9cret")
        assert keys.load(name) == "s\u00e9cret"
    finally:
        keys.delete(name)
    assert keys.load(name) == ""


# ---- the window

@pytest.fixture
def window(site, poster, tmp_path):
    from PySide6.QtWidgets import QApplication

    from zib.drafts import DraftsDialog
    app = QApplication.instance() or QApplication([])
    drafts = Drafts(tmp_path / "posts.json")
    drafts.add("cats", "", ["one", "two"])
    asked = []
    dialog = DraftsDialog(drafts, lambda text: None, poster, confirm=lambda text, account: asked.append((text, account)) or dialog.answer)
    dialog.answer, dialog.asked, dialog.drafts, dialog.app = True, asked, drafts, app
    dialog.show()
    yield dialog
    dialog.hide()


def settle(window):
    end = time.monotonic() + 10
    while window._is_posting and time.monotonic() < end:
        window.app.processEvents()
        time.sleep(0.01)
    assert not window._is_posting


def test_posting_asks_first_with_the_exact_words(site, window):
    window._text.setPlainText("final words")
    window._post.click()
    settle(window)
    assert window.asked == [("final words", "me.bsky.social")] and [r["text"] for r in site.records.values()] == ["final words"]
    posted = [d for d in window.drafts.all() if d.posted]
    assert [d.text for d in posted] == ["final words"] and not window._post.isEnabled() and "Posted" in window._list.currentItem().text()


def test_saying_no_posts_nothing(site, window):
    window.answer = False
    window._post.click()
    assert not site.calls and not window._is_posting


def test_a_failure_is_shown_and_keeps_the_draft(site, window):
    site.break_with = "refuse"
    window._post.click()
    settle(window)
    assert "Nothing was posted" in window._told.text() and window._post.isEnabled() and not any(d.posted for d in window.drafts.all())


def test_problems_are_shown_before_asking(window):
    window._text.setPlainText("see [link]")
    window._post.click()
    assert not window.asked and "[link]" in window._told.text()


def test_an_edit_made_while_posting_is_not_lost(site, window):
    window._post.click()
    window._text.setPlainText("typed meanwhile")
    settle(window)
    assert "typed meanwhile" in [d.text for d in window.drafts.all()] and len(window.drafts.all()) == 2


def test_no_key_press_can_reach_the_post_buttons(window):
    """Zib and Claude can press keys, so only a mouse click may post."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from zib.connect import ConfirmPost
    assert window._post.focusPolicy() == Qt.NoFocus and not window._post.shortcut().toString()
    for keys in ([Qt.Key_Return], [Qt.Key_Tab, Qt.Key_Return], [Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Space], [Qt.Key_Right, Qt.Key_Space]):
        box = ConfirmPost("words", "me.bsky.social")
        box.show()
        for key in keys:
            QTest.keyClick(window.app.focusWidget() or box, key)
        assert box.result() != box.DialogCode.Accepted
        box.close()


def test_the_connect_window_stays_until_the_check_is_done(site, tmp_path):
    import gc

    from PySide6.QtWidgets import QApplication

    from zib.connect import ConnectDialog
    app, site.wait = QApplication.instance() or QApplication([]), 0.3
    made = Poster(tmp_path, Bluesky(site.url), FakeKeys())
    box = ConnectDialog(made)
    box._name.setText("me")
    box._password.setText(PASSWORD)
    box.show()
    box._connect()
    box.reject()
    assert not box.close() and box.isVisible()
    end = time.monotonic() + 10
    while box.isVisible() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert not box.isVisible() and box.result() == box.DialogCode.Accepted and made.account == "me.bsky.social"
    del box
    gc.collect()
    app.processEvents()
