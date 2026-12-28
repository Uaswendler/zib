from zib.gaming import covers_screen


def test_a_fullscreen_window_covers_its_monitor():
    assert covers_screen((0, 0, 1920, 1080), (0, 0, 1920, 1080))


def test_within_a_pixel_or_two_still_counts():
    assert covers_screen((1, 1, 1919, 1080), (0, 0, 1920, 1080))


def test_a_normal_window_does_not():
    assert not covers_screen((100, 100, 900, 700), (0, 0, 1920, 1080))


def test_an_almost_fullscreen_window_does_not():
    assert not covers_screen((0, 0, 1900, 1080), (0, 0, 1920, 1080))  # 20px short of the edge


def test_a_window_filling_a_second_monitor_counts():
    assert covers_screen((1920, 0, 3840, 1080), (1920, 0, 3840, 1080))
