"""Zib as a local, defensive security companion. He checks, watches and warns — never attacks.

Nothing here changes a setting or kills a process. It reads the machine's own state (Windows
Defender, firewall, running processes, open ports, plugged-in drives, local accounts) and reports
what looks wrong. Admin-only facts (BitLocker, the Security event log) degrade to an honest
"can't see that without admin" rather than a false all-clear.
"""
import logging
import subprocess
from dataclasses import dataclass

import psutil

CREATE_NO_WINDOW = 0x08000000
PS_TIMEOUT = 20.0
UPDATES_TIMEOUT = 55.0          # the Windows Update COM search is slow
STALE_SIGNATURE_DAYS = 7        # antivirus definitions older than this is a warning
# exe paths that have no business hosting a long-running program; a classic malware hideout
SKETCHY_DIRS = ("\\temp\\", "\\downloads\\", "\\appdata\\local\\temp\\", "\\windows\\temp\\",
                "\\$recycle.bin\\", "\\programdata\\temp\\")
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Check:
    name: str
    status: str   # "ok", "warn", or "unknown"
    detail: str


def run_ps(script: str, timeout: float = PS_TIMEOUT) -> str:
    """Run a read-only PowerShell snippet and return its stdout, or '' on any failure."""
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return done.stdout.strip()
    except Exception:
        log.warning("security command failed", exc_info=True)
        return ""


# ---- pure parsers (tested without PowerShell) -------------------------------------------------

def _truthy(value) -> bool:
    return str(value).strip().lower() in ("true", "1", "yes", "on", "enabled")


def parse_defender(data: dict) -> Check:
    if not data:
        return Check("Antivirus", "unknown", "Couldn't read Windows Defender's status.")
    av = _truthy(data.get("AntivirusEnabled"))
    rtp = _truthy(data.get("RealTimeProtectionEnabled"))
    age = int(data.get("AntivirusSignatureAge", 0) or 0)
    if not av or not rtp:
        return Check("Antivirus", "warn", "Windows Defender's real-time protection is OFF.")
    if age > STALE_SIGNATURE_DAYS:
        return Check("Antivirus", "warn", f"Defender's definitions are {age} days stale.")
    return Check("Antivirus", "ok", "Defender's on and up to date.")


def parse_firewall(profiles: list[dict]) -> Check:
    if not profiles:
        return Check("Firewall", "unknown", "Couldn't read the firewall.")
    off = [p.get("Name", "?") for p in profiles if not _truthy(p.get("Enabled"))]
    if off:
        return Check("Firewall", "warn", f"Firewall is OFF for: {', '.join(off)}.")
    return Check("Firewall", "ok", "Firewall's up on every profile.")


def parse_uac(value: str) -> Check:
    if value == "":
        return Check("UAC", "unknown", "Couldn't read UAC.")
    return Check("UAC", "ok", "UAC's on.") if _truthy(value) else \
        Check("UAC", "warn", "UAC (the 'are you sure?' prompt) is OFF.")


def parse_rdp(value: str) -> Check:
    if value == "":
        return Check("Remote Desktop", "unknown", "Couldn't read the Remote Desktop setting.")
    # fDenyTSConnections: 1 means RDP is denied (good), 0 means it's open
    return Check("Remote Desktop", "ok", "Remote Desktop's off.") if _truthy(value) else \
        Check("Remote Desktop", "warn", "Remote Desktop is ON — people can try to log in remotely.")


def parse_updates(value: str) -> Check:
    if value == "":
        return Check("Windows Update", "unknown", "Couldn't check for updates.")
    try:
        pending = int(value)
    except ValueError:
        return Check("Windows Update", "unknown", "Couldn't check for updates.")
    if pending == 0:
        return Check("Windows Update", "ok", "No updates waiting.")
    return Check("Windows Update", "warn", f"{pending} update{'s' if pending != 1 else ''} waiting to install.")


def parse_bitlocker(value: str) -> Check:
    if value == "":  # access denied for a non-admin, or no BitLocker
        return Check("Disk encryption", "unknown", "Can't see BitLocker without admin.")
    return Check("Disk encryption", "ok", "C: is encrypted.") if value.strip() in ("1", "On") else \
        Check("Disk encryption", "warn", "C: is NOT encrypted with BitLocker.")


def suspicious_process(name: str, exe: str) -> bool:
    """True if a program is running out of a directory malware likes to hide in."""
    low = (exe or "").lower()
    return bool(low) and any(hide in low for hide in SKETCHY_DIRS)


def new_items(previous: set, current: set) -> set:
    return current - previous


# ---- posture checkup --------------------------------------------------------------------------

def _json_ps(script: str, timeout: float = PS_TIMEOUT):
    import json
    raw = run_ps(script, timeout)
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def checkup(include_slow: bool = True) -> tuple[Check, ...]:
    """Read the machine's security posture. include_slow adds the slow Windows Update search."""
    checks = [
        parse_defender(_json_ps(
            "Get-MpComputerStatus | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,"
            "AntivirusSignatureAge | ConvertTo-Json -Compress") or {}),
        parse_firewall(_as_list(_json_ps(
            "Get-NetFirewallProfile | Select-Object Name,Enabled | ConvertTo-Json -Compress"))),
        parse_uac(run_ps(
            "(Get-ItemProperty HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System)"
            ".EnableLUA")),
        parse_rdp(run_ps(
            '(Get-ItemProperty "HKLM:\\System\\CurrentControlSet\\Control\\Terminal Server")'
            ".fDenyTSConnections")),
        parse_bitlocker(run_ps(
            "try{(Get-BitLockerVolume -MountPoint C: -ErrorAction Stop).ProtectionStatus}catch{''}")),
    ]
    if include_slow:
        checks.append(parse_updates(run_ps(
            "try{(New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()."
            "Search('IsInstalled=0 and IsHidden=0').Updates.Count}catch{''}", UPDATES_TIMEOUT)))
    return tuple(checks)


def _as_list(value) -> list[dict]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


# ---- live watchguard: processes and open ports ------------------------------------------------

def _real_ports() -> set[int]:
    return {c.laddr.port for c in psutil.net_connections(kind="inet")
            if c.status == psutil.CONN_LISTEN and c.laddr}


def _real_procs() -> dict[int, tuple[str, str]]:
    procs = {}
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            procs[proc.info["pid"]] = (proc.info["name"] or "?", proc.info["exe"] or "")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return procs


class Watchguard:
    """Notices new listening ports and sketchy new processes since the last look."""

    def __init__(self, list_ports=_real_ports, list_procs=_real_procs) -> None:
        self._list_ports, self._list_procs = list_ports, list_procs
        self._ports: set[int] | None = None   # None until the first scan sets a baseline
        self._procs: dict[int, tuple[str, str]] | None = None

    def scan(self) -> list[str]:
        ports, procs = set(self._list_ports()), dict(self._list_procs())
        if self._ports is None:
            self._ports, self._procs = ports, procs
            return []  # first look is just the baseline; nothing is "new" yet
        alerts = [f"Heads up — something just opened port {port} to listen for connections."
                  for port in sorted(new_items(self._ports, ports))]
        for pid, (name, exe) in procs.items():
            if pid not in self._procs and suspicious_process(name, exe):
                alerts.append(f"Something fishy started up: {name}, running out of {exe}. Didn't like that.")
        self._ports, self._procs = ports, procs
        return alerts


# ---- intrusion alerts: new drives and new accounts --------------------------------------------

def _real_usb() -> set[str]:
    raw = run_ps("Get-Disk | Where-Object BusType -eq 'USB' | "
                 "ForEach-Object { \"$($_.Number):$($_.FriendlyName)\" }")
    return {line.strip() for line in raw.splitlines() if line.strip()}


def _real_users() -> set[str]:
    raw = run_ps("Get-LocalUser | Where-Object Enabled | ForEach-Object { $_.Name }")
    return {line.strip() for line in raw.splitlines() if line.strip()}


class Intrusion:
    """Notices a drive being plugged in or a new user account appearing."""

    def __init__(self, list_usb=_real_usb, list_users=_real_users) -> None:
        self._list_usb, self._list_users = list_usb, list_users
        self._usb: set[str] | None = None
        self._users: set[str] | None = None

    def scan(self) -> list[str]:
        usb, users = set(self._list_usb()), set(self._list_users())
        if self._usb is None:
            self._usb, self._users = usb, users
            return []
        alerts = []
        for drive in sorted(new_items(self._usb, usb)):
            alerts.append(f"A USB drive just got plugged in: {drive.split(':', 1)[-1]}. Hope that was you.")
        for account in sorted(new_items(self._users, users)):
            alerts.append(f"Whoa — a new user account appeared on this PC: {account}. That's a big deal.")
        self._usb, self._users = usb, users
        return alerts
