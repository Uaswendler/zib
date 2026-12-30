import json
import os
import time
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from zib import brain
from zib import posts as ps
from zib.posts import Ask, Drafts, Posts, parse_request


@pytest.fixture
def desk(tmp_path):
    return make(tmp_path)


def make(tmp_path, write=None):
    said, asked, shown = [], [], []

    def default(topic, site, limit, examples):
        asked.append((topic, site, limit, examples))
        return ["First version.", "Second version.", "Third version."]
    drafts = Drafts(tmp_path / "posts.json")
    posts = Posts(drafts, write or default, said.append, lambda: shown.append(1))
    posts.said, posts.asked, posts.shown, posts.drafts = said, asked, shown, drafts
    return posts


# ---- what counts as asking

@pytest.mark.parametrize("text,topic,site", [
    ("draft a post about my new game", "my new game", ""), ("Zib, write a tweet about the sale", "the sale", "X"),
    ("can you write me an Instagram caption about our picnic?", "our picnic", "Instagram"), ("draft a post for LinkedIn about my new job", "my new job", "LinkedIn"),
    ("draft a post about my new game for Twitter", "my new game", "X"), ("draft a post on x about cats", "cats", "X"),
    ("give me three Facebook posts about the bake sale", "the bake sale", "Facebook"), ("I need a post about Friday's stream", "Friday's stream", ""),
    ("write a social media post saying we are closed Monday", "saying we are closed Monday", ""), ("draft something for TikTok about my dog", "my dog", "TikTok"),
    ("make a funny short post about Mondays", "Mondays", ""), ("draft a post", "", ""), ("write a tweet", "", "X"),
    ("draft 3 posts about cats", "cats", ""), ("draft me a post for my Facebook page about the yard sale", "the yard sale", "Facebook"), ("tweet about my game", "my game", "X"), ("tweet that I'm live now", "I'm live now", "X"),
    ("write something about cats for Instagram", "cats", "Instagram"), ("help me write a post about cats", "cats", ""),
    ("write a Facebook status about cats", "cats", "Facebook"), ("write a tweet to promote my game", "to promote my game", "X"),
    ("write a post about moving to Threads", "moving to Threads", ""), ("draft a post about our switch to Instagram", "our switch to Instagram", ""),
    ("draft a post about cats, please", "cats", ""), ("write a tweet about cats for me", "cats", "X")])
def test_requests(text, topic, site):
    assert parse_request(text) == Ask(topic, site)


@pytest.mark.parametrize("text", [
    "what's a good post?", "don't draft a post about work", "did you write a post?", "write a program that makes posts", "write a blog post about cats",
    "write a post-it note", "write to the post office", "draft an email to Bob", "I saw a post about cats", "open Instagram", "read the post on my screen",
    "make a job post", "remind me to write a post about cats", "post", "",
    "write a post in Python", "write something on the whiteboard", "make something for dinner", "do the post install step", "make a post request to the server",
    "give me a status update on the scan", "give me a status update", "I need the post", "did the post come", "post that picture to Bob",
    "send that to Bob", "read me the second one", "that tweet about cats was funny"])
def test_everything_else_is_left_to_the_model(desk, text):
    assert parse_request(text) is None and desk.hear(text) is None and not desk.asked


# ---- drafting

def test_drafts_are_written_saved_and_the_first_is_read(desk):
    answer = desk.hear("draft a tweet about my new game")
    assert desk.asked == [("my new game", "X", 280, ())]
    assert desk.said == [ps.WORKING_LINE] and "First version." in answer and "Second" not in answer
    assert [d.text for d in desk.drafts.all()] == ["First version.", "Second version.", "Third version."]
    assert not any(d.is_ready for d in desk.drafts.all())


def test_without_a_topic_he_asks_and_the_next_words_are_it(desk):
    assert desk.hear("draft an Instagram post") == ps.ABOUT_LINE and not desk.asked
    desk.hear("about my cat.")
    assert desk.asked[0][:2] == ("my cat", "Instagram")
    assert desk.hear("nice weather") is None


def test_the_question_can_be_called_off_and_runs_out(desk, monkeypatch):
    desk.hear("draft a post")
    assert desk.hear("never mind") == ps.CANCELLED_LINE and desk.hear("hello") is None
    desk.hear("draft a post")
    later = time.monotonic() + ps.TOPIC_WAIT_SECONDS + 1
    monkeypatch.setattr(ps.time, "monotonic", lambda: later)
    assert desk.hear("nice weather") is None and not desk.asked


def test_approved_posts_teach_him_the_style_and_nothing_else_does(desk):
    desk.hear("draft a post about cats")
    chosen = desk.drafts.all()[1]
    desk.drafts.keep(replace(chosen, text="My edited cat post", is_ready=True))
    desk.hear("draft a post about dogs")
    assert desk.asked[1][3] == ("My edited cat post",)


@pytest.mark.parametrize("result", [[], ["", "  "], OSError("down"), ValueError("bad")])
def test_a_failure_is_admitted_and_saves_nothing(tmp_path, result):
    def write(*args):
        if isinstance(result, Exception):
            raise result
        return result
    desk = make(tmp_path, write)
    assert desk.hear("draft a post about cats") == ps.BROKE_LINE and desk.drafts.all() == ()


def test_drafts_too_long_for_the_site_are_dropped_unless_all_are(tmp_path):
    desk = make(tmp_path, lambda *a: ["a" * 300, "short"])
    desk.hear("draft a tweet about cats")
    assert [d.text for d in desk.drafts.all()] == ["short"]
    desk = make(tmp_path / "b", lambda *a: ["a" * 300])
    assert ps.TOO_LONG_LINE in desk.hear("draft a tweet about cats") and len(desk.drafts.all()) == 1


def test_asking_him_to_post_never_claims_he_did(desk):
    for text in ("post it on Instagram", "publish the second draft", "post that", "tweet it", "can you post it for me", "post the second one",
                 "send that tweet", "go ahead and post my tweet about cats", "share the post about cats on Facebook"):
        assert desk.hear(text) == ps.NO_POSTING_LINE
    assert ps.NO_POSTING_LINE in desk.hear("post a tweet about cats")


def test_showing_and_reading_drafts(desk):
    assert desk.hear("show me my drafts") == ps.NONE_LINE and not desk.shown
    desk.hear("draft a post about cats")
    assert desk.hear("read the second draft").endswith("Second version.")
    assert desk.hear("read me the next one") is None
    assert desk.hear("read the fifth draft") == ps.NO_SUCH_LINE
    assert desk.hear("open my drafts") == ps.SHOWING_LINE and desk.shown


def test_gaps_hashtags_and_emoji_are_not_read_out_raw():
    assert ps._aloud("Play it here: [link] \U0001f431 #games") == "Play it here: blank for the link"


@pytest.mark.parametrize("text", ["show me the drafts you wrote", "what are my drafts", "show my draft posts", "list my drafts please"])
def test_other_ways_to_ask_for_the_list(desk, text):
    desk.hear("draft a post about cats")
    assert desk.hear(text) == ps.SHOWING_LINE


def test_one_means_a_draft_only_right_after_drafting(desk, monkeypatch):
    desk.hear("draft a post about cats")
    assert desk.hear("read me the second one") == "Second version."
    later = time.monotonic() + ps.RECENT_SECONDS + 1
    monkeypatch.setattr(ps.time, "monotonic", lambda: later)
    assert desk.hear("read me the second one") is None and desk.hear("read me the second draft") == "Second version."


@pytest.mark.parametrize("text", ["what time is it", "yes", "open Spotify", "is it raining?", "block Steam from the internet", "remind me at nine to eat"])
def test_a_question_or_command_is_not_taken_as_the_topic(desk, text):
    desk.hear("draft a post")
    assert desk.hear(text) is None and not desk.asked


@pytest.mark.parametrize("text", ["never mind that", "forget about it", "actually, no thanks", "don't bother"])
def test_more_ways_to_call_it_off(desk, text):
    desk.hear("draft a post")
    assert desk.hear(text) == ps.CANCELLED_LINE and not desk.asked


def test_words_meant_for_claude_end_the_question(desk):
    desk.hear("draft a post")
    assert desk.hear("tell Claude hi", "Told Claude.") == "Told Claude."
    assert desk.hear("my cat") is None and not desk.asked


def test_a_locked_drafts_file_is_admitted(desk, monkeypatch):
    def locked(*args):
        raise PermissionError("locked")
    monkeypatch.setattr(desk.drafts, "all", locked)
    assert desk.hear("show my drafts") == ps.FILE_LINE


def test_the_list_refuses_to_grow_forever_rather_than_delete(desk, monkeypatch):
    monkeypatch.setattr(ps, "MAX_DRAFTS", 3)
    desk.hear("draft a post about cats")
    assert desk.hear("draft a post about dogs") == ps.FULL_LINE and len(desk.drafts.all()) == 3 and len(desk.asked) == 1


# ---- keeping them

def test_drafts_survive_a_restart_and_change_by_id(tmp_path):
    drafts = Drafts(tmp_path / "posts.json")
    one, two = drafts.add("cats", "X", ["caf\u00e9 \U0001f431", "b"])
    drafts.keep(replace(two, text="edited", is_ready=True))
    drafts.remove(one.id)
    drafts.remove("nope")
    again = Drafts(tmp_path / "posts.json").all()
    assert [(d.text, d.is_ready, d.site) for d in again] == [("edited", True, "X")]


def test_a_broken_file_is_set_aside_not_overwritten(tmp_path):
    path = tmp_path / "posts.json"
    path.write_text("{nope", encoding="utf-8")
    drafts = Drafts(path)
    assert drafts.all() == ()
    drafts.add("cats", "", ["a"])
    assert [p.read_text(encoding="utf-8") for p in tmp_path.glob("posts.broken-*")] == ["{nope"]
    path.write_text(json.dumps([{"id": 5}, "x", {"id": "a", "text": "ok", "extra": 1}]), encoding="utf-8")
    assert [d.text for d in drafts.all()] == ["ok"]


def test_damaged_entries_are_copied_aside_before_the_file_is_rewritten(tmp_path):
    path = tmp_path / "posts.json"
    path.write_text(json.dumps([{"id": "a", "text": "keep"}, {"id": "b", "txt": "user words"}]), encoding="utf-8")
    drafts = Drafts(path)
    drafts.all()
    assert not list(tmp_path.glob("posts.broken-*"))
    drafts.add("cats", "", ["new"])
    drafts.add("cats", "", ["newer"])
    copies = list(tmp_path.glob("posts.broken-*"))
    assert len(copies) == 1 and "user words" in copies[0].read_text(encoding="utf-8")
    assert [d.text for d in drafts.all()] == ["keep", "new", "newer"]


# ---- the model's part

def answer_with(monkeypatch, content):
    sent = []

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): ...
        def read(self): return json.dumps({"message": {"content": content}}).encode()
    monkeypatch.setattr(brain, "_post", lambda body: sent.append(body) or Reply())
    return sent


def test_the_model_gets_the_rules_but_none_of_his_character_or_memories(monkeypatch):
    sent = answer_with(monkeypatch, json.dumps({"posts": [" One. ", "One.", "", 5, "Two #fun"]}))
    assert brain.draft_posts("my new game", "X", 280, ("Old post",)) == ["One.", "Two #fun"]
    words = json.dumps(sent[0]["messages"])
    assert "my new game" in words and "280" in words and "Old post" in words
    assert "fuck" not in words and "memories" not in words.lower()


def test_a_garbled_answer_is_an_error_not_a_post(monkeypatch):
    for content in ("sorry, no", "[]", '{"posts": "x"}'):
        answer_with(monkeypatch, content)
        with pytest.raises(ValueError):
            brain.draft_posts("cats", "", 0, ())


# ---- the window

@pytest.fixture
def window(tmp_path):
    from PySide6.QtWidgets import QApplication

    from zib.drafts import DraftsDialog
    app = QApplication.instance() or QApplication([])
    drafts = Drafts(tmp_path / "posts.json")
    drafts.add("cats", "X", ["one", "two"])
    dialog = DraftsDialog(drafts, app.clipboard().setText)
    dialog.drafts, dialog.app = drafts, app
    dialog.show()
    yield dialog
    dialog.hide()


def texts(window):
    return sorted(d.text for d in window.drafts.all())


def test_edits_are_kept_when_moving_on_or_closing(window):
    window._list.setCurrentRow(0)
    window._text.setPlainText("edited")
    window._list.setCurrentRow(1)
    window._text.setPlainText("also edited")
    window.close()
    assert texts(window) == ["also edited", "edited"]


def test_approving_saves_the_edit_marks_it_and_copies_it(window):
    window._list.setCurrentRow(0)
    window._text.setPlainText("final words")
    window._approve.click()
    ready = [d for d in window.drafts.all() if d.is_ready]
    assert [d.text for d in ready] == ["final words"] == [window.app.clipboard().text()]


def test_deleting_removes_only_that_one(window):
    window._list.setCurrentRow(0)
    gone = window._selected().text
    window._delete.click()
    assert len(texts(window)) == 1 and gone not in texts(window)
    window._delete.click()
    assert texts(window) == [] and not window._approve.isEnabled() and window._text.toPlainText() == ""


def test_it_counts_letters_against_the_sites_limit(window):
    window._list.setCurrentRow(0)
    window._text.setPlainText("a" * 281)
    assert "281" in window._count.text() and "280" in window._count.text() and "too long" in window._count.text()


def test_an_emptied_box_never_blanks_a_saved_draft(window):
    window._list.setCurrentRow(0)
    window._text.setPlainText("  ")
    window.close()
    assert texts(window) == ["one", "two"]


def lock(window, monkeypatch):
    def locked(*args):
        raise PermissionError("locked")
    monkeypatch.setattr(window.drafts, "_save", locked)


def test_a_failed_save_stays_on_the_draft_and_deletes_nothing_else(window, monkeypatch):
    window._list.setCurrentRow(0)
    first = window._shown.id
    window._text.setPlainText("precious edit")
    with monkeypatch.context() as patch:
        lock(window, patch)
        window._list.setCurrentRow(1)
        assert window._list.currentRow() == 0 and window._text.toPlainText() == "precious edit" and window._told.text()
        window._delete.click()
        window.reload()
        assert window._shown.id == first and window._text.toPlainText() == "precious edit"
    window._list.setCurrentRow(1)
    assert texts(window) == ["one", "precious edit"]


def test_a_failed_approval_copies_nothing(window, monkeypatch):
    window.app.clipboard().setText("old")
    lock(window, monkeypatch)
    window._approve.click()
    assert window.app.clipboard().text() == "old" and window._told.text() and not any(d.is_ready for d in window.drafts.all())


def test_closing_with_an_unsaved_edit_warns_once_then_closes(window, monkeypatch):
    window._text.setPlainText("precious edit")
    lock(window, monkeypatch)
    assert not window.close() and window.isVisible() and "again" in window._told.text()
    assert window.close() and not window.isVisible()


def test_an_edit_survives_the_file_vanishing(window):
    window._text.setPlainText("precious edit")
    window.drafts._path.unlink()
    window.close()
    assert texts(window) == ["precious edit"]


# ---- what his ears make of it

@pytest.mark.parametrize("text,topic,site", [
    ("It's a draft of post about my new game", "my new game", ""), ("to draft a post about my new game", "my new game", ""),
    ("Drafted post about my new game", "my new game", ""), ("It's a drafted tweet about my cat", "my cat", "X"),
    ("It's a draft a tweet about my cat", "my cat", "X"), ("a draft a post about my new game", "my new game", ""),
    ("Drafted post", "", ""), ("draft or post", "", ""), ("and draft a tweet about my cat.", "my cat", "X"), ("to write an Instagram post about the weekend.", "the weekend", "Instagram"), ("is a writing Instagram post about the weekend", "the weekend", "Instagram")])
def test_common_mishearings_still_count(text, topic, site):
    assert parse_request(text) == Ask(topic, site)


@pytest.mark.parametrize("text", ["to show my drafts", "to show my drafts.", "It's show my drafts"])
def test_a_misheard_request_for_the_list(desk, text):
    desk.hear("draft a post about cats")
    assert desk.hear(text) == ps.SHOWING_LINE


@pytest.mark.parametrize("text", [
    "It's a draft post about cats and I hate it", "I drafted a post about cats", "the draft of the post was bad", "is it a draft or a final post",
    "it's a post about cats", "he is writing a post about cats", "there's a draft in here"])
def test_talk_about_drafts_is_not_a_misheard_request(desk, text):
    assert desk.hear(text) is None and not desk.asked
