"""Zib's mood: -1 is furious, 0 is normal rude, +1 is suspiciously fond."""
import re

HALF_LIFE_SECONDS = 6 * 3600
INSULT_STEP = -0.3
KIND_STEP = 0.2
APOLOGY_STEP = 0.35

_RUDE = r"(stupid|dumb|idiot|ugly|useless|annoying|suck|trash|moron|lame|pathetic|worthless)"
_INSULT = re.compile(
    rf"\b(you|you're|your|youre|ur|zib)\b[^.?!]{{0,25}}\b{_RUDE}|\bshut up\b|\bfuck (you|off)\b"
    rf"|\bhate you\b|^\W*{_RUDE}\W*$", re.I)
_KIND = re.compile(r"\b(thanks|thank you|love you|awesome|good job|you're (great|funny|cute|cool)|proud of you)\b", re.I)
_APOLOGY = re.compile(r"\b(i'm|im|i am|so|really) sorry\b|\bi apologi[sz]e\b|\bmy bad\b|^\W*sorry\W*$", re.I)


def is_insult(text: str) -> bool:
    return bool(_INSULT.search(text))


def is_apology(text: str) -> bool:
    return bool(_APOLOGY.search(text))


def after_message(mood: float, text: str) -> float:
    change = 0.0
    if is_insult(text):
        change = INSULT_STEP
    elif is_apology(text):
        change = APOLOGY_STEP
    elif _KIND.search(text):
        change = KIND_STEP
    return max(-1.0, min(1.0, mood + change))


def drift(mood: float, seconds: float) -> float:
    return mood * 0.5 ** (max(0.0, seconds) / HALF_LIFE_SECONDS)


def describe(mood: float) -> str:
    if mood <= -0.7:
        return "furious: icy, insulting, and demanding an apology"
    if mood <= -0.25:
        return "pissed off: snippy, sulking, bringing up old grudges"
    if mood < 0.25:
        return "normal: bored, cocky and casually rude"
    if mood < 0.7:
        return "good: teasing and playful, still swearing"
    return "weirdly fond: openly likes them, and is embarrassed about it"
