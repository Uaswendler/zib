"""Tell whether a full-screen app (a game, usually) is in front.

Used so Zib can step aside and free the graphics card while the user plays,
then come back when they return to the desktop. Reads window geometry only.
"""
import ctypes
from ctypes import wintypes

EDGE_SLOP = 2          # within this many pixels of every monitor edge counts as full-screen
MONITOR_TO_NEAREST = 2
GWL_STYLE = -16
WS_CAPTION = 0x00C00000  # has a title bar, even if the app draws its own over it
# Windows' own shell surfaces, which cover the screen but are not an app to step aside for.
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"}

user32 = ctypes.WinDLL("user32")


class _Rect(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _Rect),
                ("rcWork", _Rect), ("dwFlags", wintypes.DWORD)]


user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetDesktopWindow.restype = wintypes.HWND
user32.GetShellWindow.restype = wintypes.HWND
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_Rect)]
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]


def covers_screen(window: tuple[int, int, int, int], monitor: tuple[int, int, int, int],
                  slop: int = EDGE_SLOP) -> bool:
    """True if the window rectangle reaches every edge of its monitor."""
    wl, wt, wr, wb = window
    ml, mt, mr, mb = monitor
    return wl <= ml + slop and wt <= mt + slop and wr >= mr - slop and wb >= mb - slop


def is_just_maximized(window: int) -> bool:
    """True for an ordinary maximized window, which covers the whole monitor when the taskbar hides itself.

    Browsers stay "maximized" while a video is full-screen, but drop their title bar for it.
    """
    has_title_bar = user32.GetWindowLongW(window, GWL_STYLE) & WS_CAPTION == WS_CAPTION
    return bool(user32.IsZoomed(window)) and has_title_bar


def game_in_front() -> bool:
    """True if a non-shell window is filling its whole monitor and is the active window."""
    window = user32.GetForegroundWindow()
    if not window or window in (user32.GetDesktopWindow(), user32.GetShellWindow()):
        return False
    if is_just_maximized(window):
        return False
    name = ctypes.create_unicode_buffer(120)
    user32.GetClassNameW(window, name, 120)
    if name.value in SHELL_CLASSES:
        return False
    rect = _Rect()
    if not user32.GetWindowRect(window, ctypes.byref(rect)):
        return False
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(_MonitorInfo)
    monitor = user32.MonitorFromWindow(window, MONITOR_TO_NEAREST)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    screen = info.rcMonitor
    return covers_screen((rect.left, rect.top, rect.right, rect.bottom),
                         (screen.left, screen.top, screen.right, screen.bottom))
