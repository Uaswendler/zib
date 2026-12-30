"""Keeps track of what Zib is doing, so his face can show it."""
import threading
from collections.abc import Callable


class Busy:
    """Holds a label for every job under way and shows the newest. Safe to use from any thread."""

    def __init__(self, on_label: Callable[[str], None]) -> None:
        self._on_label = on_label
        self._jobs: dict[int, str] = {}
        self._count = 0
        self._lock = threading.Lock()

    def begin(self, label: str) -> int:
        with self._lock:
            self._count += 1
            self._jobs = {**self._jobs, self._count: label}
            self._on_label(label)
            return self._count

    def end(self, job: int | None) -> None:
        """Finish a job. Harmless if it has already ended."""
        with self._lock:
            if job not in self._jobs:
                return
            self._jobs = {key: label for key, label in self._jobs.items() if key != job}
            self._on_label(self._jobs[max(self._jobs)] if self._jobs else "")

    def during(self, label: str, work: Callable) -> Callable:
        """The same function, showing `label` while it runs."""
        def shown(*args, **kwargs):
            job = self.begin(label)
            try:
                return work(*args, **kwargs)
            finally:
                self.end(job)
        return shown

    def until_done(self, label: str, start: Callable[[object, Callable], bool]) -> Callable[[object, Callable], bool]:
        """The same `start(what, done)`, showing `label` until it calls `done`."""
        def shown(what: object, done: Callable) -> bool:
            job = self.begin(label)

            def finished(lines: list[str]) -> None:
                self.end(job)
                done(lines)

            is_started = False
            try:
                is_started = start(what, finished)
            finally:
                if not is_started:
                    self.end(job)
            return is_started
        return shown


class BusyWall:
    """The firewall helper, showing a label while a change is being made."""

    def __init__(self, wall, busy: Busy) -> None:
        self.handle = wall.handle
        self.start = busy.until_done("changing the firewall...", wall.start)
