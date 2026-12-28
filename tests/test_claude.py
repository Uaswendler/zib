import json
import subprocess
import sys
import threading
import time

import pytest

from zib import claude
from zib.leash import Leash
from zib.claude import Claude, LimitReached, NotSignedIn, Request, clean_environment, command, count_use, parse_answer


def test_answer_is_read_and_errors_are_told_apart():
    assert parse_answer(json.dumps({"result": "Hi", "is_error": False})) == "Hi"
    with pytest.raises(NotSignedIn):
        parse_answer(json.dumps({"result": "Not logged in. Please run /login", "is_error": True}))
    for bad in ("nope", "[]", json.dumps({"result": "overloaded", "is_error": True})):
        with pytest.raises(RuntimeError):
            parse_answer(bad)


def test_daily_limit_stops_and_resets_the_next_day(tmp_path):
    path = tmp_path / "u.json"
    for _ in range(claude.DAILY_LIMITS["code"]):
        count_use(path, "code", "2026-12-26")
    with pytest.raises(LimitReached):
        count_use(path, "code", "2026-12-26")
    count_use(path, "ask", "2026-12-26")
    count_use(path, "code", "2026-12-27")


def test_claude_never_gets_a_shell_or_skips_permissions():
    for kind in ("ask", "code", "screen"):
        line = " ".join(command("claude", kind))
        assert "Bash" not in line and "bypass" not in line and "dangerously" not in line
    assert "Write" not in " ".join(command("claude", "ask")).split("--system-prompt")[0]


def test_screen_control_cannot_reach_files_programs_or_settings():
    line = command("claude", "screen")
    allowed = line[line.index("--allowedTools") + 1]
    assert not any(name in allowed for name in ("PowerShell", "FileSystem", "Registry", "Process", "Clipboard"))
    assert line[line.index("--permission-mode") + 1] == "dontAsk"  # anything not allowed is refused


def test_stray_keys_are_not_passed_on(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert not {"ANTHROPIC_API_KEY", "CLAUDECODE"} & set(clean_environment())


def test_only_one_job_runs_at_once_and_a_stopped_job_stays_quiet(monkeypatch):
    release, done = threading.Event(), []
    worker = Claude(lambda request, outcome: done.append(outcome))
    monkeypatch.setattr(worker, "_run", lambda request: release.wait(5) and "ok")
    assert worker.start(Request("ask", "a"))
    assert not worker.start(Request("ask", "b"))
    worker.stop()
    release.set()
    for thread in threading.enumerate():
        if thread.name == "claude":
            thread.join(5)
    assert done == [] and not worker.is_busy


def test_nothing_starts_after_closing():
    worker = Claude(lambda request, outcome: None)
    worker.close()
    assert not worker.start(Request("code", "a"))


def test_killing_a_job_also_ends_the_programs_it_started():
    child = "import subprocess,sys,time;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);print(p.pid,flush=True);time.sleep(60)"
    process = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    leash = Leash(process)
    grandchild = process.stdout.readline().strip()
    leash.kill()
    process.wait(5)
    time.sleep(0.3)
    listing = subprocess.run(["tasklist", "/FI", f"PID eq {grandchild}"], capture_output=True, text=True).stdout
    assert grandchild not in listing


def test_a_command_window_ends_a_screen_job(monkeypatch):
    fronts = iter([True, False, True])  # one already open is fine; a new one is not
    monkeypatch.setattr(claude, "is_command_window_in_front", lambda: next(fronts))
    monkeypatch.setattr(claude, "WATCH_SECONDS", 0)
    killed, opened = [], threading.Event()
    process = type("P", (), {"poll": lambda self: None})()
    Claude._watch(process, type("L", (), {"kill": lambda self: killed.append(1)})(), opened)
    assert opened.is_set() and killed == [1]
