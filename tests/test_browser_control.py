import subprocess

import pytest

from app.tools.browser_control import (
    open_url,
    open_website,
    search_web,
    validate_url,
)


def fake_success_runner(calls):
    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    return runner


def test_validate_approved_domain():
    assert validate_url("https://github.com") == "https://github.com"


def test_validate_approved_subdomain():
    assert (
        validate_url("https://docs.python.org/3/")
        == "https://docs.python.org/3/"
    )


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "data:text/html,test",
        "ftp://github.com",
        "https://github.com.evil.com",
        "https://evil.com",
        "https://127.0.0.1",
        "http://192.168.1.1",
        "https://user:password@github.com",
        "https://github.com:8443",
        "https://github.com/path with spaces",
        "https://github.com\\@evil.com",
    ],
)
def test_reject_unsafe_or_unapproved_urls(url):
    with pytest.raises(ValueError):
        validate_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        None,
        "https://",
        "https://github.com:invalid",
    ],
)
def test_reject_malformed_urls(url):
    with pytest.raises(ValueError):
        validate_url(url)


def test_open_approved_url():
    calls = []
    result = open_url(
        "https://github.com",
        runner=fake_success_runner(calls),
        opener_path="/usr/bin/xdg-open",
    )

    assert result == {
        "url": "https://github.com",
        "status": "opened",
    }
    assert calls[0][0] == [
        "/usr/bin/xdg-open",
        "https://github.com",
    ]
    assert calls[0][1]["timeout"] == 10


def test_open_website_alias():
    calls = []

    result = open_website(
        "github",
        runner=fake_success_runner(calls),
        opener_path="/usr/bin/xdg-open",
    )

    assert result["url"] == "https://github.com"
    assert result["status"] == "opened"


def test_reject_unknown_website():
    with pytest.raises(ValueError, match="not in IRRU's approved"):
        open_website("unknown-example-site.com")


def test_search_web_encodes_query():
    calls = []

    result = search_web(
        "Python Django tutorials",
        runner=fake_success_runner(calls),
        opener_path="/usr/bin/xdg-open",
    )

    assert result["status"] == "opened"
    assert (
        result["url"]
        == "https://www.google.com/search?q=Python+Django+tutorials"
    )


def test_reject_empty_search():
    with pytest.raises(ValueError, match="provide something to search"):
        search_web(" ")


def test_reject_long_search():
    with pytest.raises(ValueError, match="too long"):
        search_web("a" * 501)


def test_browser_launch_failure():
    def failed_runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "failed")

    with pytest.raises(ValueError, match="Could not open"):
        open_url(
            "https://github.com",
            runner=failed_runner,
            opener_path="/usr/bin/xdg-open",
        )


def test_browser_launch_timeout():
    def timeout_runner(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 10)

    with pytest.raises(ValueError, match="timed out"):
        open_url(
            "https://github.com",
            runner=timeout_runner,
            opener_path="/usr/bin/xdg-open",
        )


def test_browser_never_uses_shell():
    calls = []

    open_url(
        "https://github.com",
        runner=fake_success_runner(calls),
        opener_path="/usr/bin/xdg-open",
    )

    assert calls[0][1].get("shell") is not True
