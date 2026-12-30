import math
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from zib.face import clamp_spot, step_toward, wander_spot


def test_step_toward_limits_a_far_move_to_max_step():
    assert step_toward((0.0, 0.0), (100.0, 0.0), 10.0) == (10.0, 0.0)


def test_step_toward_snaps_when_within_reach():
    assert step_toward((0.0, 0.0), (3.0, 4.0), 10.0) == (3.0, 4.0)  # distance 5 <= 10


def test_step_toward_moves_diagonally_at_the_right_speed():
    x, y = step_toward((0.0, 0.0), (30.0, 40.0), 5.0)  # unit vector (0.6, 0.8)
    assert math.isclose(x, 3.0) and math.isclose(y, 4.0)


def test_clamp_spot_keeps_it_on_screen():
    assert clamp_spot(-50, 9999, 0, 0, 100, 200) == (0, 200)
    assert clamp_spot(40, 40, 0, 0, 100, 200) == (40, 40)


def test_wander_spot_always_lands_inside_the_bounds():
    rng = random.Random(7)
    for _ in range(100):
        x, y = wander_spot((10.0, 20.0, 300.0, 400.0), rng)
        assert 10.0 <= x <= 300.0 and 20.0 <= y <= 400.0


from zib.face import EXPRESSIONS, NEUTRAL, baseline_look, blend, target_look


def test_blend_hits_both_ends_and_the_middle():
    a, b = EXPRESSIONS["angry"], EXPRESSIONS["delighted"]
    assert blend(a, b, 0.0) == a
    assert blend(a, b, 1.0) == b
    mid = blend(a, b, 0.5)
    assert mid.mouth == (a.mouth + b.mouth) / 2


def test_every_named_emotion_exists():
    for name in ("neutral", "angry", "smug", "bored", "surprised", "delighted", "thinking"):
        assert name in EXPRESSIONS


def test_baseline_look_frowns_when_low_and_grins_when_high():
    assert baseline_look(-0.8).mouth < 0 < baseline_look(0.8).mouth
    assert baseline_look(-0.8).brow_tilt > baseline_look(0.8).brow_tilt  # angry brows angle down


def test_a_flash_overrides_the_resting_face():
    look = target_look(0.0, "idle", 0.0, 0.0, "surprised", 1.0)
    assert look.gape > 0.5


def test_thinking_state_lifts_the_brows():
    assert target_look(0.0, "thinking", 0.0, 0.0, None, 0.0).brow_lift > 0.5


def test_talking_in_a_good_mood_reads_as_smug():
    assert target_look(0.6, "idle", 0.5, 0.0, None, 0.0).smirk > 0.4


def test_being_ignored_a_long_time_looks_bored():
    assert target_look(0.0, "idle", 0.0, 40.0, None, 0.0).lid > 0.4


def test_calm_neutral_mood_stays_plain():
    look = target_look(0.0, "idle", 0.0, 5.0, None, 0.0)
    assert look.gape == 0.0 and abs(look.mouth) < 0.1


# ---- showing that he is at work

import time

import pytest
from PySide6.QtWidgets import QApplication

from zib import face as fc


@pytest.fixture
def face():
    app = QApplication.instance() or QApplication([])
    shown = fc.Face()
    shown._timer.stop()
    shown.set_state("idle")
    yield shown
    shown.close()
    app.processEvents()


def test_working_looks_different_from_every_other_state():
    looks = [target_look(0.0, state, 0.0, 0.0, None, 0.0, is_working=work)
             for state, work in (("idle", False), ("thinking", False), ("idle", True))]
    assert len(set(looks)) == 3


def test_he_never_looks_bored_while_working():
    assert target_look(0.0, "idle", 0.0, 90.0, None, 0.0, is_working=True) == target_look(0.0, "idle", 0.0, 0.0, None, 0.0, is_working=True)


def test_he_stays_home_while_working_and_does_not_leave_the_moment_it_ends(face):
    face.show()
    now = time.monotonic()
    face._wander(now)
    face.set_job("scanning for viruses...")
    face._active_at, face._next_wander = now - 900, now - 1
    face._wander(now)
    assert face._target == face._home
    face.set_job("")
    face._wander(time.monotonic())
    assert face._target == face._home


def test_long_work_says_how_long_and_short_work_does_not(face):
    face.set_job("scanning for viruses...")
    start = face._job_since
    assert face.status(start + 5) == "scanning for viruses..."
    assert face.status(start + 130) == "scanning for viruses... 2 min"


def test_a_returning_job_keeps_its_clock(face):
    face.set_job("scanning for viruses...")
    face._job_starts["scanning for viruses..."] -= 300
    face.set_job("looking at your screen...")
    face.set_job("scanning for viruses...")
    assert face.status(time.monotonic()).endswith("5 min")
    face.set_job("")
    face.set_job("scanning for viruses...")
    assert face.status(time.monotonic()) == "scanning for viruses..."


def test_he_hops_when_real_work_ends_but_not_for_a_blink_of_it(face):
    face.set_job("looking...")
    face.set_job("")
    assert face._perk == 0
    face.set_job("looking...")
    face._job_starts["looking..."] -= fc.WORTH_A_HOP_SECONDS + 1
    face._job_since = face._job_starts["looking..."]
    face.set_job("")
    assert face._perk > 0


def test_thinking_and_naps_win_over_the_work_label(face):
    face.set_job("scanning for viruses...")
    for state, words in (("thinking", "thinking..."), ("nap", "napping")):
        face.set_state(state)
        assert face.status(time.monotonic()) == words and not face.is_working
    face.set_state("idle")
    assert face.is_working


def _settle(face, frames=60):
    for _ in range(frames):
        face._tick()


def test_a_ghost_is_faint_and_lets_clicks_through(face):
    from PySide6.QtCore import Qt
    face.show()
    face.set_ghost(True)
    _settle(face)
    assert face.windowOpacity() == pytest.approx(fc.GHOST_OPACITY, abs=0.02)
    assert face.windowHandle().flags() & Qt.WindowTransparentForInput
    face.set_ghost(False)
    _settle(face)
    assert face.windowOpacity() == pytest.approx(1.0, abs=0.01)
    assert not face.windowHandle().flags() & Qt.WindowTransparentForInput
    assert face.windowHandle().flags() & Qt.WindowStaysOnTopHint


def test_a_ghost_can_be_read_while_he_has_something_to_say(face):
    face.show()
    face.set_ghost(True)
    _settle(face)
    face.say("Oi. Tea.")
    _settle(face)
    assert face.windowOpacity() > 0.8
    face._text_until = 0
    _settle(face)
    assert face.windowOpacity() < 0.3


def test_a_ghost_does_not_wander_over_the_film(face):
    face.show()
    face.set_ghost(True)
    face._tick()
    face._active_at = face._next_wander = 0
    face._text_until = 0
    _settle(face, 5)
    assert face._target == face._home
