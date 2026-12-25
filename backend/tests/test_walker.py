"""Regression tests for recursive repository file discovery."""

import subprocess
from pathlib import Path

import pytest

from app.ingestion import cloner
from app.ingestion.walker import discover_source_files, read_text


def test_discover_source_files_recurses_into_nested_directories(tmp_path: Path):
    nested_file = tmp_path / "packages" / "api" / "src" / "handlers" / "users.py"
    nested_file.parent.mkdir(parents=True)
    nested_file.write_text("def get_users():\n    return []\n", encoding="utf-8")

    discovered = discover_source_files(tmp_path)

    assert any(file.rel_path == "packages/api/src/handlers/users.py" for file in discovered)


def test_library_names_only_count_for_web_files_in_asset_folders(tmp_path: Path):
    kept = [
        "src/click/core.py",
        "app/actions.py",
        "app/actions.js",
        "src/react/hooks.ts",
        "static/core.py",
        "static/app.js",
        "static/bootstrap.yml",
        "packages/react/public/index.html",
    ]
    skipped = [
        "static/jquery.js",
        "public/css/bootstrap.css",
        "wwwroot/react/index.js",
        "static/fontawesome/metadata/icons.yml",
        "src/app.min.js",
        "static/admin/page.js",
        "node_modules/pkg/index.js",
    ]
    for rel_path in kept + skipped:
        path = tmp_path / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x = 1\n", encoding="utf-8")

    found = []
    for file in discover_source_files(tmp_path):
        found.append(file.rel_path)

    assert sorted(found) == sorted(kept)


def test_a_text_with_a_zero_character_is_not_read(tmp_path: Path):
    path = tmp_path / "data.txt"
    path.write_bytes(b"one\x00two")
    assert read_text(path) is None
    path.write_bytes(b"one two")
    assert read_text(path) == "one two"


# ── Cloning a local repo ─────────────────────────────────────────────────────

@pytest.fixture
def origin(tmp_path, monkeypatch):
    """A git repo on disk; clone_repo may copy it although it is no https link."""
    folder = tmp_path / "origin"
    for rel_path in ["README", "src/Main.PY", "docs/guide.md", "web/page.html", "logo.png", "docs/film.mp4",
                     "node_modules/pkg/index.js", "src/build/out.py"]:
        path = folder / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"content of {rel_path}\n", encoding="utf-8")
    git = ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q"], ["config", "uploadpack.allowFilter", "true"],
                 ["config", "uploadpack.allowAnySHA1InWant", "true"], ["add", "-f", "."],
                 ["commit", "-q", "--no-gpg-sign", "-m", "first"]):
        subprocess.run(git + args, check=True, capture_output=True)

    real_run = subprocess.run

    def run_with_local_repos(cmd, **kwargs):
        allowed = []
        for part in cmd:
            allowed.append(part.replace("protocol.file.allow=never", "protocol.file.allow=always"))
        return real_run(allowed, **kwargs)

    monkeypatch.setattr(cloner.subprocess, "run", run_with_local_repos)
    monkeypatch.setattr(cloner, "validate_git_url", lambda url, hosts: url)
    return folder


def test_clone_copies_only_what_the_walker_reads(origin, tmp_path):
    copy = tmp_path / "copy"
    cloner.clone_repo(origin.as_uri(), copy)

    copied = []
    for path in copy.rglob("*"):
        if path.is_file() and ".git" not in path.relative_to(copy).parts:
            copied.append(path.relative_to(copy).as_posix())
    assert sorted(copied) == ["README", "docs/guide.md", "src/Main.PY", "web/page.html"]

    in_origin = []
    for file in discover_source_files(origin):
        in_origin.append(file.rel_path)
    in_copy = []
    for file in discover_source_files(copy):
        in_copy.append(file.rel_path)
    assert in_copy == in_origin

    # The image was not even downloaded.
    missing = subprocess.run(["git", "-C", str(copy), "rev-list", "--objects", "--missing=print", "HEAD"],
                             capture_output=True, text=True, check=True).stdout
    assert missing.count("\n?") == 4


def test_a_failed_clone_shows_no_git_output_and_no_path(origin, tmp_path, caplog):
    with pytest.raises(cloner.CloneError) as info:
        cloner.clone_repo((tmp_path / "nothing").as_uri(), tmp_path / "copy")
    assert str(info.value) == ("Could not copy the repo from GitHub. "
                               "Check that the link is right and the repo is public.")
    assert "fatal" in caplog.text


@pytest.mark.parametrize("slow_command", ["clone", "checkout"])
def test_a_slow_git_command_gives_a_clear_sentence(tmp_path, monkeypatch, slow_command):
    copy = tmp_path / "copy"

    def run(cmd, **kwargs):
        if slow_command in cmd:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        (copy / ".git").mkdir(parents=True)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(cloner.subprocess, "run", run)
    with pytest.raises(cloner.CloneError, match="^Copying the repo from GitHub took longer than"):
        cloner.clone_repo("https://github.com/a/b", copy)
    assert not copy.exists()


def test_a_repo_over_the_size_limit_gives_a_clear_sentence(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(cloner.get_settings(), "max_repo_mb", 0)
    with pytest.raises(cloner.CloneError, match="^The repo is too large: the limit is 0 MB.$"):
        cloner.enforce_repo_size(tmp_path)
