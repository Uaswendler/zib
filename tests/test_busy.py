import pytest

from zib.busy import Busy


@pytest.fixture
def busy():
    labels = []
    tracker = Busy(labels.append)
    tracker.labels = labels
    return tracker


def test_a_label_shows_only_while_the_work_runs(busy):
    look = busy.during("looking...", lambda question, extra=0: (question, extra, busy.labels[-1]))
    assert look("what", extra=2) == ("what", 2, "looking...")
    assert busy.labels == ["looking...", ""]


def test_work_that_fails_still_ends(busy):
    def broken():
        raise ValueError("no")
    with pytest.raises(ValueError):
        busy.during("looking...", broken)()
    assert busy.labels[-1] == ""


def test_background_work_ends_when_it_reports_back(busy):
    waiting, heard = [], []
    scan = busy.until_done("scanning...", lambda target, done: waiting.append(done) or True)
    assert scan("pc", heard.append) is True and busy.labels == ["scanning..."]
    waiting[0](["clean"])
    assert heard == [["clean"]] and busy.labels[-1] == ""


def test_background_work_that_never_started_shows_nothing_left(busy):
    assert busy.until_done("scanning...", lambda target, done: False)("pc", print) is False
    assert busy.labels[-1] == ""

    def broken(target, done):
        raise OSError
    with pytest.raises(OSError):
        busy.until_done("scanning...", broken)("pc", print)
    assert busy.labels[-1] == ""


def test_a_scan_shows_again_after_a_quicker_job_on_top(busy):
    scan = busy.begin("scanning...")
    busy.during("looking...", lambda: None)()
    assert busy.labels == ["scanning...", "looking...", "scanning..."]
    busy.end(scan)
    busy.end(scan)  # twice is harmless
    assert busy.labels[-1] == ""
