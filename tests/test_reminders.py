from datetime import datetime

from zib.reminders import MAX_REMINDERS, Reminder, add, due, humanize, load, parse_when, save

ANCHOR = datetime(2027, 1, 1, 15, 0, 0).timestamp()  # a Friday 3pm to measure "at ..." against


def test_parse_relative_times():
    assert parse_when("in 20 minutes", 1000.0) == 2200.0
    assert parse_when("5m", 1000.0) == 1300.0
    assert parse_when("in 2 hours", 1000.0) == 8200.0
    assert parse_when("30 seconds", 1000.0) == 1030.0


def test_parse_absolute_later_today():
    when = parse_when("at 9pm", ANCHOR)
    assert datetime.fromtimestamp(when).hour == 21 and when > ANCHOR


def test_parse_absolute_rolls_to_tomorrow_when_already_past():
    got = datetime.fromtimestamp(parse_when("at 9am", ANCHOR))  # it is already 3pm
    assert got.hour == 9 and got.day == 2


def test_parse_tomorrow():
    got = datetime.fromtimestamp(parse_when("tomorrow at 8am", ANCHOR))
    assert (got.day, got.hour) == (2, 8)


def test_unreadable_times_return_none():
    assert parse_when("whenever", 1000.0) is None
    assert parse_when("", 1000.0) is None
    assert parse_when("at 99", 1000.0) is None


def test_add_sorts_by_due_and_trims_blank_text():
    items = add((), Reminder(1000.0, "   "))
    assert items[0].text == "the thing you forgot"
    items = add(add((), Reminder(300.0, "b")), Reminder(100.0, "a"))
    assert [r.text for r in items] == ["a", "b"]


def test_add_caps_the_count():
    items = ()
    for i in range(MAX_REMINDERS + 3):
        items = add(items, Reminder(1000.0 + i, f"r{i}"))
    assert len(items) == MAX_REMINDERS


def test_due_splits_ready_from_waiting():
    ready, waiting = due((Reminder(100.0, "a"), Reminder(300.0, "b")), 200.0)
    assert [r.text for r in ready] == ["a"] and [r.text for r in waiting] == ["b"]


def test_humanize_reads_naturally():
    assert humanize(30) == "in a minute"
    assert humanize(1200) == "in 20 minutes"
    assert humanize(7200) == "in about 2 hours"


def test_save_and_load_round_trip(tmp_path):
    items = (Reminder(1000.0, "flip the pizza"), Reminder(2000.0, "log off"))
    save(tmp_path / "r.json", items)
    assert load(tmp_path / "r.json") == items


def test_missing_or_broken_file_is_empty(tmp_path):
    assert load(tmp_path / "none.json") == ()
    (tmp_path / "r.json").write_text("{garbage", encoding="utf-8")
    assert load(tmp_path / "r.json") == ()
