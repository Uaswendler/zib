"""System-wide hotkeys, so the user can summon or mute Zib from inside any app.

Uses Windows' RegisterHotKey against the face window, and a Qt native-event
filter to catch the WM_HOTKEY messages Qt is already pumping.
"""
import ctypes
import logging
from collections.abc import Callable
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
MODIFIERS = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004, "win": 0x0008}
VK = {chr(c): c for c in range(ord("A"), ord("Z") + 1)}  # "Z" -> 0x5A, etc.
log = logging.getLogger(__name__)


def _win_register(hwnd: int, hotkey_id: int, flags: int, vk: int) -> bool:
    user32 = ctypes.windll.user32
    return bool(user32.RegisterHotKey(wintypes.HWND(hwnd), hotkey_id, flags, vk))


def _win_unregister(hwnd: int, hotkey_id: int) -> None:
    ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(hwnd), hotkey_id)


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, hwnd: int, register=_win_register, unregister=_win_unregister) -> None:
        super().__init__()
        self._hwnd = int(hwnd)
        self._register, self._unregister = register, unregister
        self._actions: dict[int, Callable[[], None]] = {}
        self._next_id = 1

    def add(self, combo: str, action: Callable[[], None]) -> bool:
        """combo like 'ctrl+alt+z'. Returns False if Windows refused (already taken)."""
        *mods, key = combo.lower().split("+")
        vk = VK.get(key.upper())
        if vk is None or any(m not in MODIFIERS for m in mods):
            log.warning("bad hotkey %r", combo)
            return False
        flags = MOD_NOREPEAT | sum(MODIFIERS[m] for m in mods)
        hotkey_id = self._next_id
        if not self._register(self._hwnd, hotkey_id, flags, vk):
            log.warning("could not register hotkey %r (another app may hold it)", combo)
            return False
        self._actions[hotkey_id] = action
        self._next_id += 1
        return True

    def add_first(self, combos: list[str], action: Callable[[], None]) -> str | None:
        """Register the first combo Windows will accept. Returns it, or None if all are taken."""
        for combo in combos:
            if self.add(combo, action):
                return combo
        log.warning("no free hotkey among %s", combos)
        return None

    def _fire(self, message: int, hotkey_id: int) -> bool:
        """Run the action bound to a hotkey. Returns True if one was bound."""
        if message != WM_HOTKEY or hotkey_id not in self._actions:
            return False
        try:
            self._actions[hotkey_id]()
        except Exception:
            log.exception("hotkey action failed")
        return True

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            self._fire(msg.message, msg.wParam)
        return False, 0

    def close(self) -> None:
        for hotkey_id in self._actions:
            self._unregister(self._hwnd, hotkey_id)
        self._actions = {}
