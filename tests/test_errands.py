from zib.errands import extract_url


def test_extracts_a_full_url():
    assert extract_url("read https://example.com/page please") == "https://example.com/page"


def test_strips_trailing_punctuation():
    assert extract_url("check https://example.com/x.") == "https://example.com/x"
    assert extract_url("(see https://example.com)") == "https://example.com"


def test_bare_domain_gets_https():
    assert extract_url("look up reddit.com for me") == "https://reddit.com"


def test_bare_domain_with_a_path():
    assert extract_url("open en.wikipedia.org/wiki/Cat") == "https://en.wikipedia.org/wiki/Cat"


def test_no_url_returns_none():
    assert extract_url("what time is it") is None
    assert extract_url("tell me about cats") is None


def test_a_full_url_wins_over_a_bare_domain():
    assert extract_url("not foo.com but https://bar.org/y") == "https://bar.org/y"
