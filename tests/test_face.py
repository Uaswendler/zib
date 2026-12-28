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
