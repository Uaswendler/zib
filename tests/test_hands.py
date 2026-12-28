import pytest

from zib import hands
from zib.hands import CannotDo, Hands, best_match, names_target, was_asked_for, website_url


@pytest.fixture
def pressed(monkeypatch):
    keys = []
    monkeypatch.setattr(hands, "_press", lambda *k: keys.append(k))
    return keys


def test_app_names_match_loosely_but_not_wildly():
    names = ["Google Chrome", "Steam Support Center", "Steam", "Unity Hub", "Unity"]
    assert best_match("chrome", names) == "Google Chrome"
    assert best_match("steam", names) == "Steam"
    assert best_match("unity hub", names) == "Unity Hub"
    assert best_match("gogle chrome", names) == "Google Chrome"
    assert best_match("photoshop", names) is None
    assert best_match("", names) is None


@pytest.mark.parametrize("bad", ["file:///C:/x", "C:\\Windows", "javascript:alert(1)", "ms-settings:x", "calc.exe & del", ""])
def test_only_real_web_addresses_open(bad):
    with pytest.raises(CannotDo):
        website_url(bad)


def test_web_addresses_become_https():
    assert website_url("http://youtube.com") == "https://youtube.com"
    assert website_url("bbc.co.uk/news") == "https://bbc.co.uk/news"


def test_volume_and_media(pressed):
    Hands().do("volume | 40")
    assert len(pressed) == 50 + 20
    pressed.clear()
    Hands().do("media | next")
    assert pressed == [(0xB0,)]


def test_search_text_cannot_break_out_of_the_address(monkeypatch):
    opened = []
    monkeypatch.setattr(hands, "_open", opened.append)
    Hands().do("search | cats & dogs?x=1")
    assert opened == ["https://www.google.com/search?q=cats+%26+dogs%3Fx%3D1"]


@pytest.mark.parametrize("program,process_id", [("cmd.exe", 1), ("notepad.exe", None)])
def test_never_types_into_command_windows_or_itself(monkeypatch, pressed, program, process_id):
    import os
    monkeypatch.setattr(hands, "_foreground_program", lambda: (process_id or os.getpid(), program))
    for action in ("type | hello", "press | enter"):
        with pytest.raises(CannotDo):
            Hands().do(action)
    assert pressed == []


@pytest.mark.parametrize("bad", ["format | c", "press | win+r", "volume | loud", "media | explode", ""])
def test_unknown_actions_are_refused(monkeypatch, pressed, bad):
    monkeypatch.setattr(hands, "_check_target", lambda: None)
    with pytest.raises(CannotDo):
        Hands().do(bad)
    assert pressed == []


@pytest.mark.parametrize("action,said,is_allowed", [
    ("volume | mute", "You suck.", False),
    ("type | I hate pepperoni", "Do you like pizza?", False),
    ("media | pause", "Tell me a joke.", False),
    ("site | youtube.com", "I'm bored.", False),
    ("volume | down", "turn it down", True),
    ("app | Chrome", "Open Chrome and mute the sound", True),
    ("site | reddit.com", "go to reddit", True),
    ("close | Notepad", "that was disclosed", False),
    ("format | c", "format c", False),
])
def test_actions_need_the_users_own_words(action, said, is_allowed):
    assert was_asked_for(action, said) is is_allowed


@pytest.mark.parametrize("action,said,is_named", [
    ("site | https://www.reddit.com", "go to reddit", True),
    ("site | evil.com", "open it", False),
    ("app | Google Chrome", "open chrome", True),
    ("app | Steam", "open that", False),
    ("type | hello everyone", "type hello everyone", True),
    ("type | del everything now", "type hello", False),
    ("youtube | cat videos", "look up cat videos on YouTube", True),
    ("volume | up", "turn it up", True),
])
def test_the_user_has_to_name_the_target(action, said, is_named):
    assert names_target(action, said) is is_named
