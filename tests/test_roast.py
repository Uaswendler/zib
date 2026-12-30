import getpass

import pytest

from zib import roast
from zib.roast import Roasts, is_shareable, wants_roast, wants_shelf
from zib.screen import CannotSeeScreen


class Stage:
    """A Roasts with everything around it faked."""

    def __init__(self, *lines, see=lambda: "picture"):
        self.lines, self.said, self.films, self.shown = list(lines), [], [], 0
        self.roasts = Roasts(see, self.write, self.say, lambda line, sound: self.films.append((line, sound)), self.show)

    def write(self, image, earlier):
        assert image == "picture"
        self.earlier = earlier
        return self.lines.pop(0)

    def say(self, line, on_sound=None):
        self.said.append(line)
        if on_sound:
            on_sound("sound")

    def show(self):
        self.shown += 1


@pytest.mark.parametrize("text", [
    "roast me", "Zib, roast me.", "Hey Zib, roast my screen!", "can you roast my desktop please", "roast me again",
    "Okay Zib, roast what I'm doing", "go on, roast me", "roast me, you little shit", "roast me bitch", "roast my tabs", "give me a roast"])
def test_knows_when_they_want_a_roast(text):
    assert wants_roast(text)


@pytest.mark.parametrize("text", [
    "how do I roast a chicken", "roast beef is great", "don't roast me", "my friends roast me all the time",
    "search for roast potatoes", "roast me a chicken", "tell Claude to roast me", "what's a roast", "I want a roast"])
def test_leaves_other_roasts_alone(text):
    assert not wants_roast(text)


@pytest.mark.parametrize("text", ["show my roasts", "Zib, open my roasts please", "show me the roast clips"])
def test_knows_when_they_want_to_see_them(text):
    assert wants_shelf(text) and not wants_roast(text)


@pytest.mark.parametrize("line", [
    "Mail bob@example.com back, coward.", "Reading example.com/private again?", "Your card ends 4417 82, genius.",
    "Why is C:\\Users\\bob open?", "Call 555-0142 already.", f"Nice going, {getpass.getuser()}.", "See https://a.b", "Card ending 4417.",
    "Your doctor's been waiting weeks, coward.", "That overdraft notification is screaming.", "Nice divorce email.",
    "Still stalking your ex at 2 a.m., champ.", "Your girlfriend left and you're reorganising icons.", "Your crush isn't texting back.",
    "You're broke and browsing graphics cards.", "Twelve dollars left and you're on Steam.", "$40 to your name, coward.",
    "Rent's overdue and you're playing Minesweeper.", "Skipping your meds to watch this?", "The police would be bored by this.",
    "Looking up how to beat a speeding ticket again?",
    "$4,212.08 overdrawn, nice.", "Account 2023 4417.", "Ring 555-2023."])
def test_private_looking_lines_are_never_filmed(line):
    assert not is_shareable(line)


@pytest.mark.parametrize("line", ["Forty-seven tabs and not one fucking thought.", "It's 3 a.m. and you're on level 12.", "Node.js? Bold.",
    "A TODO from 2023, you coward.", "4,212 unread emails? Coward.", "2 days, 14 tabs.",
    "That is the most depressing desktop I've ever seen.", "Expert mode, my ass.", "Your current plan is no plan."])
def test_ordinary_insults_are_fine(line):
    assert is_shareable(line)


def test_a_roast_is_said_and_filmed():
    stage = Stage("Nice tabs, dumbass.")
    assert stage.roasts.hear("roast me") == "Nice tabs, dumbass."
    assert stage.said == [roast.WORKING_LINE, "Nice tabs, dumbass."]
    assert stage.films == [("Nice tabs, dumbass.", "sound")]


def test_he_looks_before_his_own_words_cover_the_screen():
    order = []
    stage = Stage("Ha.", see=lambda: order.append("look") or "picture")
    stage.say = lambda line, on_sound=None: order.append("say")
    stage.roasts._say = stage.say
    stage.roasts.hear("roast me")
    assert order == ["look", "say", "say"]


def test_he_is_told_what_he_already_used():
    stage = Stage("One.", "Two.")
    stage.roasts.hear("roast me")
    stage.roasts.hear("roast me again")
    assert stage.earlier == ("One.",)


def test_a_private_line_is_tried_again():
    stage = Stage("Hi bob@example.com.", "Nice tabs.")
    assert stage.roasts.hear("roast me") == "Nice tabs."
    assert stage.films == [("Nice tabs.", "sound")]


def test_if_every_line_is_private_nothing_is_filmed():
    stage = Stage(*["Hi bob@example.com."] * roast.TRIES)
    stage.roasts.hear("roast me")
    assert not stage.films and stage.said[-1] == roast.PRIVATE_LINE


def test_screen_sight_off_is_respected():
    def see():
        raise CannotSeeScreen("It's off.")
    stage = Stage(see=see)
    assert stage.roasts.hear("roast me") == "It's off." and stage.said == ["It's off."]


@pytest.mark.parametrize("trouble", ["see", "write"])
def test_failures_are_owned_up_to(trouble):
    def broken(*args):
        raise RuntimeError("no")
    stage = Stage("x")
    setattr(stage.roasts, f"_{trouble}", broken)
    stage.roasts.hear("roast me")
    assert stage.said[-1] == roast.BROKE_LINE and not stage.films


def test_a_private_line_is_still_said_when_a_second_try_fails():
    stage = Stage("Hi bob@example.com.")  # runs out of lines, so the next try raises
    assert stage.roasts.hear("roast me") == "Hi bob@example.com."
    assert stage.said[-1] == roast.PRIVATE_LINE and not stage.films


def test_an_empty_answer_is_a_failure():
    stage = Stage(*[""] * roast.TRIES)
    stage.roasts.hear("roast me")
    assert stage.said[-1] == roast.BROKE_LINE


def test_other_talk_is_left_to_someone_else_and_the_shelf_opens():
    stage = Stage()
    assert stage.roasts.hear("hello") is None and not stage.said
    assert stage.roasts.hear("show my roasts") == roast.SHELF_LINE and stage.shown == 1


def _studio(tmp_path, make, talking=lambda: False):
    said = []
    return roast.Studio(tmp_path / "roasts", make, said.append, talking), said


def test_the_clip_waits_until_he_has_finished_talking(tmp_path):
    order, turns = [], iter([True, True, False])
    def talking():
        order.append("talking")
        return next(turns)
    studio, said = _studio(tmp_path, lambda line, sound, path: order.append("film"), talking)
    studio._film("Ha.", [1])
    assert order == ["talking", "talking", "talking", "film"] and said == [roast.SAVED_LINE]


@pytest.mark.parametrize("sound", [[], [1]])
def test_a_failed_clip_is_owned_up_to(tmp_path, sound):
    def broken(line, sound, path):
        raise OSError("disk full")
    studio, said = _studio(tmp_path, broken)
    studio._film("Ha.", sound)
    assert said == [roast.NO_CLIP_LINE]


def test_a_half_made_clip_from_last_time_is_cleared(tmp_path):
    studio, _ = _studio(tmp_path, lambda line, sound, path: None)
    (tmp_path / "roasts").mkdir()
    (tmp_path / "roasts" / "old.part").write_text("half")
    (tmp_path / "roasts" / "old.mp4").write_text("keep")
    studio._film("Ha.", [1])
    assert [p.name for p in (tmp_path / "roasts").iterdir()] == ["old.mp4"]


def test_two_clips_in_one_second_get_their_own_names(tmp_path):
    def make(line, sound, path):
        path.parent.mkdir(exist_ok=True)
        path.write_text(line)
    studio, _ = _studio(tmp_path, make)
    studio._film("One.", [1])
    studio._film("Two.", [1])
    assert sorted(p.read_text() for p in (tmp_path / "roasts").glob("*.mp4")) == ["One.", "Two."]
