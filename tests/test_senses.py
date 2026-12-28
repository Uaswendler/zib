import numpy as np

from zib.ears import BLOCK, MAX_BLOCKS, Segmenter, boost, is_for_zib, sounds_finished
from zib.voice import KOKORO_RATE, OUTPUT_RATE, pitch_up

QUIET = np.full(BLOCK, 0.0002, np.float32)
LOUD = np.full(BLOCK, 0.1, np.float32)


def feed(segmenter, blocks):
    return [cut for cut in map(segmenter.feed, blocks) if cut is not None]


def test_speech_followed_by_silence_becomes_one_sentence():
    found = feed(Segmenter(), [QUIET] * 30 + [LOUD] * 40 + [QUIET] * 40)
    assert [(cut.is_final, cut.was_checked) for cut in found] == [(False, False), (True, True)]
    assert len(found[0].audio) > 40 * BLOCK


def test_talking_again_after_a_pause_is_checked_again():
    found = feed(Segmenter(), [QUIET] * 30 + [LOUD] * 40 + [QUIET] * 15 + [LOUD] * 20 + [QUIET] * 40)
    assert [cut.is_final for cut in found] == [False, False, True]


def test_unfinished_sentences_wait_for_more():
    assert sounds_finished("What's up?")
    assert not sounds_finished("I was thinking and.")
    assert not sounds_finished("So I went...")


def test_quiet_microphones_are_boosted_but_silence_is_not_changed():
    assert boost(np.full(10, 0.01, np.float32)).max() > 0.4
    assert boost(np.zeros(10, np.float32)).max() == 0


def test_silence_and_short_clicks_are_ignored():
    assert feed(Segmenter(), [QUIET] * 200) == []
    assert feed(Segmenter(), [QUIET] * 30 + [LOUD] * 4 + [QUIET] * 60) == []


def test_steady_loud_noise_stops_triggering():
    segmenter = Segmenter()
    feed(segmenter, [QUIET] * 30 + [LOUD] * (MAX_BLOCKS + 5))
    assert feed(segmenter, [LOUD] * MAX_BLOCKS * 2) == []


def test_reacts_to_its_name_or_an_active_chat():
    assert is_for_zib("Hey Zib, what's up", 9999)
    assert is_for_zib("what do you mean", 5)
    assert not is_for_zib("pass the salt", 9999)


def test_pitch_up_shortens_sound_and_handles_empty():
    sound = pitch_up(np.zeros(KOKORO_RATE, np.float32), 1.25)
    assert len(sound) == int(OUTPUT_RATE / 1.25)
    assert len(pitch_up(np.zeros(0, np.float32))) == 0


class _FakeSd:
    def __init__(self, devices):
        self._devices = devices

    def query_devices(self):
        return self._devices


def _mics(*names, inputs=True):
    return [{"name": n, "max_input_channels": 2 if inputs else 0} for n in names]


def test_prefers_the_named_microphone_case_insensitively(monkeypatch):
    from zib import ears
    monkeypatch.setattr(ears, "PREFERRED_MIC", "FHD Camera")
    sd = _FakeSd(_mics("Microphone (Realtek(R) Audio)", "Microphone (FHD Camera Microphone)"))
    assert ears.choose_microphone(sd) == 1


def test_falls_back_to_system_default_when_named_mic_is_absent(monkeypatch):
    from zib import ears
    monkeypatch.setattr(ears, "PREFERRED_MIC", "FHD Camera")
    assert ears.choose_microphone(_FakeSd(_mics("Microphone (Realtek(R) Audio)"))) is None


def test_output_only_devices_are_never_chosen_as_a_mic(monkeypatch):
    from zib import ears
    monkeypatch.setattr(ears, "PREFERRED_MIC", "Speakers")
    devices = [{"name": "Speakers (Realtek)", "max_input_channels": 0},
               {"name": "Microphone (FHD Camera)", "max_input_channels": 2}]
    assert ears.choose_microphone(_FakeSd(devices)) is None


def test_no_preference_means_system_default(monkeypatch):
    from zib import ears
    monkeypatch.setattr(ears, "PREFERRED_MIC", "")
    assert ears.choose_microphone(_FakeSd(_mics("Microphone (FHD Camera)"))) is None
