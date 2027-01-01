import ast
import contextlib
import io
import json
import re
import time
from pathlib import Path

import pytest

from zib import brain, clean, errands, gate, mind, persona
from zib.memory import Memory

SOURCES = sorted(Path(clean.__file__).parent.glob("*.py"))
NOT_SPOKEN = {"clean.py", "kokoro_worker.py"}  # the word list itself, and a warm-up nobody hears

_RUDE = re.compile(r"fuck|\bshit|shit\b|damn|\bhell\b|\bass(?:es|holes?)?\b|(?:dumb|jack|smart)ass|bitch|bastard|\bcrap|\bpiss|\bdick\b|\bwtf\b", re.I)


def has_swearing(text):
    return bool(_RUDE.search(text))


@pytest.fixture
def clean_on(monkeypatch, tmp_path):
    monkeypatch.setattr(clean, "FLAG", tmp_path / "clean_speech.flag")
    monkeypatch.setattr(clean, "_is_on", True)


@pytest.fixture
def clean_off(monkeypatch, tmp_path):
    monkeypatch.setattr(clean, "FLAG", tmp_path / "clean_speech.flag")
    monkeypatch.setattr(clean, "_is_on", False)


@pytest.mark.parametrize("rude, polite", [
    ("What the hell do you want?", "What the heck do you want?"),
    ("What the fuck is this shit?", "What the heck is this stuff?"),
    ("Oh shit.", "Oh crud."),
    ("SHIT!", "CRUD!"),
    ("Fucking brilliant.", "Flipping brilliant."),
    ("Abso-fucking-lutely.", "Abso-flipping-lutely."),
    ("Fuck off.", "Buzz off."),
    ("Fuck it, fine.", "Forget it, fine."),
    ("I don't give a shit.", "I don't give a hoot."),
    ("Not one goddamn thing.", "Not one darn thing."),
    ("Goddammit, again?", "Darn it, again?"),
    ("You're an asshole.", "You're a goof."),
    ("That's a badass setup.", "That's an awesome setup."),
    ("That's not a real website, dumbass.", "That's not a real website, goof."),
    ("Expert mode, my ass.", "Expert mode, my foot."),
    ("Get off your ass.", "Get off your butt."),
    ("That's a long-ass list.", "That's a long list."),
    ("What a half-assed plan.", "What a half-baked plan."),
    ("Bullshit.", "Nonsense."),
    ("You piece of shit.", "You piece of junk."),
    ("Holy shit.", "Holy cow."),
    ("It crapped out on me.", "It conked out on me."),
    ("You pissed me off.", "You ticked me off."),
    ("I'm pissed.", "I'm ticked off."),
    ("Stop bitching.", "Stop griping."),
    ("Son of a bitch.", "Son of a gun."),
    ("Don't be a dick.", "Don't be a jerk."),
    ("For fuck's sake.", "For Pete's sake."),
    ("Shit's broken.", "Stuff's broken."),
    ("Nobody gives two shits.", "Nobody gives two hoots."),
    ("You little shit.", "You little rascal."),
    ("It had your private crap in it.", "It had your private stuff in it."),
    ("An hour, you fucking asshole.", "An hour, you flipping goof."),
    ("You dumbasses.", "You goofs."),
    ("I shit you not.", "I kid you not."),
    ("He shit the bed.", "He messed it all up."),
    ("Don't shit on my work.", "Don't trash my work."),
    ("What the shit?", "What the heck?"),
    ("You are shit.", "You are garbage."),
    ("Your code is absolute shit.", "Your code is absolute garbage."),
    ("You dumb fuck.", "You dumb goof."),
    ("Bitch, please.", "Oh, please."),
    ("Stop being such a bitch.", "Stop being such a jerk."),
    ("Don't bitch about it.", "Don't gripe about it."),
    ("That's a shit ton of tabs.", "That's a ton of tabs."),
    ("Fucks sake.", "Pete's sake."),
    ("You pissed away an hour.", "You wasted away an hour."),
    ("What a shitstorm.", "What a mess."),
    ("You know jackshit.", "You know nothing."),
    ("You bullshitter.", "You fibber."),
    ("F*ck off.", "Buzz off."),
    ("Oh sh*t.", "Oh crud."),
    ("What the f***?", "What the heck?"),
    ("That's f***ing great.", "That's flipping great."),
    ("Total bulls**t.", "Total nonsense."),
    ("You a**hole.", "You goof."),
    ("That f-ing tab.", "That flipping tab."),
    ("An absolute shit show.", "An absolute mess."),
    ("Oh sh1t, fck this.", "Oh crud, forget this."),
    ("WTF is that?", "What the heck is that?"),
])
def test_swearing_is_swapped_for_something_that_still_reads_well(rude, polite):
    assert clean.swap(rude) == polite
    assert not has_swearing(polite)


@pytest.mark.parametrize("line", [
    "Hello, he'll pass the class assignment.", "Shell scripts and seashells.", "Moby Dick by Herman Melville.", "Dick Van Dyke.",
    "Scunthorpe has a cocktail bar.", "An assassin in the grass.", "Mishits and shiitake.", "Hell's Kitchen is on.", "Embarrassing bass.",
    "Scrap the scrapbook.", "A peacock, and you're cocky.", "An hour and a half.", "I opened damn.txt and hell.py.", "Look at github.com/kick-ass/torrents now.",
    r"It is in C:\proj\hell\shit.txt now.", "You played Hell Let Loose again.", "The movie Bitch Slap is on.", "5 * 3 and 2*4 is fine.", "Tickets cost $40.",
    "Mail john.s@telus.net or s@test.com today.", "Use a**2 + b**2.", "Then a**b and f*k.", "Plan **a** is fine.", "**F**irst, sit.", "F## minor.",
    "Press f* or a*s to search.", "Prick the potato with a fork."])
def test_innocent_words_are_left_alone(line):
    assert clean.swap(line) == line


PROMPT_NAMES = {"CHARACTER", "BOND_STAGES", "CLIP_PROMPT", "ERRAND_PROMPT", "NOTICE_PROMPT", "ROAST_PROMPT"}


def _is_tidied(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "tidy":
            return True
    return False


def test_every_swearing_line_written_into_zib_goes_through_the_filter():
    """Names are never filtered, so each line that swears has to be, where it is used."""
    named, loose, uses, checked = set(), [], [], 0
    for path in SOURCES:
        if path.name in NOT_SPOKEN:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for top in tree.body:
            names = {t.id for t in top.targets if isinstance(t, ast.Name)} if isinstance(top, ast.Assign) else set()
            for node in ast.walk(top):
                if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load) and not isinstance(parents[node], ast.Compare):
                    uses.append((path.name, node.id if isinstance(node, ast.Name) else node.attr, _is_tidied(node, parents)))
                is_line = isinstance(node, ast.Constant) and isinstance(node.value, str) and " " in node.value
                if not is_line or not has_swearing(node.value) or "\\b" in node.value or "(?:" in node.value:
                    continue
                checked += 1
                assert not has_swearing(clean.swap(node.value)) or names & PROMPT_NAMES
                if names:
                    named |= {(path.name, name) for name in names - PROMPT_NAMES}
                elif not _is_tidied(node, parents) and path.name != "mood.py":  # moods are reworded, not spoken
                    loose.append((path.name, node.value))
    assert checked > 15 and loose == []
    swearing = {name for _, name in named}
    harmless = {("posts.py", "NONE_LINE"), ("browser.py", "BUSY_LINE")}  # other modules' clean lines of the same name
    assert {use[:2] for use in uses if use[1] in swearing and not use[2]} <= harmless


def test_nothing_changes_while_it_is_off(clean_off):
    assert clean.tidy("Fuck this shit.") == "Fuck this shit."
    assert clean.prompt(persona.CHARACTER) == persona.CHARACTER
    assert "foul-mouthed" in brain._messages(Memory(), ())[0]["content"]


PROMPTS = (persona.CHARACTER, *persona.BOND_STAGES, brain.CLIP_PROMPT, brain.ERRAND_PROMPT, brain.NOTICE_PROMPT, brain.ROAST_PROMPT,
           brain.VISION_PROMPT, brain.SCREEN_PROMPT)


@pytest.mark.parametrize("text", PROMPTS)
def test_his_instructions_no_longer_ask_for_swearing(clean_on, text):
    told = clean.prompt(text)
    assert not has_swearing(told)
    for word in ("foul-mouthed", "Curse in most", "Swear like", "all the swearing"):
        assert word not in told


def test_every_rewording_still_matches_something_he_is_told():
    everything = "\n".join((*PROMPTS, *(persona.describe(mood / 10) for mood in range(-10, 11))))
    assert [old for old, _ in clean.REWORDED if old not in everything] == []


@pytest.mark.parametrize("mood", [-1.0, -0.5, 0.0, 0.5, 1.0])
def test_his_mood_note_does_not_ask_for_swearing(clean_on, mood):
    note = persona.with_mood("hi", mood)
    assert not has_swearing(note) and "still swearing" not in note


def test_the_users_own_words_and_copied_text_are_not_changed(clean_on):
    messages = brain._messages(Memory(facts=("Says shit a lot",)), ({"role": "user", "content": "what the fuck"},))
    assert messages[-1]["content"] == "what the fuck"
    assert "Says shit a lot" in messages[0]["content"]


def test_what_he_said_before_is_cleaned_so_he_does_not_copy_it(clean_on):
    history = ({"role": "assistant", "content": "Oh shit."},)
    assert brain._messages(Memory(), history)[-1]["content"] == "Oh crud."
    assert history[0]["content"] == "Oh shit."


def test_the_choice_is_remembered(clean_off):
    clean.set_on(True)
    assert clean.is_on() and clean.FLAG.exists()
    clean.set_on(False)
    assert not clean.is_on() and not clean.FLAG.exists()


def test_a_choice_that_cannot_be_saved_still_counts_for_now(clean_off, monkeypatch, tmp_path):
    monkeypatch.setattr(clean, "FLAG", tmp_path / "missing" / "clean_speech.flag")
    clean.set_on(True)
    assert clean.is_on()


def _answer(monkeypatch, text, is_stream):
    data = json.dumps({"message": {"content": text}}).encode()
    monkeypatch.setattr(brain, "_post", lambda body: contextlib.closing(io.BytesIO(data + b"\n" if is_stream else data)))


def test_the_models_own_swearing_is_caught_in_a_reply(clean_on, monkeypatch):
    _answer(monkeypatch, "Oh shit, that tab. Fine, whatever the fuck you want. [DO: app | Damn Small Linux]", True)
    *said, request = brain.reply(Memory(), ())
    assert said == ["Oh crud, that tab.", "Fine, whatever the heck you want."]
    assert request.text == "app | Damn Small Linux"  # what he does is never altered, only what he says


@pytest.mark.parametrize("text, said", [
    ("**F**irst, sit.", "F irst, sit."), ("Use a**2 + b**2.", "Use a 2 + b 2."), ("Oh, what the f***?", "Oh, what the heck?")])
def test_symbols_in_what_the_model_writes_never_turn_into_swearing(clean_on, text, said):
    assert " ".join(brain._say_it(text).split()) == said


def test_a_roast_is_clean_before_it_reaches_the_clip(clean_on, monkeypatch):
    _answer(monkeypatch, "Forty tabs and not one fucking thought.", False)
    assert brain.roast("IMG") == "Forty tabs and not one flipping thought."


def test_what_the_user_approves_is_read_out_exactly(clean_on):
    task = r"delete every file with damn in its name, and C:\hell\shit.txt"
    asked = clean.tidy(mind.CONFIRM_LINES["code"]).format(task=task)
    assert task in asked and asked.endswith("let me sit on my butt.")
    errand = gate.ParkedErrand(id="1", task="t", url="u", steps=(), pending=gate.Action("fill", target="Damn Yankees"), reason="committed")
    assert "'Damn Yankees'" in errands.parked_line(errand) and "private stuff" in errands.parked_line(errand)


def test_a_refusal_is_clean(clean_on):
    assert str(mind.failure_line(FileNotFoundError())).startswith("Claude Code isn't even installed. What the heck")


def test_long_text_is_quick(clean_on):
    started = time.monotonic()
    for text in ("!" * 20000 + "x wtf", "fuck " * 4000, "a" * 20000, "a-" * 10000, "a." * 10000, "a/" * 10000, "*" * 20000):
        clean.swap(text)
    assert time.monotonic() - started < 5
