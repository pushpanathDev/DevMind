"""Essential security helpers.

DevMind clones untrusted repositories and feeds untrusted text to an LLM, so
the two riskiest entry points are (1) the clone URL (SSRF / command injection)
and (2) file-system traversal while walking a cloned repo. These helpers guard
both. No target code is ever executed; repos are only parsed as data.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from urllib.parse import urlparse

# owner/repo path segments, e.g. /langchain-ai/langgraph(.git)
_REPO_PATH_RE = re.compile(r"^/[\w.-]+/[\w.-]+/?$")


class UnsafeUrlError(ValueError):
    """Raised when a clone URL fails validation."""


def validate_git_url(url: str, allowed_hosts: list[str]) -> str:
    """Validate and normalize a clone URL.

    Only ``https://<allowed-host>/owner/repo`` is permitted. Anything else
    (other schemes, credentials in the URL, IP literals, internal hosts) is
    rejected to prevent SSRF and protocol-smuggling.
    """
    if not url or not isinstance(url, str):
        raise UnsafeUrlError("Empty URL")

    url = url.strip()
    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise UnsafeUrlError(
            f"Only https clone URLs are allowed (got scheme '{parsed.scheme}')"
        )

    if parsed.username or parsed.password:
        raise UnsafeUrlError("Credentials embedded in URL are not allowed")

    host = (parsed.hostname or "").lower()
    if not host:
        raise UnsafeUrlError("Missing host")

    # Reject raw IPs and loopback/internal names.
    try:
        ipaddress.ip_address(host)
        is_ip = True
    except ValueError:
        is_ip = False
    # Raised outside the try: UnsafeUrlError is a ValueError and would be swallowed
    if is_ip:
        raise UnsafeUrlError("IP-literal hosts are not allowed")

    if host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        raise UnsafeUrlError(f"Host '{host}' is not allowed")

    allowed = set()
    for h in allowed_hosts:
        allowed.add(h.lower())
    if host not in allowed:
        raise UnsafeUrlError(
            f"Host '{host}' is not in the allowlist {allowed_hosts}"
        )

    if not _REPO_PATH_RE.match(parsed.path):
        raise UnsafeUrlError(
            "URL path must look like '/owner/repo'"
        )

    # Normalize: strip trailing slash, ensure single clean https URL.
    clean_path = parsed.path.rstrip("/")
    return f"https://{host}{clean_path}"


def repo_name_from_url(url: str) -> str:
    """Derive a human-friendly 'owner/repo' name from a validated URL."""
    path = urlparse(url).path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    return path


def is_within_directory(base: Path, target: Path) -> bool:
    """Return True if ``target`` resolves to a path inside ``base``.

    Used as a path-traversal guard while walking cloned repos.
    """
    try:
        base_resolved = base.resolve()
        target_resolved = target.resolve()
    except (OSError, RuntimeError):
        return False
    return base_resolved == target_resolved or base_resolved in target_resolved.parents
