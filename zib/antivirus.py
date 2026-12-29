"""Virus scans and threat alerts, done by Windows' own Microsoft Defender.

Zib only asks Defender to scan and reads what it found. Nothing here can turn protection off, allow a
threat, or restore one. What to scan comes from the user's own words, never from the model, and results
are spoken as fixed lines, because file and threat names are chosen by whoever made the malware.
"""
import ctypes
import json
import logging
import ntpath
import os
import re
import subprocess
import threading
import winreg
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from zib import clipboard

CREATE_NO_WINDOW = 0x08000000
READ_TIMEOUT = 30.0
SCAN_TIMEOUTS = {"quick": 60 * 60.0, "path": 4 * 60 * 60.0, "full": 24 * 60 * 60.0}
SCAN_TYPES = {"quick": "1", "full": "2", "path": "3"}
MAX_NAME = 80
MAX_ALERTS = 3  # say this many threats by name, then just count the rest
log = logging.getLogger(__name__)

CHECK_IT = "Open Windows Security and look at Protection history."
CLEAN_LINE = "Scan's done. Defender found nothing. Try not to ruin it."
UNSURE_LINE = f"That scan didn't finish cleanly, so I'm not telling you it's safe. {CHECK_IT}"
SKIPPED_LINE = "Defender skipped that because it's on your exclusion list, so it did NOT get checked."
BUSY_LINE = "I'm already running a scan. One goddamn thing at a time."
REFUSED_LINES = {
    "missing": "I can't find that on this PC, so I'm not scanning it. Check the path.",
    "unclear": "Scan what? Say my PC, my downloads, a full path, or copy one file and say scan this file.",
}
STARTED_LINES = {
    "quick": "Fine, Defender's doing a quick scan. Takes a few minutes. I'll tell you what it finds.",
    "full": "Ugh, a full scan. That can take hours and slow things down. I'll yell when it's done.",
    "path": "Fine, Defender's scanning it now. I'll tell you what it finds.",
}

_BAD = r"(?:any )?(?:virus(?:es)?|malware|threats?|trojans?|spyware)"
_DEPTH = r"(?:quick|full|deep|complete|virus|malware|antivirus|defender)"
_LEAD = r"(?:you|should|let'?s|said|to|please|and|now|zib|just|then|go|ok|okay|hey|also|so|fine|yeah|yes|defender)"
# "scan X", "check X for viruses" and "run a scan (on X)": each captures what follows as the thing to scan.
_VERB = re.compile(rf"(?:^|[,;.!?]\s*|\b{_LEAD}\W+)(?P<how>{_DEPTH} )?scan\b(?P<what>.*)", re.I | re.S)
_CHECK = re.compile(rf"\bcheck (?P<what>.+?)(?= for {_BAD}\b)", re.I | re.S)
_NOUN = re.compile(rf"\b(?:run|running|do|doing|start|perform|give me|(?:need|want|like)(?= an? {_DEPTH}))(?P<how>(?: (?:me|a|an|the|another|{_DEPTH}))*) scan\b(?P<what>.*)", re.I | re.S)
_REFUSAL = re.compile(r"\b(don'?t|do not|never|stop|cancel|did(n'?t)?|when|how|why|what|should (i|we))\b[^,;.!?]*$", re.I)
_LATER = re.compile(r"\bremind\b", re.I)

_TAIL = (rf"(?:\W+(?:for {_BAD}|for me|please|right now|now|again|quickly|today|asap|thanks|thank you|zib|ok|okay|dude|man|"
         r"(?:with|using) (?:windows |microsoft )?defender|and (?:tell|let|see|show|report)\b.*|(?:to|because|since|before|if)\b.*))*\W*")
_PC = re.compile(rf"(?:(?:my|the|this|whole|entire|full|desktop)\s+)*(?:pc|computer|system|machine|laptop|everything){_TAIL}|{_TAIL}", re.I | re.S)
_FOLDER = re.compile(rf"(?:(?:my|the|this|whole|entire)\s+)*(downloads?|desktop|documents)(?: folder)?{_TAIL}", re.I | re.S)
_COPIED = re.compile(rf"(?:(?:this|that|the) (?:copied )?(?:file|folder|download|zip|program|installer)|(?:what|that|this) i (?:just )?copied){_TAIL}", re.I | re.S)
_IT = re.compile(rf"(?:it|this|that){_TAIL}", re.I | re.S)
_I_COPIED = re.compile(r"\bi (just )?copied\b", re.I)
_FULL = re.compile(r"\b(full|whole|entire|deep|complete|everything)\b", re.I)
_SOMETHING = re.compile(r"(my|the|this|that|it|on|of|in)\b|\S+\.\w{2,4}\b|[a-z]:", re.I)
_NETWORK = re.compile(r'(^|[\s"])(\\\\|//)\S')
_PATH = re.compile(r'(?:(?:the|this|my|file|folder|program|at|in)\s+)*"?([a-z]:[\\/].*)', re.I | re.S)
_AFTER_PATH = re.compile(rf"\s+(for {_BAD}|for me|please|right now|now|again|thanks|zib)\W*$", re.I)
_DRIVE_REMOTE = 4


@dataclass(frozen=True)
class Target:
    kind: str       # quick, full, path; or missing/unclear, which are explained and never scanned
    path: str = ""


@dataclass(frozen=True)
class Detection:
    id: str
    name: str
    where: str
    outcome: str    # handled, active, failed or allowed


# ---- what the user asked for ------------------------------------------------------------------

def known_folder(name: str) -> str:
    """Where Windows really keeps Downloads, Desktop or Documents (they are often moved to OneDrive)."""
    values = {"downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "desktop": "Desktop", "documents": "Personal"}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            return os.path.expandvars(winreg.QueryValueEx(key, values[name])[0])
    except OSError:
        return os.path.join(os.path.expanduser("~"), name.capitalize())


def _is_remote(path: str) -> bool:
    """True for a network path, however it is spelled. Opening one can send Windows sign-in details to it."""
    path = os.path.normpath(path)
    if path.startswith("\\\\"):
        return True
    if ctypes.windll.kernel32.GetDriveTypeW(ntpath.splitdrive(path)[0] + "\\") == _DRIVE_REMOTE:
        return True
    for step in (*reversed(Path(path).parents), Path(path)):  # from the top, so no link is followed unchecked
        try:
            link = os.readlink(step)
        except (OSError, ValueError):
            continue  # not a link
        link = link.removeprefix("\\\\?\\")
        if link.upper().startswith("UNC\\") or link.startswith("\\\\"):
            return True
    return False


def _path_target(raw: str) -> Target:
    """The path in `raw`, allowing only for polite words after it. Never a shorter path than was named."""
    raw = raw.strip()
    if '"' in raw:
        raw = raw.partition('"')[0]
    while True:
        candidate = raw.strip(" \t\r\n'?!,;").rstrip(".")
        if not candidate or _is_remote(candidate):
            return Target("missing")
        if os.path.exists(candidate):
            return Target("path", os.path.normpath(candidate))
        shorter = _AFTER_PATH.sub("", raw)
        if shorter == raw:
            return Target("missing")
        raw = shorter


def _copied_target(copied: Callable[[], list[str]]) -> Target:
    files = copied()
    return _path_target(files[0]) if len(files) == 1 else Target("unclear")


def _find_request(text: str) -> re.Match | None:
    """The part of `text` that asks for a scan now, skipping "don't scan" and "did you scan"."""
    if _LATER.search(text):
        return None
    for pattern in (_NOUN, _CHECK, _VERB):
        found = pattern.search(text)
        if found and not _REFUSAL.search(text[:found.start("what")]):
            return found
    return None


def parse_target(text: str, copied: Callable[[], list[str]] = clipboard.read_files) -> Target | None:
    """What the user wants scanned, or None if they did not ask for a scan.

    Anything named that is not understood is "unclear". It must never quietly become a different scan.
    """
    found = _find_request(text)
    if not found:
        return None
    what = found.group("what").strip()
    if _NETWORK.search(what):
        return Target("missing")
    what = re.sub(r"^(on|of|in|through|over)\s+", "", what, flags=re.I) if found.re is _NOUN else what
    path = _PATH.match(what)
    if path:
        return _path_target(path.group(1))
    what = re.split(r"[,;!?]|\.(?:\s|$)", what)[0].strip()
    folder = _FOLDER.fullmatch(what)
    if _COPIED.fullmatch(what) or (_IT.fullmatch(what) and _I_COPIED.search(text)):
        return _copied_target(copied)
    if folder:
        name = folder.group(1).lower()
        return _path_target(known_folder("downloads" if name == "download" else name))
    if _PC.fullmatch(what) or _PC.fullmatch(f" {what}"):  # the space lets a bare "for viruses" match
        how = found.groupdict().get("how") or ""
        return Target("full" if _FULL.search(f"{how} {what}") else "quick")
    return Target("unclear") if found.re is not _VERB or _SOMETHING.match(what) else None


def mentions_scan(text: str) -> bool:
    """True if they seem to want a scan, however it was put, so silence would be misleading."""
    found = re.search(r"\bscan\b", text, re.I)
    return bool(found) and not _REFUSAL.search(text[:found.start()]) and not _LATER.search(text)


# ---- what Defender has found ------------------------------------------------------------------

_READ_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$names = @{}
Get-MpThreat | ForEach-Object { $names["$($_.ThreatID)"] = $_.ThreatName }
$found = @(Get-MpThreatDetection | ForEach-Object { [pscustomobject]@{
    DetectionID = $_.DetectionID; ThreatName = $names["$($_.ThreatID)"]
    ThreatStatusID = [int]$_.ThreatStatusID; Resources = [string[]]$_.Resources } })
ConvertTo-Json -InputObject $found -Compress -Depth 3
"""
# Defender's ThreatStatusID. Anything not listed counts as still active, never as dealt with.
_OUTCOMES = {2: "handled", 3: "handled", 4: "handled", 6: "handled", 5: "allowed",
             102: "failed", 103: "failed", 104: "failed", 105: "failed", 107: "failed"}


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w .:/()+-]", " ", str(text or "")).split())[:MAX_NAME]


def _file_name(resources) -> str:
    first = resources if isinstance(resources, str) else (resources or [""])[0]
    path = str(first).partition(":_")[2] or str(first)
    return _plain(ntpath.basename(path.partition("->")[0]))


def parse_detections(raw) -> tuple[Detection, ...] | None:
    """Defender's history, or None if it could not be read (which is not the same as empty)."""
    if raw is None:
        return None
    return tuple(Detection(str(item.get("DetectionID")), _plain(item.get("ThreatName")) or "something nasty",
                           _file_name(item.get("Resources")), _OUTCOMES.get(item.get("ThreatStatusID"), "active"))
                 for item in (raw if isinstance(raw, list) else [raw]))


def read_detections() -> tuple[Detection, ...] | None:
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _READ_SCRIPT], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=READ_TIMEOUT, creationflags=CREATE_NO_WINDOW)
        return parse_detections(json.loads(done.stdout)) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        log.warning("could not read Defender's history", exc_info=True)
        return None


def alert_line(found: Detection) -> str:
    where = f" in {found.where}" if found.where else ""
    if found.outcome == "handled":
        return f"Defender caught {found.name}{where} and dealt with it. Maybe stop downloading garbage."
    if found.outcome == "allowed":
        return f"{found.name}{where} is a known threat, and it's set to allowed. If that wasn't you, {CHECK_IT[0].lower()}{CHECK_IT[1:]}"
    if found.outcome == "failed":
        return f"Bad news. Defender found {found.name}{where} and could NOT get rid of it. {CHECK_IT}"
    return f"Heads up, Defender just found {found.name}{where} and it's not dealt with yet. {CHECK_IT}"


class ThreatWatch:
    """Speaks up when Defender finds something, and again if how it ended changes."""

    def __init__(self, read: Callable[[], tuple[Detection, ...] | None] = read_detections) -> None:
        self._read = read
        self._seen: dict[str, str] | None = None  # None until the first good read

    def scan(self) -> list[str]:
        found = self._read()
        if found is None:
            return []
        if self._seen is None:  # old history is not news, but a threat still sitting there is
            news = [d for d in found if d.outcome in ("active", "failed")]
        else:
            news = [d for d in found if self._seen.get(d.id) != d.outcome]
        self._seen = {d.id: d.outcome for d in found}
        lines = [alert_line(d) for d in news[:MAX_ALERTS]]
        extra = len(news) - MAX_ALERTS
        return [*lines, f"And {extra} more. {CHECK_IT}"] if extra > 0 else lines


# ---- running a scan ---------------------------------------------------------------------------

def command(target: Target) -> list[str]:
    program = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Windows Defender", "MpCmdRun.exe")
    where = ["-File", target.path] if target.kind == "path" else []
    return [program, "-Scan", "-ScanType", SCAN_TYPES[target.kind], *where]


def run_scan(target: Target) -> tuple[int | None, str]:
    """Defender's exit code (None if it ran out of time) and what it printed."""
    try:
        done = subprocess.run(command(target), capture_output=True, text=True, errors="replace",
                              timeout=SCAN_TIMEOUTS[target.kind], creationflags=CREATE_NO_WINDOW)
        return done.returncode, done.stdout
    except subprocess.TimeoutExpired:
        return None, ""


def scan_lines(code: int | None, output: str, before: tuple[Detection, ...] | None,
               after: tuple[Detection, ...] | None) -> list[str]:
    """What to say about a finished scan. Clean needs the exit code, the text and the history to agree."""
    known = {d.id for d in before or ()}
    recorded = [d for d in after or () if d.id not in known] if before is not None else []
    printed = re.findall(r"^\s*Threat\s*:\s*(\S.*)$", output, re.M)
    count = max(len(recorded), len(printed))
    if count:
        name = recorded[0].name if recorded else _plain(printed[0])
        first = f"Scan's done. Defender found {count} threat{'s' if count > 1 else ''}, including {name}."
        is_settled = code == 0 and all(d.outcome == "handled" for d in recorded)
        return [first, "It says it dealt with it." if is_settled else f"It's not all dealt with. {CHECK_IT}"]
    if "skipped" in output.lower():
        return [SKIPPED_LINE]
    if code != 0 or before is None or after is None:
        return [UNSURE_LINE]
    return [CLEAN_LINE]


def memory_note(lines: list[str]) -> str:
    """The result without the threat's name, so it is safe to keep in the chat the model reads."""
    return " ".join([lines[0].partition(", including")[0], *lines[1:]])


def in_background(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="security", daemon=True).start()


class Scanner:
    """Runs one Defender scan at a time in the background."""

    def __init__(self, run=run_scan, read=read_detections, spawn: Callable[[Callable[[], None]], None] = in_background) -> None:
        self._run, self._read, self._spawn = run, read, spawn
        self._lock = threading.Lock()

    @property
    def is_busy(self) -> bool:
        return self._lock.locked()

    def start(self, target: Target, done: Callable[[list[str]], None]) -> bool:
        """Start a scan and call `done` with what to say. False if one is already running."""
        if not self._lock.acquire(blocking=False):
            return False

        def job() -> None:
            lines = [UNSURE_LINE]
            try:
                before = self._read()
                code, output = self._run(target)
                lines = scan_lines(code, output, before, self._read())
                log.info("%s scan ended with code %s", target.kind, code)
            except Exception:
                log.exception("the scan failed")
            finally:
                self._lock.release()
                done(lines)

        self._spawn(job)
        return True
