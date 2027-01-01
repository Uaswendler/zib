"""Clean speech: Zib keeps the attitude and loses the swearing.

What he is told about himself is reworded, so he rarely swears; what the model writes is then checked, because it never
follows that perfectly; and his own fixed lines are cleaned where they are used. Nothing is filtered at his voice or his
bubble, because by then a line may hold a file, a program or a task the user is about to approve, and those stay exact.
"""
import logging
import re

from zib.paths import HOME

log = logging.getLogger("zib.clean")
FLAG = HOME / "clean_speech.flag"  # there while it is switched on
_is_on = FLAG.exists()

# Each piece of his character that asks for swearing, and what he is told instead.
REWORDED = (
    ("foul-mouthed", "sharp-tongued"),
    ("Some asshole programmed you", "Some fool programmed you"),
    ("you fucking hate it", "you absolutely hate it"),
    ("Bitch about it, then do it", "Complain about it, then do it"),
    ("Curse in most replies: fuck, shit, damn, hell, ass, bullshit, goddamn, dumbass, whatever fits. Put it where a real person would, "
     "mid-sentence, not stapled on. Now and then skip it so it stays natural.",
     "Never swear, not even mildly, and never use crude or sexual words, even if they swear at you or ask you to. Children may be listening. "
     "Be funny through sarcasm, exaggeration and odd comparisons instead."),
    ("Swear like a tired friend would, where it lands best.", "No swearing and nothing crude or sexual. Children may be listening."),
    ("rude as hell", "very rude"),
    ("under all the swearing", "under all the grumbling"),
    ("pissed off: snippy", "annoyed: snippy"),
    ("teasing and playful, still swearing", "teasing and playful"),
)

# Written half hidden. Spelled out first, since the symbols are dropped before he speaks and "sh*t" would become "sht".
# Only as a whole word, so sums, addresses and **bold** text are left alone.
_ENDING = r"(?=(?:ing|ed|ers?|s|ty|ting|holes?|heads?)?(?![\w*@#]))"
_HIDDEN = tuple((re.compile(rf"(?<![\w*@#.]){hidden}{_ENDING}", re.I), whole) for hidden, whole in (
    (r"(?:f[*@#]ck|f\*\*k|f\*\*\*|fu[*@#]k|fck)", "fuck"), (r"(?P<x>bull|horse)?(?:sh[*@#!1]t|s\*\*t)", r"\g<x>shit"),
    (r"b(?:[*@#!]t|\*\*|\*\*\*)ch", "bitch"), (r"a\*\*(?=hole)", "ass"), (r"d[*@#]mn", "damn")))
_WORD = re.compile(r"\S+")
_EXACT = re.compile(r"^\W*(?:https?://|www\.|[a-z]:\\|\\\\)|\w\.[a-z0-9]{2,5}(?:[\\/]|\W*$)", re.I)  # a link, a path or a file name
_SENTENCE_START = r"(?:^|(?<=[.!?\"] ))"
# In order: whole phrases first, so what is left reads like something a person would say.
_SWAPS = tuple((re.compile(rf"(?:\b(?P<article>an?)(?P<gap>\s+))?(?<!\w)(?P<word>{pattern})(?!\w)", re.I), polite) for pattern, polite in (
    (r"sons? of (?:a )?bitch(?:es)?", "son of a gun"),
    (r"little (?:shit|fucker|bastard)(?P<x>s?)", r"little rascal\g<x>"),
    (r"for fuck'?s? sakes?", "for Pete's sake"),
    (r"fuck'?s sakes?", "Pete's sake"),
    (r"I shit you not", "I kid you not"),
    (r"(?P<x>\w+) the (?:shit|crap) out of", r"\g<x> the heck out of"),
    (r"(?P<x>what|who|why|how|where|when) the shit", r"\g<x> the heck"),
    (r"shit the bed", "messed it all up"),
    (r"(?P<x>don't|do not|to|you|they|we|will|just) shit on", r"\g<x> trash"),
    (r"(?P<x>is|are|am|was|were|you're|it's|that's|he's|she's|they're|looks|look|feel|feels|such) (?P<y>complete |total |absolute |pure |utter )?(?:shit|crap)(?! \w)", r"\g<x> \g<y>garbage"),
    (r"(?P<x>dumb|stupid|lazy|poor|sad|sorry|old|lucky|little|you) (?:fuck|shit)(?= ?(?:[.!?,]|$))", r"\g<x> goof"),
    (r"scared shitless", "scared stiff"),
    (r"shit-?less", "silly"),
    (r"shit-?storm(?P<x>s?)", r"mess"),
    (r"bullshitt(?P<x>ers?|ing|ed)", r"fibb\g<x>"),
    (r"jack-?shit", "nothing"),
    (r"(?P<x>such )?an? shit ?ton", "a ton"),
    (r"piss(?P<x>ed|ing)? away", r"wast\g<x> away"),
    (r"pissy", "cranky"),
    (r"dickish", "mean"),
    (r"hella", "very"),
    (r"bitch, please", "oh, please"),
    (r"(?P<x>a|such a|little|you|the|my|your|this|that) bitch(?! (?:about|at|to))", r"\g<x> jerk"),
    (r"(?:go )?fuck yoursel(?:f|ves)", "go jump in a lake"),
    (r"(?P<x>give|gives|gave|giving) a (?:flying )?(?:fuck|shit|damn|crap)", r"\g<x> a hoot"),
    (r"(?P<x>no|any|two|zero) (?:fucks|shits)", r"\g<x> hoots"),
    (r"fuck me", "oh brother"),
    (r"private (?:shit|crap)", "private stuff"),
    (r"holy (?:fucking |mother of )?(?:shit|fuck|crap|hell)", "holy cow"),
    (r"no shit", "no kidding"),
    (r"piece of (?:shit|crap)", "piece of junk"),
    (r"(?P<x>what|who|why|how|where|when) the (?:actual |flying |ever-?loving )?fuck", r"\g<x> the heck"),
    (r"the fuck", "the heck"),
    (r"fuck off", "buzz off"),
    (r"fuck (?P<x>you|this|that|it|them|him|her)", r"forget \g<x>"),
    (r"fuck(?P<x>ed|ing)? (?P<y>up|with)", r"mess\g<x> \g<y>"),
    (r"fucks (?P<x>up|with)", r"messes \g<x>"),
    (r"fuck[- ]?all", "nothing"),
    (r"clusterfuck|shit[- ]?show", "mess"),
    (r"(?:mother)?-?fuckin[g']?|f-ing|effing", "flipping"),
    (r"(?:mother)?-?fucker(?P<x>s?)", r"goof\g<x>"),
    (r"fucked", "wrecked"),
    (r"fucks", "hoots"),
    (r"fuck", "heck"),
    (r"(?P<x>oh|ah|aw|ugh|well|hell)(?P<y>,?) (?:shit|crap)", r"\g<x>\g<y> crud"),
    (rf"{_SENTENCE_START}(?:shit|crap)(?=[.!?,]|$)", "crud"),
    (r"(?:bull|horse)-?(?:shit|crap)(?:ting)?", "nonsense"),
    (r"bat-?shit", "totally"),
    (r"ape-?shit", "bananas"),
    (r"(?:dip|dumb)-?shit(?P<x>s?)|shit-?head(?P<z>s?)", r"goof\g<x>\g<z>"),
    (r"shit-?hole(?P<x>s?)", r"dump\g<x>"),
    (r"shit-?(?:load|ton)(?P<x>s?)", r"ton\g<x>"),
    (r"(?:shit|crap)ting (?P<x>me|you|us)", r"kidding \g<x>"),
    (r"(?:shit|crap)t(?:y|iest|ier)|crapp(?:y|iest|ier)|(?<=\ba )(?:shit|crap)(?= [a-z])", "lousy"),
    (r"(?:like|as) shit", "like garbage"),
    (r"shits?", "stuff"),
    (r"shitt(?:ing|ed)", "messing"),
    (r"crapp(?P<x>ed|ing) out", r"conk\g<x> out"),
    (r"crapp(?P<x>ed|ing)", r"mess\g<x>"),
    (r"craps?", "junk"),
    (r"(?:god-?)?dam(?:n ?|m)it", "darn it"),
    (r"(?:god-?)?damn(?P<x>ed)?|god-?dam", r"darn\g<x>"),
    (r"hell(?!'s (?:kitchen|angels))", "heck"),
    (r"pain in the (?:ass|arse)", "pain in the neck"),
    (r"(?<=, )my (?:ass|arse)", "my foot"),
    (r"half-?ass(?:ed)?", "half-baked"),
    (r"(?:bad|kick)-?ass(?:es)?", "awesome"),
    (r"(?:smart|wise)-?ass(?:es)?", "smart aleck"),
    (r"(?:dumb|jack)-?ass(?:e(?P<x>s))?|(?:ass|arse)-?(?:hole|hat|wipe)(?P<z>s?)", r"goof\g<x>\g<z>"),
    (r"(?P<x>\w+)-ass", r"\g<x>"),
    (r"(?:ass|arse)", "butt"),
    (r"(?:asses|arses)", "butts"),
    (r"bitch(?P<x>ed|ing)", r"grip\g<x>"),
    (r"bitch (?P<x>about|at|to)", r"gripe \g<x>"),
    (r"bitchy", "cranky"),
    (r"bitch(?:e(?P<x>s))?|bastard(?P<z>s?)", r"jerk\g<x>\g<z>"),
    (r"piss off", "buzz off"),
    (r"piss(?P<x>ed|ing)? (?P<y>me|you|them|him|her|us|people|everyone|off)", r"tick\g<x> \g<y>"),
    (r"pisses", "ticks"),
    (r"pissed", "ticked off"),
    (r"piss(?P<x>ing)?", r"whizz\g<x>"),
    (r"dick-?(?:head|wad)(?P<x>s?)", r"goof\g<x>"),
    (r"(?<!moby )(?-i:dick)(?P<x>s?)", r"jerk\g<x>"),  # with a capital it is somebody's name
    (r"(?<=\ba )prick|(?<=\byou )prick|(?<=\blittle )prick", "jerk"),
    (r"(?:cock-?sucker|douche-?bag|douche|cunt|twat|wanker|whore|slut)(?P<x>s?)", r"jerk\g<x>"),
    (r"bollocks", "nonsense"),
))
_INITIALS = tuple((re.compile(rf"\b{short}\b", re.I), polite) for short, polite in (
    ("wtf", "what the heck"), ("ffs", "for Pete's sake"), ("stfu", "hush"), ("omfg", "oh my gosh")))
_INSIDE = re.compile(r"fuck(in)?", re.I)  # no innocent word has this in it


def _with_case(polite: str, rude: str) -> str:
    if rude.isupper() and len(rude) > 1:
        return polite.upper()
    return polite[:1].upper() + polite[1:] if rude[:1].isupper() else polite


def _is_title(match: re.Match) -> bool:
    """True for a name such as the game Hell Let Loose: capitals in the middle of a sentence, on this word and the next."""
    word, before = match["word"], match.string[:match.start("word")].rstrip(" '\"")
    is_capital = word[0].isupper() and not (word.isupper() and len(word) > 1)
    return is_capital and bool(before) and (before[-1].isalnum() or before[-1] == ",") and bool(re.match(r" [A-Z][a-z]", match.string[match.end():]))


def _put(match: re.Match, polite: str) -> str:
    if _is_title(match):
        return match[0]
    word = _with_case(match.expand(polite), match["word"])
    if not match["article"]:
        return word
    article = match["article"][0] + ("n" if word[0].lower() in "aeiou" else "")
    return f"{article}{match['gap']}{word}"


def _spell_out(match: re.Match, polite: str) -> str:
    is_start = re.search(r"(?:^|[.!?])\W*$", match.string[max(0, match.start() - 20):match.start()])
    return polite[0].upper() + polite[1:] if is_start else polite


def swap(text: str) -> str:
    """The same line without the swearing. Links, paths and file names are left exactly as they are."""
    parts, end = [], 0
    for exact in filter(lambda word: _EXACT.search(word[0]), _WORD.finditer(text)):
        parts += [_swap_words(text[end:exact.start()]), exact[0]]
        end = exact.end()
    return "".join([*parts, _swap_words(text[end:])])


def _swap_words(text: str) -> str:
    for pattern, whole in _HIDDEN:
        text = pattern.sub(lambda match, whole=whole: _with_case(match.expand(whole), match[0]), text)
    for pattern, polite in _INITIALS:
        text = pattern.sub(lambda match, polite=polite: _spell_out(match, polite), text)
    for pattern, polite in _SWAPS:
        text = pattern.sub(lambda match, polite=polite: _put(match, polite), text)
    return _INSIDE.sub(lambda match: _with_case("flippin" if match[1] else "heck", match[0]), text)


def is_on() -> bool:
    return _is_on


def set_on(wanted: bool) -> None:
    """Switch it, and remember that for next time."""
    global _is_on
    _is_on = wanted
    try:
        FLAG.touch() if wanted else FLAG.unlink(missing_ok=True)
    except OSError:
        log.exception("could not save the clean speech setting")


def tidy(text: str) -> str:
    """`text` as he may say it. For his own words only, never for a name or a task he was given."""
    return swap(text) if _is_on else text


def prompt(text: str) -> str:
    """Instructions about his character, reworded if he has to keep it clean."""
    if not _is_on:
        return text
    for rude, polite in REWORDED:
        text = text.replace(rude, polite)
    return text
