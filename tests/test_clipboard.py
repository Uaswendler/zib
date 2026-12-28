from zib.clipboard import tidy


def test_tidy_strips_surrounding_whitespace():
    assert tidy("  hello there  ") == "hello there"


def test_tidy_leaves_short_text_whole():
    assert tidy("gato") == "gato"


def test_tidy_caps_long_text_with_an_ellipsis():
    out = tidy("x" * 5000, limit=100)
    assert out.endswith("…") and len(out) <= 102


def test_tidy_handles_empty():
    assert tidy("") == ""
    assert tidy(None) == ""
