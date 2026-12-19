"""Offline tests for URL validation (no network, no models)."""

import pytest

from app.security import UnsafeUrlError, repo_name_from_url, validate_git_url

ALLOWED = ["github.com"]


def test_valid_github_url():
    assert (
        validate_git_url("https://github.com/owner/repo", ALLOWED)
        == "https://github.com/owner/repo"
    )


def test_strips_trailing_slash():
    assert (
        validate_git_url("https://github.com/owner/repo/", ALLOWED)
        == "https://github.com/owner/repo"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/owner/repo",  # not https
        "git://github.com/owner/repo",  # bad scheme
        "ssh://git@github.com/owner/repo",  # bad scheme
        "file:///etc/passwd",  # local file
        "https://github.com/owner",  # not owner/repo
        "https://evil.com/owner/repo",  # host not allowlisted
        "https://localhost/owner/repo",  # localhost
        "https://127.0.0.1/owner/repo",  # ip literal
        "https://user:pass@github.com/owner/repo",  # credentials
        "",  # empty
    ],
)
def test_rejects_unsafe_urls(url):
    with pytest.raises(UnsafeUrlError):
        validate_git_url(url, ALLOWED)


def test_rejects_ip_literal_even_if_allowlisted():
    with pytest.raises(UnsafeUrlError, match="IP-literal"):
        validate_git_url("https://127.0.0.1/owner/repo", ["127.0.0.1"])


def test_repo_name_from_url():
    assert repo_name_from_url("https://github.com/owner/repo") == "owner/repo"
    assert repo_name_from_url("https://github.com/owner/repo.git") == "owner/repo"
