"""The soft-shaded body, checked by looking at the pixels it paints."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter

from zib import body

X, Y = 160, 262


def paint(mood=0.0, hearing=0.0, is_off=False, mouth=0.0):
    image = QImage(320, 430, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    body.draw_body(painter, X, Y, body.pose_for(0.0, mouth, mood, hearing, is_off))
    painter.end()
    return image


def test_his_head_is_lit_from_the_upper_left():
    image = paint()
    assert image.pixelColor(X - 34, Y - 50).lightness() > image.pixelColor(X + 62, Y + 14).lightness() + 25


def test_he_stays_white_when_calm_and_goes_pink_when_angry():
    calm, angry = (paint(mood=m).pixelColor(X, Y - 20) for m in (0.0, -1.0))
    assert calm.red() - calm.green() < 12
    assert angry.red() - angry.green() > 30


def test_the_antenna_shows_whether_he_hears_you():
    def lamp(**kw):
        return paint(**kw).pixelColor(X + 28, Y - 101)
    assert lamp(hearing=1.0).green() > lamp(hearing=1.0).red()
    assert lamp().red() > lamp().green() + 60
    assert lamp(is_off=True).saturation() < 40


@pytest.mark.parametrize("mood", [-3.0, 0.0, 3.0])
def test_extreme_moods_still_give_real_colours(mood):
    assert all(tone.isValid() for tone in body.skin(body.pose_for(0, 0, mood, 0, False).anger))


def test_nothing_is_cut_off_at_the_window_edge():
    image = paint(mood=-1.0, hearing=1.0, mouth=1.0)
    assert all(image.pixelColor(edge, row).alpha() == 0 for edge in (0, 319) for row in range(430))


def test_an_eye_has_a_catch_light():
    image = QImage(60, 60, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.white)
    painter = QPainter(image)
    body.draw_eye(painter, QPointF(30, 30), 11, 15, 1.0)
    painter.end()
    assert image.pixelColor(30, 32).lightness() < 90
    assert image.pixelColor(27, 24).lightness() > 220


@pytest.mark.parametrize("mood", [0.0, -1.0])
def test_no_line_separates_his_head_from_his_body(mood):
    image = paint(mood=mood)
    down = [image.pixelColor(X, Y + row).lightness() for row in range(20, 100)]
    assert max(abs(a - b) for a, b in zip(down, down[1:])) <= 6  # shading only ever changes gradually


@pytest.mark.parametrize("arm_angle", [46, 70, 92])
def test_his_outline_is_one_closed_piece(arm_angle):
    outline = body.silhouette(arm_angle)
    assert len(outline.toSubpathPolygons()) == 1
    for spot in [(0, -40), (0, 45), (0, 80), (20, 108), (-20, 108)]:
        assert outline.contains(QPointF(*spot)), spot


def test_his_hands_move_separately_while_he_works_and_rest_otherwise():
    poses = [body.pose_for(t / 30, 0, 0, 0, False, "working") for t in range(30)]
    assert any(abs(p.left - p.right) > 10 for p in poses) and len({p.left for p in poses}) > 5
    resting = [body.pose_for(t / 30, 0, 0, 0, False) for t in range(30)]
    assert {(p.left, p.right) for p in resting} == {(0, 0)}


def test_the_antenna_tells_working_thinking_and_resting_apart_and_hearing_wins():
    lamps = [body.pose_for(0, 0, 0, 0, False, activity).lamp.name() for activity in ("", "thinking", "working")]
    assert len(set(lamps)) == 3
    assert body.pose_for(0, 0, 0, 1.0, False, "working").lamp == body.LAMP_HEARING
    assert body.pose_for(0, 0, 0, 0, True, "working").lamp == body.LAMP_OFF


def test_uneven_arms_still_make_one_closed_outline():
    shape = body.silhouette(40, 80)
    assert len(shape.toSubpathPolygons()) == 1
    assert shape.contains(QPointF(60, 80)) and not shape.contains(QPointF(-60, 80))  # one hand is down there, the other is up
