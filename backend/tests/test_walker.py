"""Regression tests for recursive repository file discovery."""

from pathlib import Path

from app.ingestion.walker import discover_source_files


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
    ]
    skipped = [
        "static/jquery.js",
        "public/css/bootstrap.css",
        "wwwroot/react/index.js",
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
