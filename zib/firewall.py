"""Cuts a program off from the internet, using Windows' own firewall, when the user asks.

Zib can add a block and take his own blocks away again. That is all: nothing here can turn the firewall
off, open a port, let a program through, or touch a rule he did not make. The user's own words pick the
program, he names the exact file and waits for a yes, and Windows then asks for permission itself.
"""
import base64
import ctypes
import json
import logging
import ntpath
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

import psutil

from zib import clean
from zib.antivirus import in_background, is_remote, plain
from zib.ears import NAMES

CREATE_NO_WINDOW = 0x08000000
READ_TIMEOUT = 10.0
SHORTCUTS_LAST = 600.0  # seconds before the Start menu is read again
MAX_REQUEST = 500  # nobody says more than this to block a program
CHANGE_TIMEOUT_MS = 60_000
GROUP = "Zib blocks"
MAX_LISTED = 5
log = logging.getLogger(__name__)

NEVER_LINE = "Nope. I block things, I don't open holes. Turning the firewall off or opening ports is on you."
WEBSITE_LINE = "I can block programs, not websites. Name a program."
PROTECTED_LINE = "Not touching that one. It's part of Windows, Microsoft Defender, or me."
AMBIGUOUS_LINE = "More than one program goes by that name, and I'm not guessing. Give me the full path."
NOT_A_PROGRAM_LINE = "That's not a program on this PC. Give me the full path to its exe."
STUB_LINE = "All I can find is its updater, not the program itself. Open it, then ask me again."
NOT_MINE_LINE = "I'm not blocking that. If something else is, that's between you and Windows."
NONE_LINE = "Nothing. I haven't blocked a damn thing."
UNREADABLE_LINE = "I can't read the firewall right now, so I'm not touching it."
ASKING_LINE = "Windows is about to ask if that's okay. Click yes, or nothing happens."
BUSY_LINE = "I'm still waiting on the last firewall change. One goddamn thing at a time."
DECLINED_LINE = "You told Windows no, so nothing changed."
FAILED_LINE = "That didn't fully take, so don't count on it. Ask me what's blocked to see where it stands."
OFF_LINE = "But your firewall is OFF, so that block does nothing until you turn it back on."


@dataclass(frozen=True)
class Order:
    kind: str             # block, unblock, list, never or website
    name: str = ""
    is_sure: bool = True  # False when it might not be about a program at all, like "block my ex"


@dataclass(frozen=True)
class Rule:
    id: str
    path: str
    way: str              # in or out
    is_enabled: bool


@dataclass(frozen=True)
class Job:
    kind: str             # block or unblock
    paths: tuple[str, ...]
    rules: tuple[str, ...] = ()  # for unblock: the names of Zib's own rules to remove


@dataclass(frozen=True)
class Reply:
    line: str
    offer: Job | None = None  # do this if they say yes
    start: Job | None = None  # do this now


# ---- what the user asked for ------------------------------------------------------------------

_YES = r"(?:yes|yeah|yep|yup|sure)"
LEAD = (rf"^\W*(?:(?:{NAMES}|{_YES}|hey|yo|ok|okay|alright|all right|so|well|um|uh|oh|actually|please|now|just|then|let'?s|go ahead and|go|i said|"
         r"(?:can|could|will|would) you|can we|i wanna|(?:i want|i need|i'?d like|i would like)(?: you)? to)\W+)*")
_NET = r"(?:(?:the|my) )?(?:internet|network|web|online|wi-?fi|(?:windows )?firewall)(?: access)?"
_END = r"(?:\W+(?:please|now|right now|again|for me|zib|thanks|completely|entirely))*(?:,\s*(?:" + NAMES + r"))?\W*$"
_THING = r"(?P<name>.+?)"
_USING = r"(?:(?:using|accessing|reaching|connecting to|getting on to|getting on|getting|going|talking to)\s+)"
_BLOCK = tuple(re.compile(LEAD + form + _END, re.I) for form in (
    rf"(?P<verb>block|ban)\s+(?:{_NET}\s+(?:for|to|from|on)\s+){_THING}",
    rf"(?P<verb>block|ban|cut off|cut|kill)\s+{_THING}(?:'s|s')\s+{_NET}",
    rf"(?P<verb>block|ban)\s+{_THING}\s+(?:from|off|of|in|with|on)\s+{_USING}?{_NET}",
    # "keep Chrome on the internet" is the opposite of a block, so these need "off", "from" or "using".
    rf"(?P<verb>cut off|cut|stop|keep|prevent|disconnect)\s+{_THING}\s+(?:(?:off\s+)?from\s+{_USING}?|off\s+(?:of\s+)?|{_USING}){_NET}",
))
_BARE_BLOCK = re.compile(rf"{LEAD}block\s+{_THING}{_END}", re.I)
_UNBLOCK = tuple(re.compile(LEAD + form + _END, re.I) for form in (
    rf"unblock\s+{_THING}(?:\s+(?:from|on|in)\s+{_NET})?",
    rf"(?:let|allow)\s+{_THING}\s+(?:to\s+)?(?:(?:back|go|get|use|access|through|on|onto|to|past)\s+)+{_NET}",
))
_THE_FIREWALL = r"(?:(?:all|of|my|the|windows|defender)\s+)*firewall\b"
_NEVER = re.compile(
    LEAD + rf"(?:(?:disable|kill|reset|pause|bypass|delete|remove|stop|lower|uninstall)\s+{_THE_FIREWALL}"
    rf"|(?:turn|switch|shut|take)\s+(?:off|down)\s+{_THE_FIREWALL}|(?:turn|switch|shut|take)\s+{_THE_FIREWALL}\s+(?:off|down)\b|open (?:up )?(?:(?:a|an|the|some|my|firewall) )*ports?\b)", re.I)
_LIST = re.compile(
    LEAD + r"(?:(?:what|who|which|anything|list|show|tell me what)\b.*\bblocked(?: (?:right now|from .*|by .*|in .*|apps?|programs?))?"
    r"|(?:is|are) (?P<name>.+?) (?:still |being )?blocked(?: (?:from|by|in|on) .*)?)\W*$", re.I)
_ABOUT_BLOCKS = re.compile(  # words that make it plainly about Zib's blocks, not a blocked sink
    r"\b(?:(?:have|did|are|do) you (?:still )?block(?:ed|ing)?|blocked (?:apps?|programs?)|(?:apps?|programs?) (?:are |is |have |did |you )*blocked|"
    r"internet|firewall|what(?:'s| is) blocked)\b", re.I)
_EVERYTHING = re.compile(r"(?:everything|all|all of (?:them|it)|them all|all (?:the |my )?(?:apps|programs))", re.I)
_WEBSITE = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+(?!exe\b)[a-z]{2,}(?:/\S*)?", re.I)
_SAME_THING = re.compile(rf"{LEAD}(?:block|cut) (?:it|that)(?: off)?(?: from {_NET})?{_END}", re.I)
_SAYS_YES = re.compile(rf"^\W*{_YES}\b", re.I)
_DRIVE_PATH = re.compile(r"[a-z]:[\\/]", re.I)


def _tidy(name: str) -> str:
    name = name.strip(" \t\"'?!,;")
    if _DRIVE_PATH.match(name):
        return name
    name = re.sub(r"^(?:the|my|this)\s+", "", name, flags=re.I)
    return re.sub(r"\s+(?:app|program|application)$", "", name, flags=re.I)


def parse_order(text: str) -> Order | None:
    """What they want from the firewall, or None if they were not asking for anything."""
    if len(text) > MAX_REQUEST:
        return None
    if _NEVER.search(text):
        return Order("never")
    if found := _LIST.search(text):
        return Order("list", _tidy(found["name"] or ""), is_sure=bool(_ABOUT_BLOCKS.search(text)))
    for pattern in _UNBLOCK:
        if found := pattern.search(text):
            name = _tidy(found["name"])
            is_sure = bool(_EVERYTHING.fullmatch(name) or re.search(rf"\bfirewall\b|{LEAD}unblock\b.*\binternet\b", text, re.I))
            return Order("unblock", name, is_sure)
    for pattern in (*_BLOCK, _BARE_BLOCK):
        found = pattern.search(text)
        if not found:
            continue
        name = _tidy(found["name"])
        if _WEBSITE.fullmatch(name):
            return Order("website")
        is_block = found.groupdict().get("verb", "").casefold() in ("block", "ban")
        return Order("block", name, is_sure=is_block and pattern is not _BARE_BLOCK)
    return None


def is_yes(text: str, offered: object) -> bool:
    """True for a yes that repeats the offer, like "yes, block it" or "yeah, block Steam"."""
    if not isinstance(offered, Job) or len(text) > MAX_REQUEST:
        return False
    if _SAME_THING.search(text):
        return True
    order = parse_order(text) if _SAYS_YES.search(text) else None
    return bool(order) and order.kind == "block" and _stem(order.name) in {_stem(path) for path in offered.paths}


# ---- finding the program ----------------------------------------------------------------------

_SHORTCUT_SCRIPT = """
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$shell = New-Object -ComObject WScript.Shell
$found = @(Get-ChildItem "$env:ProgramData\\Microsoft\\Windows\\Start Menu", "$env:APPDATA\\Microsoft\\Windows\\Start Menu" -Recurse -Filter *.lnk |
    ForEach-Object { [pscustomobject]@{ Name = $_.BaseName; Path = $shell.CreateShortcut($_.FullName).TargetPath } } |
    Where-Object { $_.Path -like '*.exe' })
ConvertTo-Json -InputObject $found -Compress
"""
_READ_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$policy = New-Object -ComObject HNetCfg.FwPolicy2
$current = @(1, 2, 4 | Where-Object { $policy.CurrentProfileTypes -band $_ })
$rules = @($policy.Rules | Where-Object { $_.Grouping -ceq 'Zib blocks' -and $_.Action -eq 0 } | ForEach-Object { [pscustomobject]@{
    Id = $_.Name; Path = $_.ApplicationName; Way = [int]$_.Direction; Enabled = [bool]$_.Enabled } })
ConvertTo-Json -Compress -Depth 3 -InputObject ([pscustomobject]@{
    Rules = $rules; IsOn = -not @($current | Where-Object { -not $policy.FirewallEnabled($_) }).Count })
"""
_UPDATER_NAMES = {"update.exe", "updater.exe", "squirrel.exe"}
_VERSION_FOLDER = re.compile(r"\\[^\\]*\d+\.\d+[^\\]*\\")


def _powershell(script: str):
    done = subprocess.run([_powershell_path(), "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=READ_TIMEOUT, creationflags=CREATE_NO_WINDOW)
    return json.loads(done.stdout) if done.returncode == 0 and done.stdout.strip() else None


def _system_folder() -> str:
    folder = ctypes.create_unicode_buffer(260)  # asked of Windows, since another program could change %SystemRoot%
    ctypes.windll.kernel32.GetSystemDirectoryW(folder, 260)
    return folder.value


def _powershell_path() -> str:
    return os.path.join(_system_folder(), "WindowsPowerShell", "v1.0", "powershell.exe")


def list_shortcuts() -> list[tuple[str, str]]:
    try:
        return [(item["Name"], item["Path"]) for item in _powershell(_SHORTCUT_SCRIPT) or []]
    except (OSError, ValueError, subprocess.SubprocessError):
        log.warning("could not read the Start menu", exc_info=True)
        return []


def list_running() -> list[str]:
    return [p.info["exe"] for p in psutil.process_iter(["exe"]) if p.info["exe"]]


def read_rules() -> tuple[tuple[Rule, ...], bool] | None:
    """Zib's own blocks and whether the firewall is on, or None if Windows would not say."""
    try:
        found = _powershell(_READ_SCRIPT)
        return (tuple(Rule(r["Id"], r["Path"], "in" if r["Way"] == 1 else "out", r["Enabled"]) for r in found["Rules"]),
                bool(found["IsOn"])) if found else None
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        log.warning("could not read the firewall", exc_info=True)
        return None


def _protected_folders() -> tuple[str, ...]:
    windows = os.path.dirname(_system_folder())
    places = (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramData", r"C:\ProgramData") + r"\Microsoft")
    return (windows, *(os.path.join(place, name) for place in places for name in ("Windows Defender", "Windows Defender Advanced Threat Protection")))


def _is_protected(path: str) -> bool:
    path = os.path.normcase(path)
    own = {os.path.normcase(os.path.realpath(p)) for p in (sys.executable, getattr(sys, "_base_executable", sys.executable))}
    return path in own or os.path.normcase(sys.executable) == path or any(
        path.startswith(os.path.normcase(folder) + "\\") for folder in _protected_folders())


def _stem(path: str) -> str:
    return ntpath.splitext(ntpath.basename(path))[0].casefold()


def _different(paths: list[str]) -> list[str]:
    return list({os.path.normcase(os.path.normpath(path)): path for path in paths}.values())


def find_programs(name: str, shortcuts: list[tuple[str, str]], running: list[str]) -> list[str]:
    """Every program that goes by `name`: exact names first, then whole words of a Start menu name."""
    wanted = re.sub(r"\.exe$", "", name.casefold())
    exact = [path for label, path in shortcuts if wanted in (label.casefold(), _stem(path))]
    exact += [path for path in running if _stem(path) == wanted]
    if exact:
        real = [path for path in exact if ntpath.basename(path).casefold() not in _UPDATER_NAMES]
        return _different(real or exact)
    words = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)")
    return _different([path for label, path in shortcuts if words.search(label.casefold())])


# ---- the only part that runs as administrator -------------------------------------------------

# Names and paths only ever arrive as data, decoded inside the script, so none of them can become a command.
_ADMIN_SCRIPT = """
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\\Modules"
try {
    $job = ConvertFrom-Json ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('%s')))
    $policy = New-Object -ComObject HNetCfg.FwPolicy2
    if ($job.kind -ceq 'block') {
        foreach ($path in @($job.paths)) { foreach ($way in 1, 2) {
            $rule = New-Object -ComObject HNetCfg.FWRule
            $rule.Name = 'Zib block ' + $job.tag + $(if ($way -eq 1) { ' in' } else { ' out' })
            $rule.Description = 'Added by Zib because you asked. Safe to delete.'
            $rule.ApplicationName = $path
            $rule.Direction = $way
            $rule.Action = 0
            $rule.Profiles = 0x7fffffff
            $rule.Grouping = 'Zib blocks'
            $rule.Enabled = $true
            [void]$policy.Rules.Add($rule)
        } }
    } else {
        foreach ($name in @($job.rules)) {
            $same = @($policy.Rules | Where-Object { $_.Name -eq $name })
            if ($same.Count -eq 1 -and $same[0].Grouping -ceq 'Zib blocks' -and $same[0].Action -eq 0) { $policy.Rules.Remove($name) }
        }
    }
    exit 0
} catch { exit 1 }
"""


def admin_script(job: Job) -> str:
    data = json.dumps({"kind": job.kind, "paths": job.paths if job.kind == "block" else (), "rules": job.rules,
                       "tag": uuid.uuid4().hex[:12]})  # kept short, since Windows limits how long a command may be
    return _ADMIN_SCRIPT % base64.b64encode(data.encode()).decode()


class _ExecuteInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("mask", wintypes.ULONG), ("window", wintypes.HWND), ("verb", wintypes.LPCWSTR),
                ("file", wintypes.LPCWSTR), ("parameters", wintypes.LPCWSTR), ("folder", wintypes.LPCWSTR), ("show", ctypes.c_int),
                ("instance", wintypes.HINSTANCE), ("id_list", ctypes.c_void_p), ("class_name", wintypes.LPCWSTR),
                ("class_key", wintypes.HKEY), ("hotkey", wintypes.DWORD), ("icon", wintypes.HANDLE), ("process", wintypes.HANDLE)]


_KEEP_PROCESS, _NO_ERROR_BOX, _USER_SAID_NO = 0x40, 0x400, 1223


def run_as_admin(script: str) -> str:
    """Windows asks the user first. Returns "ok", "declined" or "failed"."""
    shell32, kernel32 = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    info = _ExecuteInfo(mask=_KEEP_PROCESS | _NO_ERROR_BOX, verb="runas", file=_powershell_path(), folder=_system_folder(), show=0,
                        parameters=f"-NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand {encoded}")
    info.size = ctypes.sizeof(info)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return "declined" if ctypes.get_last_error() == _USER_SAID_NO else "failed"
    if not info.process:
        return "failed"
    try:
        code = wintypes.DWORD(1)
        if kernel32.WaitForSingleObject(info.process, CHANGE_TIMEOUT_MS) == 0:
            kernel32.GetExitCodeProcess(info.process, ctypes.byref(code))
        return "ok" if code.value == 0 else "failed"
    finally:
        kernel32.CloseHandle(info.process)


# ---- putting it together ----------------------------------------------------------------------

def _names(paths) -> str:
    names = list(dict.fromkeys(plain(ntpath.basename(path)) for path in paths))
    extra = len(names) - MAX_LISTED
    return ", ".join(names[:MAX_LISTED]) + (f" and {extra} more" if extra > 0 else "")


def _blocked_paths(rules: tuple[Rule, ...]) -> set[str]:
    """Programs with a working block in both directions."""
    ways: dict[str, set[str]] = {}
    for rule in rules:
        if rule.is_enabled:
            ways.setdefault(os.path.normcase(rule.path), set()).add(rule.way)
    return {path for path, found in ways.items() if found == {"in", "out"}}


def memory_note(lines: list[str]) -> str:
    """The result without the program's name, which whoever made the program chose."""
    if lines[0] in (FAILED_LINE, DECLINED_LINE):
        return lines[0]
    return "That firewall change worked." + (f" {OFF_LINE}" if OFF_LINE in lines else "")


class Firewall:
    """Decides what to say about a firewall request, and makes one change at a time."""

    def __init__(self, shortcuts=list_shortcuts, running=list_running, read=read_rules, elevate=run_as_admin,
                 spawn: Callable[[Callable[[], None]], None] = in_background) -> None:
        self._shortcuts, self._running = shortcuts, running
        self._read, self._elevate, self._spawn = read, elevate, spawn
        self._lock = threading.Lock()
        self._known: list[tuple[str, str]] = []
        self._known_until = 0.0

    def _find(self, name: str) -> list[str]:
        if time.monotonic() > self._known_until or not self._known:
            self._known, self._known_until = self._shortcuts(), time.monotonic() + SHORTCUTS_LAST
        return find_programs(name, self._known, self._running())

    def handle(self, text: str) -> Reply | None:
        """What to answer, or None if this was not about the firewall."""
        order = parse_order(text)
        if not order:
            return None
        if order.kind in ("never", "website"):
            return Reply(NEVER_LINE if order.kind == "never" else WEBSITE_LINE)
        if order.kind == "block":
            return self._block(order)
        if not order.is_sure and not order.name:
            return None
        state = self._read()
        if state is None:
            return Reply(UNREADABLE_LINE) if order.is_sure else None
        if not order.is_sure and not self._named(order.name, state[0]) and not self._find(order.name):
            return None  # "unblock my sinuses", "is the road blocked": not about a program at all
        return self._list(*state) if order.kind == "list" else self._unblock(order.name, state[0])

    @staticmethod
    def _named(name: str, rules: tuple[Rule, ...]) -> list[str]:
        """Zib's blocked programs that go by this name or path."""
        wanted = os.path.normcase(name)
        return [path for path in _different([r.path for r in rules])
                if os.path.normcase(path) == wanted or (not _DRIVE_PATH.match(name) and _stem(path) == _stem(name))]

    def _block(self, order: Order) -> Reply | None:
        if _DRIVE_PATH.match(order.name) or order.name.startswith(("\\\\", "//")):
            found = [order.name]
        else:
            found = self._find(order.name)
        if not found:
            return Reply(f"I can't find a program called {plain(order.name)}. Open it first, or give me its full path.") if order.is_sure else None
        if len(found) > 1:
            return Reply(AMBIGUOUS_LINE)
        if is_remote(found[0]) or not found[0].casefold().endswith(".exe") or not os.path.isfile(found[0]):
            return Reply(NOT_A_PROGRAM_LINE)
        path = os.path.realpath(found[0])  # the firewall goes by the real file, not a link to it
        if _is_protected(path) or _is_protected(found[0]):
            return Reply(PROTECTED_LINE)
        if ntpath.basename(path).casefold() in _UPDATER_NAMES and not _DRIVE_PATH.match(order.name):
            return Reply(STUB_LINE)
        state = self._read()
        if state is None:
            return Reply(UNREADABLE_LINE)
        name, folder = plain(ntpath.basename(path)), " ".join(ntpath.dirname(path).split())
        if os.path.normcase(path) in _blocked_paths(state[0]):
            return Reply(f"I'm already blocking {name}. Pay attention.")
        warning = " It moves every time it updates, so an update will undo this." if _VERSION_FOLDER.search(path) else ""
        return Reply(f"So, I cut {name} in {folder} off from the internet. Just that file, not its helpers.{warning} Say yes or drop it.",
                     offer=Job("block", (path,)))

    def _unblock(self, name: str, rules: tuple[Rule, ...]) -> Reply:
        paths = _different([rule.path for rule in rules])
        if not _EVERYTHING.fullmatch(name):
            named = self._named(name, rules)
            if not named and paths:
                real = {os.path.normcase(os.path.realpath(p)) for p in self._find(name) if not is_remote(p)}
                named = [path for path in paths if os.path.normcase(path) in real]
            paths = named
            if len(paths) > 1:
                return Reply(AMBIGUOUS_LINE)
        if not paths:
            return Reply(NOT_MINE_LINE)
        chosen = {os.path.normcase(path) for path in paths}
        return Reply("", start=Job("unblock", tuple(paths), tuple(r.id for r in rules if os.path.normcase(r.path) in chosen)))

    @staticmethod
    def _list(rules: tuple[Rule, ...], is_on: bool) -> Reply:
        working = _blocked_paths(rules)
        broken = [rule.path for rule in rules if os.path.normcase(rule.path) not in working]
        if not rules:
            return Reply(clean.tidy(NONE_LINE))
        lines = [f"I'm blocking {_names(r.path for r in rules if os.path.normcase(r.path) in working)}."] if working else []
        lines += [f"The block on {_names(broken)} is broken, so it may get through."] if broken else []
        return Reply(" ".join([*lines, *([] if is_on else [OFF_LINE])]))

    def start(self, job: Job, done: Callable[[list[str]], None]) -> bool:
        """Make the change and call `done` with what to say. False if another is still waiting."""
        if not self._lock.acquire(blocking=False):
            return False

        def change() -> None:
            lines = [FAILED_LINE]
            try:
                result = self._elevate(admin_script(job))
                log.info("firewall %s: %s", job.kind, result)
                lines = [DECLINED_LINE] if result == "declined" else self._outcome(job, self._read())
            except Exception:
                log.exception("the firewall change failed")
            finally:
                self._lock.release()
                done(lines)

        self._spawn(change)
        return True

    @staticmethod
    def _outcome(job: Job, state: tuple[tuple[Rule, ...], bool] | None) -> list[str]:
        """Goes by what the firewall says now, never by what was asked of it."""
        if state is None:
            return [FAILED_LINE]
        rules, is_on = state
        if job.kind == "unblock":
            left = {rule.id for rule in rules} & set(job.rules)
            return [FAILED_LINE] if left else [f"Fine, {_names(job.paths)} can use the internet again."]
        if not {os.path.normcase(path) for path in job.paths} <= _blocked_paths(rules):
            return [FAILED_LINE]
        return [f"{_names(job.paths)} is blocked. Say unblock when you miss it.", *([] if is_on else [OFF_LINE])]
