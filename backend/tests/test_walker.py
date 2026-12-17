"""Regression tests for recursive repository file discovery."""

from pathlib import Path

from app.ingestion.walker import discover_source_files


def test_discover_source_files_recurses_into_nested_directories(tmp_path: Path):
    nested_file = tmp_path / "packages" / "api" / "src" / "handlers" / "users.py"
    nested_file.parent.mkdir(parents=True)
    nested_file.write_text("def get_users():\n    return []\n", encoding="utf-8")

    discovered = discover_source_files(tmp_path)

    assert any(file.rel_path == "packages/api/src/handlers/users.py" for file in discovered)