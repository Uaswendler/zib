from zib import watchdog


class Clock:
    def __init__(self):
        self.now = 0.0

    def tick(self, seconds):
        self.now += seconds

    def read(self):
        return self.now


def driver(flag, script, clock):
    """Return a launch() that plays out a sequence of runs.

    Each step is (seconds_up, quit): how long that run lasted, and whether the
    user quit during it (which writes the flag, like Zib's quit does).
    """
    steps = iter(script)

    def launch():
        seconds, quit_now = next(steps)
        clock.tick(seconds)
        if quit_now:
            flag.touch()

    return launch


def test_restarts_after_a_crash_then_stops_on_a_real_quit(tmp_path, monkeypatch):
    flag = tmp_path / "stopped.flag"
    monkeypatch.setattr(watchdog, "STOP_FLAG", flag)
    clock = Clock()
    starts = []
    launch = driver(flag, [(120.0, False), (300.0, True)], clock)
    watchdog.watch(launch=lambda: (starts.append(1), launch())[1], sleep=lambda s: None, clock=clock.read)
    assert len(starts) == 2  # crashed once, restarted, then user quit
    assert not flag.exists()  # the flag was cleaned up


def test_gives_up_after_repeated_instant_crashes(tmp_path, monkeypatch):
    flag = tmp_path / "stopped.flag"
    monkeypatch.setattr(watchdog, "STOP_FLAG", flag)
    clock = Clock()
    starts = []
    launch = driver(flag, [(1.0, False)] * watchdog.MAX_QUICK_EXITS, clock)
    watchdog.watch(launch=lambda: (starts.append(1), launch())[1], sleep=lambda s: None, clock=clock.read)
    assert len(starts) == watchdog.MAX_QUICK_EXITS  # tried the limit, then stopped


def test_a_long_healthy_run_resets_the_crash_counter(tmp_path, monkeypatch):
    flag = tmp_path / "stopped.flag"
    monkeypatch.setattr(watchdog, "STOP_FLAG", flag)
    clock = Clock()
    # four fast crashes, then a long healthy run, then more fast crashes: must not give up early
    script = [(1.0, False)] * 4 + [(600.0, False)] + [(1.0, False)] * 4 + [(1.0, True)]
    launch = driver(flag, script, clock)
    starts = []
    watchdog.watch(launch=lambda: (starts.append(1), launch())[1], sleep=lambda s: None, clock=clock.read)
    assert len(starts) == len(script)  # it kept going; the healthy run reset the counter


def test_a_stale_flag_before_watching_does_not_stop_it(tmp_path, monkeypatch):
    flag = tmp_path / "stopped.flag"
    flag.touch()  # left over from a previous session
    monkeypatch.setattr(watchdog, "STOP_FLAG", flag)
    clock = Clock()
    launch = driver(flag, [(300.0, True)], clock)
    starts = []
    watchdog.watch(launch=lambda: (starts.append(1), launch())[1], sleep=lambda s: None, clock=clock.read)
    assert len(starts) == 1  # the stale flag was cleared; it still launched once
