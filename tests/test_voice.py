import threading
import time

import numpy as np
import pytest

from zib import voice as vc
from zib.voice import OUTPUT_RATE, Voice, pause_after, pitch_up, trim


def tone(seconds, rate=OUTPUT_RATE, hertz=440, loud=0.3):
    return (loud * np.sin(2 * np.pi * hertz * np.arange(int(seconds * rate)) / rate)).astype(np.float32)


def quiet(seconds, rate=OUTPUT_RATE):
    return np.zeros(int(seconds * rate), np.float32)


class FakeStream:
    """Records what would be heard. Not paced, unless told to be."""
    latency = 0.05

    def __init__(self, pace=0.0):
        self.heard, self.is_open, self.was_aborted, self.pace = [], True, False, pace

    def write(self, block):
        assert self.is_open
        self.heard.append(np.asarray(block).reshape(-1))
        time.sleep(self.pace or 0.0002)

    def abort(self):
        self.was_aborted = True

    def close(self):
        self.is_open = False


class Rig:
    def __init__(self, pace=0.0, make=None):
        self.streams, self.made, self.shown = [], [], []
        self.voice = Voice(self.shown.append, lambda level: None, open_stream=lambda: self.open(pace))
        self.make = make or (lambda text: np.concatenate([quiet(.35), tone(.3), quiet(.45)]))
        self.voice._speak = self.speak

    def open(self, pace):
        self.streams.append(FakeStream(pace))
        return self.streams[-1]

    def speak(self, text):
        self.made.append(text)
        return self.make(text)

    def run(self):
        for target in (self.voice._synthesize, self.voice._play):
            threading.Thread(target=target, daemon=True).start()
        return self

    def finish(self, seconds=8):
        until = time.monotonic() + seconds
        while (self.voice.is_busy or any(s.is_open for s in self.streams)) and time.monotonic() < until:
            time.sleep(0.01)
        assert not self.voice.is_busy

    def gaps(self):
        """Seconds of silence between the loud parts."""
        sound = np.concatenate(self.streams[0].heard)
        loud = np.flatnonzero(np.abs(sound) > 0.01)
        jumps = np.diff(loud)
        return [jump / OUTPUT_RATE for jump in jumps if jump > OUTPUT_RATE * 0.05]


def test_trim_cuts_the_dead_air_but_not_the_words():
    short = trim(np.concatenate([quiet(.4), tone(1.0), quiet(.5)]))
    assert 1.0 <= len(short) / OUTPUT_RATE < 1.2


def test_trim_keeps_soft_endings_and_pauses_inside():
    soft = tone(.1, loud=0.02)  # the "s" at the end of "yes"
    short = trim(np.concatenate([quiet(.4), tone(.5), quiet(.3), tone(.5), soft, quiet(.5)]))
    assert 1.4 <= len(short) / OUTPUT_RATE < 1.6


def test_trim_copes_with_silence_and_nothing():
    assert len(trim(quiet(1))) == 0 and len(trim(quiet(0))) == 0


def test_pitch_up_raises_the_pitch_cleanly():
    raised = pitch_up(tone(1.0, vc.KOKORO_RATE, 6000))
    spectrum = np.abs(np.fft.rfft(raised * np.hanning(len(raised))))
    hertz = np.fft.rfftfreq(len(raised), 1 / OUTPUT_RATE)
    assert hertz[spectrum.argmax()] == pytest.approx(6000 * vc.PITCH, abs=5)
    assert spectrum[hertz > 12000].max() < spectrum.max() / 1000  # no metallic echo of the note above it
    assert raised.dtype == np.float32 and abs(raised).max() == pytest.approx(0.3, abs=0.03)
    assert len(pitch_up(quiet(0))) == 0


def test_a_trailing_off_sentence_gets_a_longer_pause():
    assert pause_after("Well...") > pause_after("Fine.") > 0.1


def test_sentences_follow_each_other_with_a_natural_pause_on_one_open_speaker():
    rig = Rig(pace=0.02)
    long = "This one is a whole long sentence that nobody could ever call short at all, {}."
    for name in ("one", "two", "three"):
        rig.voice.say(long.format(name))
    rig.run().finish()
    assert len(rig.streams) == 1 and len(rig.made) == 3
    assert len(rig.gaps()) == 2 and all(0.15 < gap < 0.4 for gap in rig.gaps())


def test_short_sentences_are_spoken_as_one_passage():
    rig = Rig()
    for text in ("Fine.", "Whatever.", "I'll do it."):
        rig.voice.say(text)
    rig.run().finish()
    assert rig.made == ["Fine. Whatever. I'll do it."] == rig.shown


def test_joining_has_a_limit():
    rig = Rig()
    for _ in range(12):
        rig.voice.say("Here are five more words.")
    rig.run().finish()
    assert len(rig.made) > 2 and all(len(text.split()) <= vc.MAX_JOINED_WORDS for text in rig.made)
    assert " ".join(rig.made).count("Here") == 12


def test_the_first_sentence_never_waits_for_a_second():
    rig = Rig().run()
    started = time.monotonic()
    rig.voice.say("Fine.")
    while not rig.made and time.monotonic() - started < 2:
        time.sleep(0.005)
    assert time.monotonic() - started < 0.15


def test_a_later_sentence_waits_for_company_while_he_is_still_talking():
    rig = Rig(pace=0.02, make=lambda text: tone(1.5)).run()
    rig.voice.say("This opening sentence is on its own.")
    time.sleep(0.2)
    rig.voice.say("Fine.")
    time.sleep(0.2)
    rig.voice.say("Go on.")
    rig.finish()
    assert rig.made == ["This opening sentence is on its own.", "Fine. Go on."]
    assert all(gap < 0.4 for gap in rig.gaps())


def test_waiting_for_company_ends_before_the_sound_runs_out():
    rig = Rig(pace=0.02, make=lambda text: tone(1.5)).run()
    rig.voice.say("This opening sentence is on its own.")
    time.sleep(0.7)  # half of it has been heard already
    rig.voice.say("And this one follows it alone.")
    rig.finish()
    assert len(rig.gaps()) <= 1 and all(gap < 0.4 for gap in rig.gaps()) and len(rig.streams) == 1


def test_hush_stops_him_now_and_the_next_reply_still_plays():
    rig = Rig(pace=0.02, make=lambda text: tone(3.0)).run()
    rig.voice.say("A long speech about nothing.")
    time.sleep(0.3)
    rig.voice.hush()
    rig.finish(2)
    assert rig.streams[0].was_aborted and sum(map(len, rig.streams[0].heard)) < OUTPUT_RATE
    rig.make = lambda text: tone(.1)
    rig.voice.say("New one.")
    rig.finish()
    assert rig.made[-1] == "New one." and len(rig.streams) == 2


@pytest.mark.parametrize("stop", [lambda voice: voice.hush(), lambda voice: setattr(voice, "is_muted", True)])
def test_he_listens_again_soon_after_being_stopped_with_more_to_say(monkeypatch, stop):
    monkeypatch.setattr(vc, "SILENT_READ_SECONDS_PER_WORD", 0.01)
    rig = Rig(pace=0.02, make=lambda text: tone(5.0)).run()
    rig.voice.say("This opening sentence is on its own.")
    time.sleep(0.2)
    rig.voice.say("Held back.")
    time.sleep(0.2)
    stop(rig.voice)
    stopped = time.monotonic()
    while rig.voice.is_busy and time.monotonic() - stopped < 5:
        time.sleep(0.01)
    assert time.monotonic() - stopped < vc.ECHO_TAIL_SECONDS + 0.5


def test_a_hush_never_joins_old_words_to_new_ones():
    rig = Rig()
    rig.voice.say("Old.")
    rig.voice.hush()
    rig.voice.say("New.")
    rig.run().finish()
    assert rig.made == ["New."]


def test_he_counts_as_talking_until_the_speaker_has_really_finished():
    rig = Rig().run()
    rig.voice.say("Fine.")
    while rig.voice._waiting:
        time.sleep(0.001)
    assert rig.voice.is_busy
    assert rig.voice._quiet_since > time.monotonic() - 0.02  # includes what the speaker still holds


def test_a_broken_speaker_does_not_end_his_voice():
    rig = Rig()
    real, tries = rig.voice._open_stream, []

    def flaky():
        tries.append(1)
        if len(tries) == 1:
            raise OSError("unplugged")
        return real()
    rig.voice._open_stream = flaky
    rig.run()
    rig.voice.say("Lost.")
    rig.finish()
    rig.voice.say("Heard.")
    rig.finish()
    assert len(rig.streams) == 1 and rig.streams[0].heard


def test_muted_he_shows_the_words_and_opens_no_speaker(monkeypatch):
    monkeypatch.setattr(vc, "SILENT_READ_SECONDS_PER_WORD", 0.01)
    rig = Rig()
    rig.voice.is_muted = True
    rig.voice.say("Fine.")
    rig.run().finish()
    assert rig.shown == ["Fine."] and not rig.streams and not rig.made


def test_quiet_silences_him_without_touching_the_users_own_mute():
    voice = Voice(lambda text: None, lambda level: None)
    assert not voice.is_silent
    voice.is_quiet = True
    assert voice.is_silent and not voice.is_muted
    voice.is_quiet, voice.is_muted = False, True
    assert voice.is_silent


ALERTS = [f"Warning number {n} " + "about something new on your computer " * 3 for n in range(3)]


def test_kept_lines_survive_quiet_and_a_nap(monkeypatch):
    monkeypatch.setattr(vc, "SILENT_READ_SECONDS_PER_WORD", 0.01)
    rig = Rig().run()
    rig.voice.is_quiet = True
    for line in ALERTS:
        rig.voice.say(line, keep=True)
    rig.voice.say("just chat")
    time.sleep(0.1)
    rig.voice.hush()  # napping hushes him
    rig.finish()
    assert rig.voice.end_quiet() == tuple(ALERTS) and not rig.streams
    assert rig.voice.end_quiet() == ()


def test_a_line_cut_off_by_quiet_is_kept_but_a_heard_one_is_not():
    rig = Rig(pace=0.05).run()
    rig.voice.say("Take the pizza out.", keep=True)
    while not rig.voice.has_sounded:
        time.sleep(0.005)
    rig.voice.is_quiet = True
    rig.finish()
    assert rig.voice.end_quiet() == ("Take the pizza out.",)
    rig.voice.say("Take the pizza out.", keep=True)
    rig.finish()
    assert rig.voice.end_quiet() == ()


def test_hushing_him_yourself_drops_kept_lines():
    rig = Rig()
    rig.voice.say("tea", keep=True)
    rig.voice.hush()
    assert rig.voice.end_quiet() == ()


def test_a_recorded_line_is_handed_over_whole_and_on_its_own():
    rig, heard = Rig().run(), []
    rig.voice.say("Before.")
    rig.voice.say("Nice tabs.", on_sound=heard.append)
    rig.voice.say("After.")
    rig.finish()
    assert "Nice tabs." in rig.made and len(heard) == 1 and len(heard[0]) > OUTPUT_RATE * 0.2


def test_a_muted_line_is_still_recorded_but_not_played():
    rig, heard = Rig().run(), []
    rig.voice.is_muted = True
    rig.voice.say("Ha.", on_sound=heard.append)
    rig.finish()
    assert len(heard) == 1 and len(heard[0]) and not rig.streams


def test_a_hushed_line_is_not_recorded_and_a_broken_voice_says_so():
    rig, heard = Rig(), []
    rig.voice.say("Ha.", on_sound=heard.append)
    rig.voice.hush()
    rig.run().finish()
    assert not heard

    def broken(text):
        raise OSError("gone")
    rig.voice._speak = broken
    rig.voice.say("Ha.", on_sound=heard.append)
    rig.finish()
    assert len(heard) == 1 and not len(heard[0])
