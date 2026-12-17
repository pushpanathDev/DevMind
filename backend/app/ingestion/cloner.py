"""Safe, shallow git cloning of validated repositories.

Security properties:
- URL is validated against an allowlist before use (SSRF guard).
- ``git`` is invoked via an argument list (never a shell string) -> no shell
  injection.
- Shallow, single-branch, no-tags, submodules disabled, with a hard timeout.
- ``GIT_TERMINAL_PROMPT=0`` so a private/missing repo fails fast instead of
  hanging on a credential prompt.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

from ..config import get_settings
from ..security import validate_git_url


class CloneError(RuntimeError):
    pass


def _force_rmtree(path: Path) -> None:
    """Remove a directory tree, handling Windows read-only files in .git/."""
    def _handle_readonly(func, fpath, _exc):
        # On Windows, .git packs and index files are marked read-only.
        # chmod to writable, then retry.
        try:
            os.chmod(fpath, stat.S_IWRITE)
            func(fpath)
        except Exception:
            pass  # best-effort; git clone will fail with a clear message if not cleared

    shutil.rmtree(path, onerror=_handle_readonly)


def clone_repo(git_url: str, dest_dir: Path) -> Path:
    """Clone ``git_url`` into ``dest_dir`` and return the path.

    Raises ``CloneError`` on validation failure, timeout, or git error.
    """
    settings = get_settings()
    safe_url = validate_git_url(git_url, settings.allowed_hosts)

    dest_dir = Path(dest_dir)
    if dest_dir.exists():
        _force_rmtree(dest_dir)
        # Verify it's actually gone — Windows can silently fail on locked files
        if dest_dir.exists():
            raise CloneError(
                f"Could not remove existing repo directory: {dest_dir}. "
                "A process may have files locked. Try again in a moment."
            )
    dest_dir.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "git",
        "-c", "protocol.file.allow=never",  # block file:// protocol smuggling
        "clone",
        "--depth", "1",
        "--single-branch",
        "--no-tags",
        safe_url,
        str(dest_dir),
    ]

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "echo"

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
            f"Clone timed out after {settings.clone_timeout_s}s"
        ) from exc
    except FileNotFoundError as exc:
        raise CloneError("git executable not found on PATH") from exc

    if proc.returncode != 0:
        _force_rmtree(dest_dir)
        stderr = (proc.stderr or "").strip()
        raise CloneError(f"git clone failed: {stderr[:500]}")

    enforce_repo_size(dest_dir)
    return dest_dir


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
                raise CloneError(
                    f"Repo exceeds size limit of {settings.max_repo_mb} MB"
                )


def cleanup_repo(repo_dir: Path) -> None:
    if Path(repo_dir).exists():
        _force_rmtree(Path(repo_dir))
