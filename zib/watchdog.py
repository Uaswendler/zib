"""A small supervisor that keeps Zib running.

It starts Zib and waits. If Zib stops on its own (an unhandled error, or the
process dies), the supervisor starts him again. If the user chose Quit, Zib
leaves a flag behind and the supervisor steps aside instead of reopening him.
If Zib can't even stay up a few times in a row, the supervisor gives up rather
than spinning forever.
"""
import logging
import socket
import subprocess
import sys
import time

from zib.paths import HOME, STOP_FLAG, WATCHDOG_LOG

QUICK_EXIT_SECONDS = 25.0   # a run shorter than this is treated as a failed startup
MAX_QUICK_EXITS = 5         # stop trying after this many failed startups in a row
RESTART_DELAY_SECONDS = 5.0
ONE_COPY_PORT = 51771       # a second supervisor can't take this port, so it bows out
log = logging.getLogger("zib.watchdog")


def only_copy() -> socket.socket | None:
    """A bound socket held for the process's life; None if another copy holds it."""
    guard = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        guard.bind(("127.0.0.1", ONE_COPY_PORT))
        return guard
    except OSError:
        guard.close()
        return None


def run_zib() -> None:
    """Start Zib and wait for that process to end."""
    process = subprocess.Popen([sys.executable, "-m", "zib"], cwd=str(HOME),
                               creationflags=subprocess.CREATE_NO_WINDOW)
    process.wait()


def watch(launch=run_zib, sleep=time.sleep, clock=time.monotonic) -> None:
    """Keep Zib up until the user quits him or he can't stay up."""
    quick_exits = 0
    while True:
        STOP_FLAG.unlink(missing_ok=True)  # only a quit during THIS run should stop us
        started = clock()
        launch()
        if STOP_FLAG.exists():
            STOP_FLAG.unlink(missing_ok=True)
            log.info("Zib was quit on purpose; standing down")
            return
        quick_exits = quick_exits + 1 if clock() - started < QUICK_EXIT_SECONDS else 0
        if quick_exits >= MAX_QUICK_EXITS:
            log.error("Zib stopped %d times right after starting; giving up", quick_exits)
            return
        log.warning("Zib stopped unexpectedly; starting him again in %.0fs", RESTART_DELAY_SECONDS)
        sleep(RESTART_DELAY_SECONDS)


def main() -> int:
    logging.basicConfig(filename=WATCHDOG_LOG, filemode="a", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    guard = only_copy()
    if guard is None:
        log.info("another watchdog is already running; exiting")
        return 0
    log.info("watchdog started")
    try:
        watch()
    finally:
        guard.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
