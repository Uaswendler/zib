import builtins

import pytest

from zib import browser
from zib.browser import CannotBrowse, is_safe_url, read_page, tidy_page


def test_http_and_https_are_safe():
    assert is_safe_url("http://example.com")
    assert is_safe_url("https://example.com/path?q=1")


def test_other_schemes_are_refused():
    assert not is_safe_url("file:///c:/secret.txt")
    assert not is_safe_url("javascript:alert(1)")
    assert not is_safe_url("data:text/html,hi")
    assert not is_safe_url("ftp://example.com")
    assert not is_safe_url("example.com")  # no scheme at all
    assert not is_safe_url("")


def test_tidy_page_collapses_whitespace():
    assert tidy_page("  hello \n\n  world\t ") == "hello world"


def test_tidy_page_caps_length():
    out = tidy_page("word " * 100, limit=10)
    assert out.endswith("…")
    assert len(out) <= 12


def test_read_page_returns_tidied_title_and_text():
    title, text = read_page("https://example.com", fetch=lambda url: ("  Title  ", "a\n\nb   c"))
    assert title == "Title"
    assert text == "a b c"


def test_read_page_passes_the_url_to_fetch():
    seen = []
    read_page("https://example.com/x", fetch=lambda url: seen.append(url) or ("", "ok"))
    assert seen == ["https://example.com/x"]


def test_read_page_refuses_an_unsafe_url_without_fetching():
    calls = []
    with pytest.raises(CannotBrowse):
        read_page("file:///etc/passwd", fetch=lambda url: calls.append(url) or ("", ""))
    assert calls == []


def test_fetch_page_without_playwright_gives_a_clean_message(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("playwright"):
            raise ImportError("no playwright here")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(CannotBrowse) as error:
        browser.fetch_page("https://example.com")
    assert "install" in str(error.value).lower()


def test_session_without_playwright_gives_a_clean_message(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("playwright"):
            raise ImportError("no playwright here")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(CannotBrowse) as error:
        with browser.Session():
            pass
    assert "install" in str(error.value).lower()
