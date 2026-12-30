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


TITLE_BAR, NO_TITLE_BAR = 0x14CF0000, 0x160B0000 - 0x100000000  # Windows hands styles back as signed numbers


@pytest.mark.parametrize("is_maximized, style, box, is_fullscreen", [
    (True, TITLE_BAR, (-8, -8, 3448, 1448), False),    # maximized, with the taskbar hiding itself
    (True, NO_TITLE_BAR, (0, 0, 3440, 1440), True),    # Brave playing a full-screen video
    (False, NO_TITLE_BAR, (0, 0, 3440, 1440), True),   # a borderless game
    (False, TITLE_BAR, (100, 100, 900, 700), False),   # an ordinary window
])
def test_tells_full_screen_from_maximized(monkeypatch, is_maximized, style, box, is_fullscreen):
    class Screen:
        def GetForegroundWindow(self): return 7
        def GetDesktopWindow(self): return 1
        def GetShellWindow(self): return 2
        def IsZoomed(self, window): return is_maximized
        def GetWindowLongW(self, window, index): return style
        def GetClassNameW(self, window, name, size): name.value = "Chrome_WidgetWin_1"
        def MonitorFromWindow(self, window, flag): return 1

        def GetWindowRect(self, window, rect):
            found = rect._obj
            found.left, found.top, found.right, found.bottom = box
            return True

        def GetMonitorInfoW(self, monitor, info):
            screen = info._obj.rcMonitor
            screen.left, screen.top, screen.right, screen.bottom = 0, 0, 3440, 1440
            return True

    monkeypatch.setattr(gaming, "user32", Screen())
    assert gaming.game_in_front() is is_fullscreen
