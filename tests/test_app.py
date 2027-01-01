import os
import threading
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
import pytest
from PySide6.QtCore import QAbstractNativeEventFilter
from PySide6.QtWidgets import QApplication

from zib import app as app_module
from zib.ears import BLOCK, Ears


class FakeEars:
    def __init__(self, on_text, is_blocked, on_level, on_start, is_careful):
        self.is_open = False

    def start(self): ...
    def close(self): ...

    def set_open(self, is_open):
        self.is_open = is_open


class FakeVoice:
    is_busy = is_muted = is_quiet = has_sounded = False
    turn, kept = 0, ()

    def __init__(self, on_sentence, on_level):
        self.said = []

    def start(self): ...

    def say(self, text, keep=False, on_sound=None):
        self.said.append(text)
        if on_sound:
            on_sound([0.1])
        if keep and self.is_quiet:
            self.kept += (text,)

    def end_quiet(self):
        self.is_quiet, kept, self.kept = False, self.kept, ()
        return kept

    def hush(self): ...
    def close(self): ...


class FakeHotkeys(QAbstractNativeEventFilter):
    def __init__(self, hwnd):
        super().__init__()
        self.bound = {}

    def add(self, combo, action):
        self.bound[combo] = action
        return True

    def add_first(self, combos, action):
        self.bound[combos[0]] = action
        return combos[0]

    def close(self):
        self.bound = {}

    def nativeEventFilter(self, event_type, message):
        return False, 0


@pytest.fixture
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def make_zib(qt, tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "Ears", FakeEars)
    monkeypatch.setattr(app_module, "Voice", FakeVoice)
    monkeypatch.setattr(app_module, "Hotkeys", FakeHotkeys)
    monkeypatch.setattr(app_module, "MEMORY_FILE", tmp_path / "m.json")
    monkeypatch.setattr(app_module.server, "start", lambda: None)
    monkeypatch.setattr(app_module.server, "unload_model", lambda: None)
    monkeypatch.setattr(app_module.Mind, "start", lambda self: None)
    return lambda: app_module.Zib(qt)


def wait_until(qt, is_done):
    deadline = time.monotonic() + 5
    while not is_done() and time.monotonic() < deadline:
        qt.processEvents()
        time.sleep(0.01)
    assert is_done()


def test_microphone_turned_off_stays_off_after_a_nap(qt, make_zib):
    zib = make_zib()
    wait_until(qt, lambda: zib.ears.is_open)
    zib._toggle_mic()
    zib._toggle_nap()
    zib._typed("wake up")
    assert zib.face.state == "idle"
    assert not zib.ears.is_open


def test_nap_closes_the_microphone_and_waking_reopens_it(qt, make_zib):
    zib = make_zib()
    wait_until(qt, lambda: zib.ears.is_open)
    zib._toggle_nap()
    assert not zib.ears.is_open
    zib._toggle_nap()
    assert zib.ears.is_open


def test_quitting_while_starting_still_stops_the_server(qt, make_zib, monkeypatch):
    release, stopped, server = threading.Event(), [], object()

    def slow_start():
        release.wait(5)
        return server

    monkeypatch.setattr(app_module.server, "start", slow_start)
    monkeypatch.setattr(app_module.server, "stop", stopped.append)
    zib = make_zib()
    zib.quit()
    release.set()
    wait_until(qt, lambda: stopped == [server])
    qt.processEvents()
    assert not zib.ears.is_open


def test_speech_finished_after_the_microphone_closes_is_dropped(monkeypatch):
    heard, started, release = [], threading.Event(), threading.Event()
    ears = Ears(heard.append, lambda: False)
    ears._stream = type("Stream", (), {"close": lambda self: None})()

    def slow_transcribe(audio):
        started.set()
        release.wait(5)
        return "secret"

    monkeypatch.setattr(ears, "transcribe", slow_transcribe)
    loud, quiet = np.full((BLOCK, 1), 0.1, np.float32), np.zeros((BLOCK, 1), np.float32)
    for block in [quiet] * 15 + [loud] * 30 + [quiet] * 30:
        ears._capture(block, 0, 0, 0)
    ears._thread.start()
    assert started.wait(5)
    ears.set_open(False)
    release.set()
    ears._stop.set()
    ears._thread.join(5)
    assert heard == []


@pytest.mark.parametrize("said,is_stopped", [("stop", True), ("Please stop!", True), ("Zib, stop it now", True), ("stop the music", False)])
def test_stop_works_without_zibs_name_long_after_the_last_chat(qt, make_zib, monkeypatch, said, is_stopped):
    zib = make_zib()
    wait_until(qt, lambda: zib.ears.is_open)
    monkeypatch.setattr(zib.mind, "seconds_since_chat", lambda: 9999)
    stops = []
    zib.claude.is_busy, zib.claude.kind = True, "screen"
    monkeypatch.setattr(zib.claude, "stop", lambda: stops.append(1))
    zib._heard(said)
    assert bool(stops) is is_stopped


def test_clicking_zib_or_napping_takes_the_mouse_back(qt, make_zib, monkeypatch):
    zib = make_zib()
    wait_until(qt, lambda: zib.ears.is_open)
    stops = []
    zib.claude.is_busy, zib.claude.kind = True, "screen"
    monkeypatch.setattr(zib.claude, "stop", lambda: stops.append(1))
    zib._poked()
    zib._toggle_nap()
    assert len(stops) == 2


def run_ears(blocks, transcribe, **callbacks):
    heard = []
    ears = Ears(heard.append, lambda: False, **callbacks)
    ears.transcribe = transcribe
    for block in blocks:
        ears._capture(block, 0, 0, 0)
    ears._thread.start()
    deadline = time.monotonic() + 5
    while not ears._blocks.empty() and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)
    ears.close()
    ears._thread.join(5)
    return heard


LOUD, QUIET = np.full((BLOCK, 1), 0.1, np.float32), np.zeros((BLOCK, 1), np.float32)


def test_yes_is_not_accepted_until_a_longer_pause():
    blocks = [QUIET] * 15 + [LOUD] * 20 + [QUIET] * 16 + [LOUD] * 20 + [QUIET] * 40
    texts = lambda: iter(["Yes.", "Yes. Actually no."])
    careful, quick = texts(), texts()
    assert run_ears(blocks, lambda audio: next(careful), is_careful=lambda: True) == ["Yes. Actually no."]
    assert run_ears(blocks, lambda audio: next(quick))[0] == "Yes."


def test_noise_that_cut_zib_off_tells_him_to_carry_on():
    assert run_ears([QUIET] * 15 + [LOUD] * 20 + [QUIET] * 40, lambda audio: "", on_start=lambda: True) == [""]


def _ready_zib(qt, make_zib):
    zib = make_zib()
    wait_until(qt, lambda: zib._is_ready)
    if zib._game_timer:
        zib._game_timer.stop()  # drive _check_gaming by hand in the test
    return zib


def test_auto_naps_when_a_game_fills_the_screen_then_wakes_after(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    playing = [True]
    monkeypatch.setattr(app_module.gaming, "game_in_front", lambda: playing[0])
    for _ in range(app_module.GAME_POLLS_BEFORE_NAP):
        zib._check_gaming()
    assert zib.face.state == "nap" and not zib.ears.is_open
    playing[0] = False
    zib._check_gaming()
    assert zib.face.state == "idle" and zib.ears.is_open


def test_a_brief_flash_of_fullscreen_does_not_nap_him(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    monkeypatch.setattr(app_module.gaming, "game_in_front", lambda: True)
    zib._check_gaming()  # only one poll; threshold is higher
    assert zib.face.state == "idle"


def test_a_manual_nap_is_left_alone_when_a_game_ends(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    monkeypatch.setattr(app_module.gaming, "game_in_front", lambda: False)
    zib._nap_pressed()
    assert zib.face.state == "nap"
    zib._check_gaming()
    assert zib.face.state == "nap"  # he didn't nap himself, so he won't wake himself


def test_auto_nap_off_never_naps(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    zib._auto_nap_games = False
    monkeypatch.setattr(app_module.gaming, "game_in_front", lambda: True)
    for _ in range(5):
        zib._check_gaming()
    assert zib.face.state == "idle"


def test_talking_during_a_game_keeps_him_awake(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    monkeypatch.setattr(app_module.gaming, "game_in_front", lambda: True)
    for _ in range(app_module.GAME_POLLS_BEFORE_NAP):
        zib._check_gaming()
    assert zib.face.state == "nap"
    zib._typed("hey you")  # user wants him mid-game
    assert zib.face.state == "idle"
    for _ in range(5):
        zib._check_gaming()  # game still fullscreen, but he must not re-nap
    assert zib.face.state == "idle"


def test_screen_sight_toggle_flips_the_switch_and_the_indicator(qt, make_zib):
    zib = _ready_zib(qt, make_zib)
    assert not zib.screen.is_on and not zib.face.watches
    zib._toggle_screen_sight()
    assert zib.screen.is_on and zib.face.watches
    zib._toggle_screen_sight()
    assert not zib.screen.is_on and not zib.face.watches


def test_summon_grabs_attention_and_reopens_the_mic(qt, make_zib):
    zib = make_zib()
    wait_until(qt, lambda: zib.ears.is_open)
    zib._toggle_mic()
    assert not zib.ears.is_open
    zib._summon()
    assert zib.ears.is_open  # summoning opens the mic so you can talk right away


def test_the_summon_and_mute_hotkeys_are_registered(qt, make_zib):
    zib = make_zib()
    assert zib.hotkeys.bound["ctrl+alt+z"] == zib._summon
    assert zib.hotkeys.bound["ctrl+alt+k"] == zib._toggle_mic
    assert zib.summon_key == "ctrl+alt+z" and zib.mute_key == "ctrl+alt+k"


@pytest.mark.parametrize("is_shared", [True, False])
def test_quitting_leaves_a_shared_brain_loaded(qt, make_zib, monkeypatch, is_shared):
    unloaded, closed = [], []
    monkeypatch.setattr(app_module.server, "unload_model", lambda: unloaded.append(1))
    monkeypatch.setattr(app_module.server, "is_shared", lambda: is_shared)
    zib = make_zib()
    wait_until(qt, lambda: zib._is_ready)
    zib.bridge.closed.connect(lambda: closed.append(1))
    zib.quit()
    wait_until(qt, lambda: closed)
    assert bool(unloaded) is not is_shared


def test_a_scan_shows_on_his_face_until_it_reports_back(qt, make_zib, monkeypatch):
    waiting = []
    monkeypatch.setattr(app_module.antivirus.Scanner, "start", lambda self, target, done: waiting.append(done) or True)
    zib = _ready_zib(qt, make_zib)
    assert zib.mind._start_scan("pc", lambda lines: None)
    wait_until(qt, lambda: "scanning" in zib.face.job)
    waiting[0]([])
    wait_until(qt, lambda: zib.face.job == "")


def test_every_slow_kind_of_work_has_a_label(qt, make_zib, monkeypatch):
    names = {"_vision": "camera", "_read_screen": "screen", "_clip": "copied", "_read_web": "page", "_web_errand": "page", "_run_errand": "page", "_checkup": "PC"}
    for module, name in ((app_module.brain, "look"), (app_module.brain, "read_screen"), (app_module.brain, "clip"), (app_module.brain, "errand"),
                         (app_module.browser, "read_page"), (app_module.errands, "run_errand"), (app_module.security, "checkup")):
        monkeypatch.setattr(module, name, lambda *a, **k: None)
    zib = _ready_zib(qt, make_zib)
    labels = []
    zib.bridge.job.connect(labels.append)
    for name, word in names.items():
        labels.clear()
        getattr(zib.mind, name)()
        assert word in labels[0] and labels[-1] == "", name


def test_a_claude_job_that_ends_at_once_leaves_no_label(qt, make_zib):
    zib = _ready_zib(qt, make_zib)
    request = app_module.Request("ask", "x")
    zib.mind.claude_done = lambda *a: None

    def start(asked):
        zib._claude_done(asked, "answer")
        return True
    zib.claude.start = start
    assert zib._start_claude(request)
    qt.processEvents()
    assert zib.face.job == ""
    zib.claude.start = lambda asked: False
    assert not zib._start_claude(request)
    qt.processEvents()
    assert zib.face.job == ""


def test_a_late_ending_claude_job_clears_its_own_label_only(qt, make_zib):
    zib = _ready_zib(qt, make_zib)
    first, second = app_module.Request("ask", "x"), app_module.Request("code", "y")
    zib.mind.claude_done, zib.claude.start = lambda *a: None, lambda asked: True
    zib._start_claude(first)
    zib._start_claude(second)
    zib._claude_done(first, "answer")
    qt.processEvents()
    assert zib.face.job == app_module.JOB_LABELS["code"]
    zib._claude_done(second, "answer")
    qt.processEvents()
    assert zib.face.job == ""


def test_labels_land_in_the_order_they_were_sent(qt, make_zib):
    zib = _ready_zib(qt, make_zib)
    worker = threading.Thread(target=lambda: zib.bridge.job.emit("scanning..."))
    worker.start()
    worker.join()
    zib.bridge.job.emit("")  # from the window's own thread, while the other is still on its way
    qt.processEvents()
    assert zib.face.job == ""


def test_a_firewall_change_shows_and_questions_about_it_still_work(qt, make_zib, monkeypatch):
    waiting = []
    monkeypatch.setattr(app_module.firewall.Firewall, "start", lambda self, job, done: waiting.append(done) or True)
    monkeypatch.setattr(app_module.firewall.Firewall, "handle", lambda self, text: "answer")
    zib = _ready_zib(qt, make_zib)
    assert zib.mind._wall.handle("x") == "answer" and zib.mind._wall.start("job", lambda lines: None)
    wait_until(qt, lambda: "firewall" in zib.face.job)
    waiting[0]([])
    wait_until(qt, lambda: zib.face.job == "")


def test_he_can_draft_posts_and_open_the_list(qt, make_zib, monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "POSTS_FILE", tmp_path / "posts.json")
    monkeypatch.setattr(app_module.brain, "draft_posts", lambda *a: ["Hello world."])
    zib = _ready_zib(qt, make_zib)
    labels = []
    zib.bridge.job.connect(labels.append)
    assert "Hello world." in zib.mind._posts.hear("draft a post about cats")
    assert "drafting" in labels[0] and labels[-1] == ""
    zib.mind._posts.hear("show my drafts")
    wait_until(qt, lambda: zib._drafts_window is not None and zib._drafts_window.isVisible())
    zib._drafts_window.close()


def test_posting_is_off_limits_while_claude_has_the_mouse(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    assert not zib._poster._is_blocked()
    zib.claude.is_busy, zib.claude.kind = True, "screen"
    assert zib._poster._is_blocked()


def test_a_failed_off_switch_is_said_out_loud(qt, make_zib, monkeypatch):
    zib = _ready_zib(qt, make_zib)
    told = []
    monkeypatch.setattr(app_module, "warn", told.append)

    def fail(*args):
        raise app_module.CannotPost("It's still on.")
    monkeypatch.setattr(zib._poster, "set_on", fail)
    monkeypatch.setattr(zib._poster, "disconnect", fail)
    zib._toggle_posting()
    zib._disconnect_bluesky()
    assert told == ["It's still on.", "It's still on."]


# ---- fading out while something is fullscreen

@pytest.fixture
def cinema(qt, make_zib, monkeypatch):
    """A ready Zib with auto-nap off, and a switch for whether something is fullscreen."""
    zib = _ready_zib(qt, make_zib)
    zib._auto_nap_games = False
    zib.showing = [True]
    monkeypatch.setattr(app_module.gaming, "game_in_front", lambda: zib.showing[0])
    zib.mind._last_chat = time.monotonic() - 1000
    return zib


def test_he_fades_and_goes_silent_at_once_and_comes_back(cinema):
    cinema._check_gaming()
    assert cinema.face.is_ghost and cinema.voice.is_quiet and cinema.mind.is_quiet
    cinema.showing[0] = False
    cinema._check_gaming()
    assert not cinema.face.is_ghost and not cinema.voice.is_quiet and not cinema.mind.is_quiet


def test_your_own_mute_survives_a_film(cinema):
    cinema.voice.is_muted = True
    cinema._check_gaming()
    cinema.showing[0] = False
    cinema._check_gaming()
    assert cinema.voice.is_muted


def test_the_film_cannot_talk_to_him_or_cut_him_off(cinema, monkeypatch):
    heard = []
    monkeypatch.setattr(cinema.mind, "hear", heard.append)
    cinema._check_gaming()
    cinema._heard("Zib, open Spotify")
    assert not heard and not cinema._kept_talking()
    cinema.showing[0] = False
    cinema._check_gaming()
    cinema._heard("Zib, open Spotify")
    assert heard == ["Zib, open Spotify"]


def test_a_missed_reminder_is_said_once_when_the_film_ends(cinema):
    cinema._check_gaming()
    cinema.voice.say("tea", keep=True)
    cinema.voice.say("just chat")
    del cinema.voice.said[:]
    cinema.showing[0] = False
    cinema._check_gaming()
    cinema._check_gaming()
    assert cinema.voice.said == ["tea"]


def test_the_hotkey_does_not_read_the_backlog_over_the_film(cinema):
    cinema._check_gaming()
    cinema.voice.say("tea", keep=True)
    del cinema.voice.said[:]
    cinema._summon()
    cinema._check_gaming()
    assert not cinema.voice.said
    cinema.mind._last_chat = time.monotonic() - 1000
    cinema._check_gaming()  # faded again, and the reminder is still waiting
    cinema.showing[0] = False
    cinema._check_gaming()
    assert cinema.voice.said == ["tea"]


def test_he_stays_while_working_on_what_you_called_him_for(cinema):
    cinema._summon()
    cinema.mind._last_chat = time.monotonic() - 1000
    cinema.face.job = "reading a page..."
    cinema._check_gaming()
    cinema.face.job = ""
    cinema._check_gaming()  # finished this second; the answer is about to be said
    assert not cinema.face.is_ghost
    cinema._worked_at -= 1000
    cinema._check_gaming()
    assert cinema.face.is_ghost


def test_he_stays_clickable_while_claude_has_the_mouse(cinema, monkeypatch):
    monkeypatch.setattr(cinema.claude, "is_busy", True)
    monkeypatch.setattr(cinema.claude, "kind", "screen")
    cinema._check_gaming()
    assert not cinema.face.is_ghost


def test_the_hotkey_brings_him_back_until_the_chat_goes_quiet(cinema):
    cinema._check_gaming()
    cinema._summon()
    assert not cinema.face.is_ghost and not cinema.voice.is_quiet
    cinema._check_gaming()
    assert not cinema.face.is_ghost
    cinema.mind._last_chat = time.monotonic() - 1000
    cinema._check_gaming()
    assert cinema.face.is_ghost


def test_the_hotkey_wakes_him_from_a_game_nap_and_he_stays_up_while_you_talk(cinema):
    cinema._auto_nap_games = True
    for _ in range(app_module.GAME_POLLS_BEFORE_NAP):
        cinema._check_gaming()
    assert cinema.face.state == "nap" and cinema.face.is_ghost
    cinema._summon()
    assert cinema.face.state != "nap" and cinema.ears.is_open
    cinema.showing[0] = False  # his own window is in front now
    cinema._check_gaming()
    cinema.showing[0] = True
    for _ in range(app_module.GAME_POLLS_BEFORE_NAP + 1):
        cinema._check_gaming()
    assert cinema.face.state != "nap" and not cinema.face.is_ghost


def test_fading_can_be_turned_off_even_mid_film(cinema):
    cinema._check_gaming()
    cinema._toggle_fading()
    assert not cinema.face.is_ghost and not cinema.voice.is_quiet
    cinema._check_gaming()
    assert not cinema.face.is_ghost


def test_roast_me_goes_from_his_words_to_a_clip(qt, make_zib, monkeypatch, tmp_path):
    films = []
    monkeypatch.setattr(app_module, "ROASTS", tmp_path / "roasts")
    monkeypatch.setattr(app_module.film, "make", lambda line, sound, path: films.append((line, path.parent.name)))
    monkeypatch.setattr(app_module.brain, "roast", lambda image, earlier: "Nice tabs.")
    zib = _ready_zib(qt, make_zib)
    zib.screen.grab = lambda: "picture"
    zib.mind._roasts._see = zib.screen.grab
    zib.mind._do_hear("Roast me")  # the mind has no thread of its own in these tests
    wait_until(qt, lambda: films)
    assert films == [("Nice tabs.", "roasts")] and "Nice tabs." in zib.voice.said


def test_the_menu_switch_cleans_him_up_and_back(make_zib, monkeypatch, tmp_path):
    monkeypatch.setattr(app_module.clean, "FLAG", tmp_path / "clean_speech.flag")
    monkeypatch.setattr(app_module.clean, "_is_on", False)
    zib = make_zib()
    zib._is_ready = False
    for word in ("darn", "damn"):
        zib._toggle_clean()
        zib._typed("hi")
        assert zib.face._text == f"I'm still waking up. Hold your {word} horses."
