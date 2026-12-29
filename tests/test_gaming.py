import pytest

from zib import gaming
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


@pytest.mark.parametrize("is_maximized", [True, False])
def test_a_maximized_window_is_not_a_game_even_when_the_taskbar_hides(monkeypatch, is_maximized):
    class Screen:
        def GetForegroundWindow(self): return 7
        def GetDesktopWindow(self): return 1
        def GetShellWindow(self): return 2
        def IsZoomed(self, window): return is_maximized
        def GetClassNameW(self, window, name, size): name.value = "Chrome_WidgetWin_1"
        def MonitorFromWindow(self, window, flag): return 1

        def GetWindowRect(self, window, rect):
            box = rect._obj
            box.left, box.top, box.right, box.bottom = -8, -8, 3448, 1448
            return True

        def GetMonitorInfoW(self, monitor, info):
            box = info._obj.rcMonitor
            box.left, box.top, box.right, box.bottom = 0, 0, 3440, 1440
            return True

    monkeypatch.setattr(gaming, "user32", Screen())
    assert gaming.game_in_front() is not is_maximized
