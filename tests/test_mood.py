from zib.mood import after_message, describe, drift, is_apology, is_insult


def test_insults_lower_mood_and_kindness_raises_it():
    assert after_message(0.0, "you're a stupid blob") < 0
    assert after_message(0.0, "thanks, you're awesome") > 0


def test_mood_stays_in_range():
    mood = 0.0
    for _ in range(50):
        mood = after_message(mood, "shut up idiot")
    assert mood == -1.0


def test_insult_about_something_else_is_not_an_insult_to_zib():
    assert not is_insult("my boss is stupid")
    assert is_insult("you are stupid")
    assert is_insult("shut up")


def test_apology_is_detected_and_helps():
    assert is_apology("ok I'm sorry")
    assert not is_apology("sorry excuse for an alien")
    assert after_message(-0.5, "I'm sorry") > -0.5


def test_mood_drifts_toward_neutral_over_time():
    assert abs(drift(-1.0, 6 * 3600)) < 1.0
    assert drift(-1.0, 0) == -1.0
    assert drift(-1.0, -50) == -1.0


def test_every_mood_has_a_description():
    assert len({describe(m) for m in (-1.0, -0.4, 0.0, 0.4, 1.0)}) == 5
