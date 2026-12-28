import json

import pytest

import time

from zib.memory import (
    MAX_EPISODES, MAX_FACTS, Memory, add_episode, add_facts, add_grudge, bond_level, forgive, load, recap, remove,
    save, spend_day, visit,
)


def test_new_memory_is_empty_when_no_file_exists(tmp_path):
    assert load(tmp_path / "none.json") == Memory()


def test_memory_survives_save_and_load(tmp_path):
    path = tmp_path / "m.json"
    memory = add_grudge(add_facts(Memory(), ["Likes VR games"]), "Called me a blob")
    save(path, memory)
    assert load(path) == memory


def test_adding_facts_does_not_change_the_original():
    original = Memory()
    add_facts(original, ["Has a dog"])
    assert original.facts == ()


def test_duplicate_and_blank_facts_are_ignored():
    memory = add_facts(Memory(), ["Has a dog", "has a dog.", "  "])
    assert memory.facts == ("Has a dog",)


def test_oldest_facts_are_dropped_at_the_limit():
    memory = add_facts(Memory(), [f"fact {i}" for i in range(MAX_FACTS + 5)])
    assert len(memory.facts) == MAX_FACTS
    assert memory.facts[-1] == f"fact {MAX_FACTS + 4}"


def test_forgive_removes_only_the_newest_grudge():
    memory = add_grudge(add_grudge(Memory(), "one"), "two")
    assert forgive(memory).grudges == ("one",)
    assert forgive(Memory()) == Memory()


def test_remove_deletes_only_the_chosen_items():
    memory = add_grudge(add_facts(Memory(), ["Has a dog", "Likes tea"]), "Mocked my head")
    left = remove(memory, {"Has a dog", "Mocked my head"})
    assert (left.facts, left.grudges) == (("Likes tea",), ())


def test_corrupt_file_is_kept_as_a_backup(tmp_path):
    path = tmp_path / "m.json"
    path.write_text("{broken", encoding="utf-8")
    assert load(path) == Memory()
    assert [p.read_text(encoding="utf-8") for p in tmp_path.glob("m.broken-*")] == ["{broken"]


@pytest.mark.parametrize("bad", [[], {"facts": "abc"}, {"mood": "angry"}, {"facts": [1]}])
def test_wrong_shapes_are_treated_as_corrupt(tmp_path, bad):
    path = tmp_path / "m.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    assert load(path) == Memory()


def test_visit_counts_and_records_time():
    memory = visit(Memory(), 1000.0)
    assert (memory.visits, memory.last_seen) == (1, 1000.0)


def test_add_episode_stamps_a_date_and_keeps_the_recap():
    memory = add_episode(Memory(), "Fought the crash watchdog for an hour.", 1000.0)
    assert len(memory.episodes) == 1
    assert memory.episodes[0].endswith("Fought the crash watchdog for an hour.")
    assert recap(memory.episodes[0]) == "Fought the crash watchdog for an hour."


def test_a_blank_episode_is_ignored():
    assert add_episode(Memory(), "   ", 1000.0).episodes == ()


def test_the_same_episode_is_not_logged_twice_in_a_row():
    one = add_episode(Memory(), "Showed me the cat.", 1000.0)
    two = add_episode(one, "showed me the cat", 2000.0)  # same thing, different case and punctuation
    assert two.episodes == one.episodes


def test_oldest_episodes_drop_at_the_limit():
    memory = Memory()
    for i in range(MAX_EPISODES + 5):
        memory = add_episode(memory, f"thing {i}", 1000.0 + i)
    assert len(memory.episodes) == MAX_EPISODES
    assert recap(memory.episodes[-1]) == f"thing {MAX_EPISODES + 4}"


def test_episodes_survive_save_and_load(tmp_path):
    path = tmp_path / "m.json"
    memory = add_episode(Memory(), "Built screen-sight together.", 1000.0)
    save(path, memory)
    assert load(path) == memory


def test_an_old_file_without_episodes_still_loads(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"facts": ["Has a dog"]}), encoding="utf-8")
    assert load(path).episodes == ()


def test_remove_can_forget_an_episode():
    memory = add_episode(Memory(), "Embarrassing thing.", 1000.0)
    assert remove(memory, {memory.episodes[0]}).episodes == ()


def test_spend_day_sets_first_seen_and_counts_the_first_day():
    m = spend_day(Memory(), 1000.0)
    assert m.first_seen == 1000.0 and m.days_known == 1 and m.last_day


def test_spend_day_is_idempotent_within_a_day_but_counts_a_new_one():
    noon = time.mktime((2027, 3, 1, 12, 0, 0, 0, 0, -1))
    later = noon + 3600            # same day
    next_day = noon + 26 * 3600    # next day
    m = spend_day(Memory(), noon)
    m = spend_day(m, later)
    assert m.days_known == 1       # still the same day
    m = spend_day(m, next_day)
    assert m.days_known == 2
    assert m.first_seen == noon    # first_seen never moves after it is set


def test_bond_level_rises_with_days_known():
    assert bond_level(Memory(days_known=0)) == 0
    assert bond_level(Memory(days_known=1)) == 0
    assert bond_level(Memory(days_known=2)) == 1
    assert bond_level(Memory(days_known=7)) == 2
    assert bond_level(Memory(days_known=40)) == 3


def test_bond_fields_survive_save_and_load(tmp_path):
    path = tmp_path / "m.json"
    save(path, Memory(first_seen=1000.0, days_known=5, last_day="2027-03-01"))
    loaded = load(path)
    assert loaded.first_seen == 1000.0 and loaded.days_known == 5 and loaded.last_day == "2027-03-01"


def test_an_old_memory_file_without_bond_fields_loads_with_defaults(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"facts": ["Has a dog"], "mood": 0.2}), encoding="utf-8")
    loaded = load(path)
    assert loaded.facts == ("Has a dog",)
    assert loaded.days_known == 0 and loaded.first_seen == 0.0 and loaded.last_day == ""
