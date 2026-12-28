import math
import random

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
