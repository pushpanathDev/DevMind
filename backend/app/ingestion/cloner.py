"""Safe, shallow git cloning of validated repositories.

Security properties:
- URL is validated against an allowlist before use (SSRF guard).
- ``git`` is invoked via an argument list (never a shell string) -> no shell
  injection.
- Shallow, single-branch, no-tags, submodules disabled, with a hard timeout.
- Only the files that the walker reads are downloaded, no images or videos.
- ``GIT_TERMINAL_PROMPT=0`` so a private/missing repo fails fast instead of
  hanging on a credential prompt.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import subprocess
from pathlib import Path

from ..config import get_settings
from ..security import validate_git_url
from ..user_errors import UserFacingError
from .walker import DOC_EXT_LANGUAGE, EXT_LANGUAGE, ROOT_PRIORITY_FILES, SKIP_DIRS, TEMPLATE_EXT_LANGUAGE

logger = logging.getLogger("devmind.cloner")


class CloneError(UserFacingError):
    """The message is shown to the user: no paths and no output of git."""


def _force_rmtree(path: Path) -> None:
    """Remove a directory tree, handling Windows read-only files in .git/."""
    def _handle_readonly(func, fpath, _exc):
        # On Windows, .git packs and index files are marked read-only.
        # chmod to writable, then retry.
        try:
            os.chmod(fpath, stat.S_IWRITE)
            func(fpath)
        except Exception:
            pass  # may fail: clone_repo checks that the folder is gone

    shutil.rmtree(path, onerror=_handle_readonly)


def clone_repo(git_url: str, dest_dir: Path) -> None:
    """Clone ``git_url`` into ``dest_dir``.

    Raises ``CloneError`` on validation failure, timeout, or git error.
    """
    settings = get_settings()
    safe_url = validate_git_url(git_url, settings.allowed_hosts)

    if dest_dir.exists():
        _force_rmtree(dest_dir)
        # Verify it's actually gone — Windows can silently fail on locked files
        if dest_dir.exists():
            logger.error("Could not remove %s: a process may have files locked", dest_dir)
            raise CloneError("The old copy of the repo is still in use. Please try again in a moment.")
    dest_dir.parent.mkdir(parents=True, exist_ok=True)

    clone_cmd = [
        "git",
        "-c", "protocol.file.allow=never",  # never clone from a file:// path
        "clone",
        "--depth", "1",
        "--single-branch",
        "--no-tags",
        "--filter=blob:none",       # file contents come with the checkout, only for the files we want
        "--no-checkout",
        safe_url,
        str(dest_dir),
    ]
    checkout_cmd = [
        "git",
        "-C", str(dest_dir),
        "-c", "core.sparseCheckout=true",
        "-c", "core.sparseCheckoutCone=false",
        "-c", "core.ignoreCase=true",
        "checkout",
    ]

    # What the walker reads. The last matching line wins, so the skipped folders come last.
    # "!folder/" would not do: git still copies the files inside that match a line above.
    patterns = []
    for languages in (EXT_LANGUAGE, TEMPLATE_EXT_LANGUAGE, DOC_EXT_LANGUAGE):
        for extension in languages:
            patterns.append(f"*{extension}\n")
    for name in sorted(ROOT_PRIORITY_FILES):
        patterns.append(f"/{name}\n")
    for folder in sorted(SKIP_DIRS):
        patterns.append(f"!**/{folder}/**\n")

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "echo"

    for cmd in (clone_cmd, checkout_cmd):
        if cmd is checkout_cmd:
            info_dir = dest_dir / ".git" / "info"
            info_dir.mkdir(exist_ok=True)
            (info_dir / "sparse-checkout").write_text("".join(patterns), encoding="utf-8")
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=settings.clone_timeout_s,
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise CloneError(
                f"Copying the repo from GitHub took longer than {settings.clone_timeout_s} seconds. "
                "Please try again later."
            ) from exc
        except FileNotFoundError as exc:
            raise CloneError("The server cannot copy repos right now: git is missing.") from exc

        if proc.returncode != 0:
            _force_rmtree(dest_dir)
            logger.error("git failed: %s", (proc.stderr or "").strip())
            raise CloneError(
                "Could not copy the repo from GitHub. Check that the link is right and the repo is public."
            )

    enforce_repo_size(dest_dir)


def enforce_repo_size(repo_dir: Path) -> None:
    """Reject repos that exceed the configured on-disk size (DoS guard)."""
    settings = get_settings()
    max_bytes = settings.max_repo_mb * 1024 * 1024
    total = 0
    for path in repo_dir.rglob("*"):
        if path.is_file():
            try:
                total += path.stat().st_size
            except OSError:
                continue
            if total > max_bytes:
                shutil.rmtree(repo_dir, ignore_errors=True)
                raise CloneError(f"The repo is too large: the limit is {settings.max_repo_mb} MB.")


def cleanup_repo(repo_dir: Path) -> None:
    if repo_dir.exists():
        _force_rmtree(repo_dir)
