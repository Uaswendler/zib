import contextlib
import json
from datetime import datetime

import pytest

from zib import brain, careful
from zib.claude import Request
from zib.memory import Memory
from zib.persona import with_mood


def said(*texts):
    roles = ("user", "assistant")
    return tuple({"role": roles[(len(texts) - 1 - i) % 2], "content": text} for i, text in enumerate(texts))


@pytest.mark.parametrize("kind, words", [
    ("do", "you're ugly"), ("do", "I had a rough day at work"), ("do", "what's 12 times 12?"), ("screen", "hey, how are you?"),
    ("clip", "what's my dog called?"), ("security", "tell me a joke"), ("errand", "good night"), ("code", "I love you")])
def test_small_talk_never_becomes_an_action(kind, words):
    assert not careful.is_asked_for(kind, said(words))


@pytest.mark.parametrize("kind, words", [
    ("do", "open spotify"), ("do", "fire up chrome"), ("do", "can you mute this thing"), ("do", "google how to boil an egg"),
    ("remind", "set an alarm for 9pm"), ("remind", "ping me at 6 to call mom"), ("look", "how's my hair?"), ("readscreen", "what am I looking at?"),
    ("clip", "what did I just copy?"), ("security", "am I being hacked?"), ("errand", "what does example.com say?"),
    ("screen", "turn on dark mode in settings"), ("ask", "who won last night?"), ("code", "write me a snake game"), ("duet", "any new emails?")])
def test_real_requests_get_through(kind, words):
    assert careful.is_asked_for(kind, said(words))


def test_yes_counts_what_was_offered():
    assert careful.is_asked_for("do", said("I'm bored", "Want me to open Spotify?", "yeah go on"))
    assert not careful.is_asked_for("do", said("I'm bored", "Same.", "yeah"))


AFTERNOON = datetime(2026, 12, 30, 14, 0)
KEPT = "in 5 hours"  # what the model said


@pytest.mark.parametrize("words, when", [
    ("set an alarm for 9pm", "at 9pm"), ("at 9 p.m. remind me to eat", "at 9pm"), ("wake me at 7:30 am", "at 7:30am"),
    ("ping me at 6 to call mom", "at 6pm"), ("remind me at 1", "at 1am"), ("remind me tonight at 9", "at 9pm"), ("at 6 in the evening, the gym", "at 6pm"),
    ("remind me at 21:00", "at 21:00"), ("remind me tomorrow at 9am to run", "tomorrow at 9am"), ("at 9am tomorrow", "tomorrow at 9am"),
    ("timer for 10 minutes", "in 10 minute"), ("10 minute timer", "in 10 minute"), ("remind me in half an hour", "in 30 minutes"), ("nudge me in an hour", "in 1 hour"),
    ("remind me at 9pm to pack for tomorrow", "at 9pm"),
    ("remind me later", KEPT), ("remind me to book a table for 4 people", KEPT), ("remind me at 5pm about the 7pm dinner", KEPT),
    ("in 1.5 hours", KEPT), ("in an hour and a half", KEPT), ("remind me to buy a second monitor", KEPT), ("wait a minute, remind me to stretch later", KEPT),
    ("Friday at 5pm", KEPT), ("in 2 days at 9am", KEPT), ("the day after tomorrow at 9am", KEPT), ("tomorrow at 6", KEPT)])
def test_reminders_use_the_time_the_user_said(words, when):
    fixed = careful.with_their_time(Request("remind", f"{KEPT} | the thing"), said(words), AFTERNOON)
    assert fixed.text == f"{when} | the thing"


@pytest.mark.parametrize("mood", [-0.9, -0.5, 0, 0.5, 0.9])
def test_his_own_mood_is_not_the_users_words(mood):
    history = said(with_mood("you're ugly", mood))
    assert not any(careful.is_asked_for(kind, history) for kind in careful._ASKS)


@pytest.mark.parametrize("kind, words", [
    ("do", "exit chrome"), ("do", "kill notepad"), ("do", "lower the sound"), ("do", "hit enter"), ("do", "put some music on"), ("do", "scroll down"),
    ("remind", "ping me at noon"), ("remind", "don't let me miss the oven"), ("look", "what color is my shirt"), ("readscreen", "what's wrong with it"),
    ("ask", "give me the headlines"), ("code", "automate my backups"), ("screen", "empty the recycle bin"), ("duet", "did anyone message me"),
    ("security", "is someone watching me")])
def test_everyday_wording_gets_through(kind, words):
    assert careful.is_asked_for(kind, said(words))


def _brain_says(monkeypatch, text):
    sent = []
    lines = [json.dumps({"message": {"content": text}}).encode()]
    monkeypatch.setattr(brain, "_post", lambda body: sent.append(body) or contextlib.nullcontext(lines))
    return sent


def test_a_small_brain_is_held_back_and_the_big_one_is_not(monkeypatch):
    sent = _brain_says(monkeypatch, "Rude. [DO: close | Notepad]")
    monkeypatch.setattr(careful, "IS_ON", True)
    assert list(brain.reply(Memory(), said("you're ugly"))) == ["Rude."]
    assert careful.HINT in sent[0]["messages"][0]["content"]
    monkeypatch.setattr(careful, "IS_ON", False)
    assert list(brain.reply(Memory(), said("you're ugly")))[1] == Request("do", "close | Notepad")
    assert careful.HINT not in sent[1]["messages"][0]["content"] and sent[1]["options"]["temperature"] == 0.9


def test_a_small_brain_still_does_what_was_asked(monkeypatch):
    _brain_says(monkeypatch, "Fine. [REMIND: in 1 hour | wake up]")
    monkeypatch.setattr(careful, "IS_ON", True)
    assert list(brain.reply(Memory(), said("set an alarm for 9pm")))[1] == Request("remind", "at 9pm | wake up")


def test_an_answer_that_was_only_an_unasked_action_is_not_silence(monkeypatch):
    _brain_says(monkeypatch, "[DO: close | Notepad]")
    monkeypatch.setattr(careful, "IS_ON", True)
    assert list(brain.reply(Memory(), said("you're ugly"))) == [careful.UNASKED_LINE]
