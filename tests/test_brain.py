import contextlib
import io
import json

import pytest

from zib import brain
from zib.brain import clean_for_speech, parse_reflection, parse_requests, split_sentences
from zib.claude import Request
from zib.memory import Memory, add_episode, add_facts, add_grudge
from zib.persona import system_prompt


def test_split_sentences_returns_finished_ones_and_the_rest():
    assert split_sentences("Damn. You again? What") == (["Damn.", "You again?"], "What")


def test_split_sentences_keeps_an_unfinished_ending():
    assert split_sentences("It costs 3.5") == ([], "It costs 3.5")


def test_clean_for_speech_removes_emoji_and_stage_directions():
    assert clean_for_speech("*rolls eyes* Fine, dude. 🖤") == "Fine, dude."


def test_clean_for_speech_keeps_curly_apostrophes_readable():
    assert clean_for_speech("Who\u2019s there?") == "Who's there?"


def test_parse_reflection_reads_valid_json():
    raw = json.dumps({"facts": ["Likes VR"], "grudge": "Mocked my head", "episode": "We set up his VR headset."})
    assert parse_reflection(raw) == (["Likes VR"], "Mocked my head", "We set up his VR headset.")


def test_parse_reflection_ignores_bad_shapes():
    assert parse_reflection("nope") == ([], "", "")
    assert parse_reflection("[]") == ([], "", "")
    assert parse_reflection('{"facts": "x", "grudge": 4, "episode": 9}') == ([], "", "")


def test_request_brackets_are_read_and_plain_text_is_not():
    assert parse_requests("Ugh. [ASK: Who won the game?]") == [Request("ask", "Who won the game?")]
    assert parse_requests("[code: build a\n site") == [Request("code", "build a site")]
    assert parse_requests("Fine. [ERRAND: the price on that page]") == [Request("errand", "the price on that page")]
    assert parse_requests("just talking [sigh]") == []


def test_several_instant_actions_but_only_one_claude_job():
    assert parse_requests("[DO: app | Chrome] [DO: volume | up]") == [Request("do", "app | Chrome"), Request("do", "volume | up")]
    assert len(parse_requests("[DO: media | next]" * 9)) == 3
    assert parse_requests("[ASK: a][CODE: b]") == [Request("ask", "a")]


def test_reply_never_speaks_the_bracket(monkeypatch):
    chunks = ["Ugh, fine", ". [AS", "K: Who won? Tell", " me.]"]
    lines = [json.dumps({"message": {"content": c}}).encode() for c in chunks]
    monkeypatch.setattr(brain, "_post", lambda body: contextlib.nullcontext(lines))
    assert list(brain.reply(Memory(), ())) == ["Ugh, fine.", Request("ask", "Who won? Tell me.")]


def test_slurs_are_swapped_but_swearing_and_innocent_words_stay():
    assert clean_for_speech("Stare at it like a retard.") == "Stare at it like a dumbass."
    assert clean_for_speech("Fuck this shit, raccoon.") == "Fuck this shit, raccoon."


def test_code_is_never_read_aloud(monkeypatch):
    chunks = ["Fine. Here. ", "``", "`python\nimport os. ", "print(1)"]
    lines = [json.dumps({"message": {"content": c}}).encode() for c in chunks]
    monkeypatch.setattr(brain, "_post", lambda body: contextlib.nullcontext(lines))
    assert list(brain.reply(Memory(), ())) == ["Fine.", "Here.", Request("code", "")]


def test_prompt_contains_memories_grudges_and_mood():
    memory = add_grudge(add_facts(Memory(), ["Likes VR"]), "Mocked my head")
    prompt = system_prompt(memory)
    assert "Likes VR" in prompt and "Mocked my head" in prompt


def test_system_prompt_shows_the_date_and_shared_history():
    memory = add_episode(Memory(), "Fixed the mic together.", 1000.0)
    text = system_prompt(memory, today="Monday, January 1, 2027")
    assert "Monday, January 1, 2027" in text
    assert "Fixed the mic together." in text


def _json_post(content):
    import io
    return lambda body: contextlib.nullcontext(io.StringIO(json.dumps({"message": {"content": content}})))


def test_notice_reacts_to_what_it_sees(monkeypatch):
    monkeypatch.setattr(brain, "_post", _json_post("Still on reddit? Bold move, champ."))
    assert brain.notice("IMG", Memory(), "their screen") == ["Still on reddit?", "Bold move, champ."]


def test_notice_stays_quiet_on_skip(monkeypatch):
    monkeypatch.setattr(brain, "_post", _json_post("SKIP"))
    assert brain.notice("IMG", Memory(), "their screen") == []


def test_errand_step_takes_the_control_name_from_the_page_not_the_model(monkeypatch):
    # The model returns a ref; the real control name/href come from the page, so a page that
    # mislabels a button cannot sneak a COMMIT past the gate.
    monkeypatch.setattr(brain, "_post", _json_post(json.dumps({"kind": "click", "ref": "2"})))
    observation = {"url": "https://shop.test", "text": "checkout page", "elements": [
        {"ref": "2", "role": "button", "name": "Place order", "href": "", "kind": ""}]}
    action = brain.errand_step("buy it", observation, ())
    assert action.kind == "click"
    assert action.ref == "2"
    assert action.target == "Place order"  # from the page element, not from the model


def test_errand_step_survives_unparseable_model_output(monkeypatch):
    monkeypatch.setattr(brain, "_post", _json_post("not json at all"))
    action = brain.errand_step("x", {"url": "", "text": "", "elements": []}, ())
    assert action.kind == "give_up"


def test_system_prompt_reflects_how_long_they_have_known_each_other():
    fresh = system_prompt(Memory(days_known=0), today="Mon")
    assert "just met" in fresh.lower()
    assert "guarded" in fresh.lower()  # the stranger stage
    close = system_prompt(Memory(days_known=40), today="Mon")
    assert "40 days" in close
    assert "attached" in close.lower()  # the long-haul stage


@pytest.mark.parametrize("raw, line", [
    ('"Nice tabs."', "Nice tabs."), ('"Real" in the name? Sure.', '"Real" in the name? Sure.'),
    ('"Go" and "stop"', '"Go" and "stop"'), ("*sighs* Nice tabs.", "Nice tabs.")])
def test_a_roast_loses_only_quotes_around_the_whole_line(monkeypatch, raw, line):
    sent = []
    monkeypatch.setattr(brain, "_post", lambda body: sent.append(body) or io.BytesIO(json.dumps({"message": {"content": raw}}).encode()))
    assert brain.roast("picture", ("Old one.",)) == line
    system, asked = sent[0]["messages"]
    assert "Old one." in system["content"] and asked["images"] == ["picture"]
