import inspect
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import av
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from zib import film
from zib.voice import OUTPUT_RATE

LINE = "Forty-seven tabs open and not one of them is a job application."


@pytest.fixture(autouse=True)
def app():
    yield QApplication.instance() or QApplication([])


def voice(seconds):
    return (np.sin(np.arange(int(OUTPUT_RATE * seconds)) * 0.03) * 0.3).astype(np.float32)


def test_makes_a_playable_clip_with_his_voice(tmp_path):
    path = tmp_path / "new folder" / "roast.mp4"
    film.make(LINE, voice(0.5), path)
    with av.open(str(path)) as clip:
        video, audio = clip.streams.video[0], clip.streams.audio[0]
        assert (video.width, video.height, video.codec_context.name) == (film.SIDE, film.SIDE, "h264")
        heard = np.concatenate([frame.to_ndarray()[0] for frame in clip.decode(audio)])
    expected = film.LEAD_SECONDS + 0.5 + film.TAIL_SECONDS
    assert len(heard) / OUTPUT_RATE == pytest.approx(expected, abs=0.1)
    talking = np.flatnonzero(np.abs(heard) > 0.05) / OUTPUT_RATE
    assert talking[0] == pytest.approx(film.LEAD_SECONDS, abs=0.06) and talking[-1] == pytest.approx(film.LEAD_SECONDS + 0.5, abs=0.06)
    assert [p.name for p in path.parent.iterdir()] == ["roast.mp4"]


def test_a_failed_clip_leaves_nothing_behind(tmp_path, monkeypatch):
    def broken(*args):
        raise RuntimeError("no")
    monkeypatch.setattr(film, "draw_frame", broken)
    with pytest.raises(RuntimeError):
        film.make(LINE, voice(0.2), tmp_path / "roast.mp4")
    assert not list(tmp_path.iterdir())


def test_the_clip_maker_is_never_given_a_picture():
    assert list(inspect.signature(film.make).parameters) == ["line", "sound", "path"]
    source = inspect.getsource(film)
    assert "zib.screen" not in source and "grabWindow" not in source and "mss" not in source


@pytest.mark.parametrize("line", ["Ha.", LINE, LINE * 5, "Pneumonoultramicroscopicsilicovolcanoconiosis, dumbass."])
def test_every_word_stays_inside_the_bubble(line):
    font, placed = film.lay_out(line)
    metrics = film.QFontMetricsF(font)
    assert [word for word, _, _ in placed] == line.split()
    for word, x, y in placed:
        assert x >= film.BUBBLE.left() and x + metrics.horizontalAdvance(word) <= film.BUBBLE.right()
        assert y - metrics.ascent() >= film.BUBBLE.top() and y + metrics.descent() <= film.BUBBLE.bottom()


def test_words_appear_in_step_with_his_voice():
    counts = [film.words_shown(LINE, i / 20) for i in range(21)]
    assert counts[0] == 0 and counts == sorted(counts) and counts[-1] == len(LINE.split())
    assert film.words_shown(LINE, 0.01) == 1 and film.words_shown(LINE, 5) == len(LINE.split())


def test_his_mouth_follows_the_sound_and_closes_after():
    mouth = film.loudness(np.concatenate([voice(0.5), np.zeros(OUTPUT_RATE, np.float32)]), 45)
    assert mouth[:15].max() > 0.5 and mouth[-1] < 0.05
