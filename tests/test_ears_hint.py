from types import SimpleNamespace

import numpy as np
import pytest

from zib import ears


def make_ears(answers):
    """Ears whose model says answers[hint], and a list of the hints it was given."""
    hints = []

    def transcribe(audio, hotwords, **options):
        hints.append(hotwords)
        text = answers[hotwords]
        return ([SimpleNamespace(text=text, no_speech_prob=0.1)] if text else []), None
    listener = ears.Ears.__new__(ears.Ears)
    listener._model = SimpleNamespace(transcribe=transcribe)
    return listener, hints


AUDIO = np.full(1600, 0.04, np.float32)


def test_words_about_drafting_get_a_second_listen_with_the_hint():
    listener, hints = make_ears({ears.HINT: "It's a draft of post", ears.DRAFT_HINT: "Zib, draft a post"})
    assert listener.transcribe(AUDIO) == "Zib, draft a post" and hints == [ears.HINT, ears.DRAFT_HINT]


@pytest.mark.parametrize("text", ["", "you", "Zib, what time is it?"])
def test_noise_and_other_words_never_see_the_drafting_hint(text):
    listener, hints = make_ears({ears.HINT: text, ears.DRAFT_HINT: "Zib, draft a post, tweet, drafts"})
    assert listener.transcribe(AUDIO) == text and hints == [ears.HINT]


def test_a_second_listen_that_hears_nothing_keeps_the_first():
    listener, _ = make_ears({ears.HINT: "Draft a post.", ears.DRAFT_HINT: ""})
    assert listener.transcribe(AUDIO) == "Draft a post."
