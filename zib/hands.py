"""Instant actions on this PC: apps, websites, sound, windows and keys."""
import ctypes
import difflib
import json
import os
import re
import subprocess
import time
import urllib.parse
from ctypes import wintypes
from pathlib import Path

from zib import clean

MAX_TYPED = 500
VOLUME_KEYS_FULL = 50  # each key press changes the volume by 2%
APP_LIST_COMMAND = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "mintty.exe", "wezterm-gui.exe",
             "openconsole.exe", "powershell_ise.exe", "regedit.exe", "wsl.exe", "bash.exe"}
RUN_BOX_CLASS = "#32770"
KEYS = {
    "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "space": 0x20, "backspace": 0x08,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
    "page up": 0x21, "page down": 0x22, "f5": 0x74, "f11": 0x7A,
}
SHORTCUTS = {
    "copy": "C", "paste": "V", "cut": "X", "undo": "Z", "redo": "Y", "save": "S", "select all": "A",
    "new tab": "T", "close tab": "W", "find": "F",
}
MEDIA = {"play": 0xB3, "pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
VK_CONTROL, VK_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP = 0x11, 0xAD, 0xAE, 0xAF
KEY_UP, KEY_UNICODE, INPUT_KEYBOARD = 2, 4, 1
WM_CLOSE, SW_RESTORE, SW_MINIMIZE = 0x10, 9, 6

# The model sometimes adds actions nobody asked for, so the user's own words must call for each one.
ASKED_FOR = {
    "app": r"open|launch|start|run|fire up|bring up|pull up|load|boot",
    "site": r"open|go to|pull up|bring up|take me|visit|load|website|site|\.\w{2,}\b",
    "search": r"search|google|look up|look for|find",
    "youtube": r"youtube|videos?|watch|play",
    "volume": r"volume|loud\w*|quiet\w*|mute|unmute|sound|turn (it|that|this|the music)? ?(up|down)",
    "media": r"play|pause|unpause|resume|skip|next|previous|stop|song|music|track|video",
    "type": r"type|write|enter",
    "press": r"press|hit|push|copy|paste|cut|undo|redo|save|select|tab|enter|escape|find",
    "switch": r"switch|go to|go back|bring|show|open|focus",
    "close": r"close|quit|exit|kill|shut",
    "minimize": r"minimi[sz]e|hide|desktop|clear|get rid",
}

# The share of the target's words that the user must have said.
NEEDS_TARGET = {"app": 0.5, "site": 0.5, "search": 0.6, "youtube": 0.6, "type": 0.8, "switch": 0.5, "close": 0.5}

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]


class CannotDo(Exception):
    """Holds a line Zib can say about why it did not work."""


class _KeyboardInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _InputBody(ctypes.Union):
    _fields_ = [("keyboard", _KeyboardInput), ("padding", ctypes.c_byte * 32)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("body", _InputBody)]


def _send(events: list[tuple[int, int, int]]) -> None:
    inputs = (_Input * len(events))(*(
        _Input(INPUT_KEYBOARD, _InputBody(keyboard=_KeyboardInput(vk, scan, flags, 0, 0))) for vk, scan, flags in events))
    if user32.SendInput(len(inputs), inputs, ctypes.sizeof(_Input)) != len(inputs):
        raise CannotDo("Windows won't let me press keys in that window. Not my fault for once.")


def _press(*keys: int) -> None:
    _send([(key, 0, 0) for key in keys] + [(key, 0, KEY_UP) for key in reversed(keys)])


def _foreground_program() -> tuple[int, str]:
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(process_id))
    handle = kernel32.OpenProcess(0x1000, False, process_id.value)
    if not handle:
        return process_id.value, ""
    try:
        name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        found = kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
        return process_id.value, Path(name.value).name.casefold() if found else ""
    finally:
        kernel32.CloseHandle(handle)


def is_command_window_in_front() -> bool:
    """Terminals, the registry editor and the Windows Run box."""
    _, program = _foreground_program()
    if program == "explorer.exe":
        kind = ctypes.create_unicode_buffer(100)
        user32.GetClassNameW(wintypes.HWND(user32.GetForegroundWindow()), kind, 100)
        return kind.value == RUN_BOX_CLASS
    return program in TERMINALS


def _check_target() -> None:
    process_id, _ = _foreground_program()
    if process_id == os.getpid():
        raise CannotDo(clean.tidy("Click where you want it first. I'm not typing on my own damn face."))
    if is_command_window_in_front():
        raise CannotDo("Nope, that's a command window. I'm not getting blamed for whatever that breaks.")


def _windows() -> dict[str, int]:
    found: list[tuple[str, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(handle, _):
        title = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(wintypes.HWND(handle), title, 300)
        if user32.IsWindowVisible(wintypes.HWND(handle)) and title.value not in ("", "Program Manager", "Zib"):
            found.append((title.value, handle))
        return True

    user32.EnumWindows(collect, 0)
    return dict(found)


def best_match(wanted: str, names: list[str]) -> str | None:
    """Exact name, then a name starting with or containing it, then a near miss."""
    target = wanted.strip().casefold()
    if not target:
        return None
    ranked = sorted(names, key=len)
    for test in (lambda n: n == target, lambda n: n.startswith(target), lambda n: target in n):
        for name in ranked:
            if test(name.casefold()):
                return name
    close = difflib.get_close_matches(target, [n.casefold() for n in ranked], 1, 0.75)
    return next((n for n in ranked if n.casefold() == close[0]), None) if close else None


def was_asked_for(action: str, user_text: str) -> bool:
    words = ASKED_FOR.get(action.partition("|")[0].strip().casefold())
    return bool(words and re.search(rf"(?<!\w)({words})(?!\w)", user_text, re.I))


def names_target(action: str, user_text: str) -> bool:
    """True if the user actually said what to open, search, type or close."""
    verb, _, target = (part.strip().casefold() for part in action.partition("|"))
    if verb not in NEEDS_TARGET:
        return True
    said = user_text.casefold()
    if verb == "site":
        labels = re.sub(r"^https?://(www\.)?", "", target).split("/")[0].split(".")[:-1]
        return any(len(label) > 1 and label.replace("-", "") in re.sub(r"[\W_]", "", said) for label in labels)
    words = re.findall(r"\w+", target)
    spoken = set(re.findall(r"\w+", said))
    needed = NEEDS_TARGET[verb]
    return bool(words) and sum(word in spoken for word in words) >= needed * len(words)


def website_url(text: str) -> str:
    """Only plain web addresses; never files or other link types."""
    address = re.sub(r"^https?://", "", text.strip(), flags=re.I)
    if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}(/[^\s\\\"<>]*)?", address, re.I):
        raise CannotDo(clean.tidy("That's not a real website, dumbass."))
    return f"https://{address}"


def _open(target: str) -> None:
    os.startfile(target)


class Hands:
    def __init__(self) -> None:
        self._apps: dict[str, str] = {}
        self._actions = {
            "app": self._app, "site": lambda text: _open(website_url(text)),
            "search": lambda text: _open("https://www.google.com/search?q=" + urllib.parse.quote_plus(text)),
            "youtube": lambda text: _open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(text)),
            "volume": self._volume, "media": self._media, "type": self._type, "press": self._key,
            "switch": self._switch, "close": self._close, "minimize": self._minimize,
        }

    def load_apps(self) -> None:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", APP_LIST_COMMAND], capture_output=True,
                                text=True, encoding="utf-8", timeout=30, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
        self._apps = {a["Name"]: a["AppID"] for a in json.loads(result.stdout)
                      if "://" not in a["AppID"] and "uninstall" not in a["Name"].casefold()}

    def do(self, text: str) -> None:
        """Run one action written as 'action | target'."""
        action, _, target = (part.strip() for part in text.partition("|"))
        run = self._actions.get(action.casefold())
        if not run:
            raise CannotDo("I don't have a button for that. Ask me to use the screen instead.")
        run(target)

    def _app(self, name: str) -> None:
        if not self._apps:
            self.load_apps()
        match = best_match(name, list(self._apps))
        if not match:
            raise CannotDo(f"You don't even have {name or 'that'} installed.")
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{self._apps[match]}"])

    def _volume(self, amount: str) -> None:
        number = re.search(r"\d+", amount)
        if amount.casefold() in ("mute", "unmute"):
            _press(VK_MUTE)
        elif number:
            for _ in range(VOLUME_KEYS_FULL):
                _press(VK_VOLUME_DOWN)
            for _ in range(min(100, int(number.group())) // 2):
                _press(VK_VOLUME_UP)
        elif amount.casefold() in ("up", "down"):
            for _ in range(5):
                _press(VK_VOLUME_UP if amount.casefold() == "up" else VK_VOLUME_DOWN)
        else:
            raise CannotDo("Up, down, mute, or a number. It's not that hard.")

    def _media(self, action: str) -> None:
        if action.casefold() not in MEDIA:
            raise CannotDo("Play, pause, next or previous. Pick one.")
        _press(MEDIA[action.casefold()])

    def _type(self, text: str) -> None:
        _check_target()
        units = text[:MAX_TYPED].replace("\n", " ").encode("utf-16-le")
        codes = [int.from_bytes(units[i:i + 2], "little") for i in range(0, len(units), 2)]
        for code in codes:
            _send([(0, code, KEY_UNICODE), (0, code, KEY_UNICODE | KEY_UP)])
            time.sleep(0.004)

    def _key(self, name: str) -> None:
        _check_target()
        wanted = name.casefold()
        if wanted in SHORTCUTS:
            _press(VK_CONTROL, ord(SHORTCUTS[wanted]))
        elif wanted in KEYS:
            _press(KEYS[wanted])
        else:
            raise CannotDo(f"I'm not pressing {name or 'nothing'}.")

    def _find_window(self, name: str) -> wintypes.HWND:
        windows = _windows()
        match = best_match(name, list(windows))
        if not match:
            raise CannotDo(f"There's no {name or 'such'} window open. Use your eyes.")
        return wintypes.HWND(windows[match])

    def _switch(self, name: str) -> None:
        window = self._find_window(name)
        user32.ShowWindow(window, SW_RESTORE)
        user32.SetForegroundWindow(window)

    def _close(self, name: str) -> None:
        user32.PostMessageW(self._find_window(name), WM_CLOSE, 0, 0)  # polite: apps still ask about unsaved work

    def _minimize(self, name: str) -> None:
        if name.casefold() in ("", "all", "everything"):
            for handle in _windows().values():
                user32.ShowWindow(wintypes.HWND(handle), SW_MINIMIZE)
            return
        user32.ShowWindow(self._find_window(name), SW_MINIMIZE)
