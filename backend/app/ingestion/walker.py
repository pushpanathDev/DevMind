"""Discover source files in a cloned repo, with filtering and a traversal guard.

We index two classes of files:
1. Source code  — parsed with tree-sitter for AST-aware chunking
2. Documentation — README, markdown docs, and project manifests
    (package.json, pyproject.toml, Cargo.toml, go.mod)
    These are plain-text chunked and are essential for answering overview
    questions like "what is the purpose of this project".
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from ..config import get_settings
from ..security import is_within_directory

logger = logging.getLogger("devmind.walker")

# ─── Source-code extensions ──────────────────────────────────────────────────
EXT_LANGUAGE = {
    ".py":   "python",
    ".js":   "javascript",
    ".jsx":  "javascript",
    ".mjs":  "javascript",
    ".cjs":  "javascript",
    ".ts":   "typescript",
    ".tsx":  "tsx",
    ".go":   "go",
    ".rs":   "rust",
    ".java": "java",
    ".rb":   "ruby",
    ".cpp":  "cpp",
    ".cc":   "cpp",
    ".c":    "c",
    ".h":    "c",
    ".cs":   "c_sharp",
    ".php":  "php",
    ".swift":"swift",
    ".kt":   "kotlin",
    ".scala":"scala",
}

# ─── Documentation / manifest extensions ─────────────────────────────────────
# These are always discovered and plain-text chunked (no AST parser needed).
DOC_EXT_LANGUAGE = {
    ".md":   "markdown",
    ".mdx":  "markdown",
    ".rst":  "rst",
    ".txt":  "text",
    ".toml": "toml",
}

# ─── Template / markup extensions ─────────────────────────────────────────────
# Web templates often contain embedded JavaScript with real application logic
# (e.g. A* algorithm inside an HTML canvas script, AJAX handlers, etc.).
# These are window-chunked (no AST parser) but critical for complete coverage.
TEMPLATE_EXT_LANGUAGE = {
    ".html":  "html",
    ".htm":   "html",
    ".jinja": "html",
    ".j2":    "html",
    ".ejs":   "html",
    ".hbs":   "html",
    ".vue":   "vue",
    ".svelte":"svelte",
    ".css":   "css",
    ".scss":  "scss",
    ".sass":  "sass",
    ".less":  "less",
    ".yaml":  "yaml",
    ".yml":   "yaml",
    ".json":  "json",
    ".xml":   "xml",
    ".sql":   "sql",
}

# Root-level filenames that are always included even if extension not listed.
ROOT_PRIORITY_FILES = {
    "readme.md", "readme.rst", "readme.txt", "readme",
    "contributing.md", "changelog.md", "license.md",
    "package.json", "pyproject.toml", "cargo.toml",
    "go.mod", "makefile", "justfile",
    "setup.py", "setup.cfg",
}

# Directories to skip entirely during traversal.
# IMPORTANT: Do NOT add generic dirs like static/ or public/ here — web frameworks
# (Django, Flask, Rails) put application code inside those.  Vendor detection for
# individual files is handled by _is_vendor_file().  Only add dirs that are
# ALWAYS generated/third-party with no application code.
SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "out",
    ".venv", "venv", "__pycache__", ".next", ".cache",
    "coverage", ".mypy_cache", ".pytest_cache", ".idea", ".vscode",
    "target",       # Rust/Java build output
    "bower_components", "jspm_packages",
    "third_party", "third-party", "3rdparty",
    # Font / icon libraries downloaded for offline use
    "fonts", "font", "webfonts",
    # Bundle output
    ".output", ".nuxt", ".svelte-kit", ".parcel-cache",
    # Django collectstatic output — always auto-generated, never application code.
    # Running `manage.py collectstatic` copies ALL static files (including Django
    # admin's vendored JS/CSS) into this single directory.
    "staticfiles",
    "collected_static", "public_assets",
}

# Path segment pairs that together indicate auto-generated or framework-owned files.
# e.g.  static/admin/  →  Django's built-in admin interface static files
# e.g.  static/vendor/ →  explicitly vendored third-party assets
_VENDOR_PATH_SEGMENTS = {
    # Django admin built-ins (django.contrib.admin ships these)
    ("static", "admin"),
    # Explicitly vendored sub-dirs inside any static root
    ("static", "vendor"),
    ("static", "vendors"),
    ("static", "lib"),
    ("static", "libs"),
    ("assets", "vendor"),
    ("assets", "vendors"),
    ("public", "vendor"),
}

# File name patterns that indicate vendored / auto-generated / minified code.
# These are skipped even if their extension would normally be indexed.
_VENDOR_FILENAME_SUBSTRINGS = {
    ".min.", ".bundle.", ".packed.", ".compiled.", ".generated.",
    "-min.", "-bundle.", "-packed.",
}

# Known vendor library filenames (exact stem match, case-insensitive).
_VENDOR_STEMS = {
    "jquery", "bootstrap", "angular", "react", "vue", "lodash",
    "underscore", "moment", "popper", "d3", "three",
    "font-awesome", "fontawesome", "material-icons",
    "normalize", "reset", "modernizr", "polyfill", "polyfills",
    "tailwind", "bulma", "foundation", "animate",
    "all",          # font-awesome's "all.css" / "all.min.css"
    # Django admin vendored JS (shipped inside django.contrib.admin)
    "xregexp",      # XRegExp regex engine (~3000 lines)
    "select2",      # Select2 dropdown library
    "jquery-init", "prepopulate", "prepopulate-init",
    "collapse", "inlines", "change_form", "actions",
    "core",         # django admin core.js (DOM helpers — not your code)
}

# Folders named after a third-party library.
_KNOWN_LIBRARY_DIRS = {
    "font-awesome", "fontawesome", "bootstrap", "jquery",
    "materialize", "semantic-ui", "animate.css", "xregexp",
    "leaflet", "chart.js", "select2", "tinymce",
    "ckeditor", "summernote", "datatables", "codemirror",
    "ace", "prism", "highlight.js", "moment", "lodash",
    "axios", "vue", "react", "angular",
}

# The library names above only count inside one of these folders, file names only for web files:
# src/click/core.py and src/react/hooks.ts are the repo's own code.
_WEB_ASSET_DIRS = {"static", "assets", "public", "vendor", "vendors", "wwwroot"}
_WEB_ASSET_EXTENSIONS = {".js", ".mjs", ".cjs", ".css", ".scss", ".less"}


def _is_vendor_file(path: Path, repo_dir: Path) -> bool:
    """Return True if the file looks like a vendored / auto-generated library."""
    name_lower = path.name.lower()
    stem_lower = path.stem.lower()

    # 1. Minified / bundled filename patterns (.min.js, -bundle.js …)
    for substr in _VENDOR_FILENAME_SUBSTRINGS:
        if substr in name_lower:
            return True

    folders = []
    for folder in path.relative_to(repo_dir).parts[:-1]:
        folders.append(folder.lower())

    # 2. Any folder above the file is in SKIP_DIRS
    for folder in folders:
        if folder in SKIP_DIRS:
            return True

    # 3. Two folders in a row that mean the files belong to a framework or library
    for i in range(len(folders) - 1):
        pair = (folders[i], folders[i + 1])
        if pair in _VENDOR_PATH_SEGMENTS:
            return True

    # 4. Any file of a library folder inside an asset folder: static/fontawesome/metadata/icons.yml.
    #    The order matters: packages/react/public/ is the repo's own code.
    in_asset_dir = False
    for folder in folders:
        if in_asset_dir and folder in _KNOWN_LIBRARY_DIRS:
            return True
        if folder in _WEB_ASSET_DIRS:
            in_asset_dir = True

    # 5. A web file in an asset folder, named after a library
    if not in_asset_dir or path.suffix.lower() not in _WEB_ASSET_EXTENSIONS:
        return False
    clean_stem = stem_lower.replace(".min", "").replace(".bundle", "")
    return clean_stem in _VENDOR_STEMS


# Every folder is walked; doc files are kept only inside these folders and in the repo root.
DOC_DIRS = {"docs", "doc", "documentation", "wiki", "guides", "examples"}


@dataclass
class SourceFile:
    abs_path: Path
    rel_path: str
    language: str


def discover_source_files(repo_dir: Path) -> list[SourceFile]:
    """Return source + doc files under ``repo_dir`` honouring limits/guards."""
    settings = get_settings()
    repo_dir = Path(repo_dir).resolve()
    max_file_bytes = settings.max_file_kb * 1024

    results: list[SourceFile] = []
    seen: set[Path] = set()

    def _add(path: Path, language: str) -> None:
        resolved = path.resolve()
        if resolved in seen:
            return
        if len(results) >= settings.max_files:
            return
        if not is_within_directory(repo_dir, resolved):
            return
        try:
            size = path.stat().st_size
            if size > max_file_bytes:
                return
        except OSError:
            return

        # Skip vendored/minified third-party files
        if _is_vendor_file(path, repo_dir):
            logger.debug("Skipping vendor file: %s", path.relative_to(repo_dir))
            return

        rel = resolved.relative_to(repo_dir).as_posix()
        seen.add(resolved)
        results.append(SourceFile(abs_path=resolved, rel_path=rel, language=language))

    # ── Pass 1: priority docs at the repo root ───────────────────────────────
    for entry in repo_dir.iterdir():
        if entry.is_file() and entry.name.lower() in ROOT_PRIORITY_FILES:
            lang = DOC_EXT_LANGUAGE.get(entry.suffix.lower(), "text")
            _add(entry, lang)

    # ── Pass 2: full tree walk ────────────────────────────────────────────────
    for path in _iter_files(repo_dir):
        if len(results) >= settings.max_files:
            break
        extension = path.suffix.lower()

        # Source code
        if lang := EXT_LANGUAGE.get(extension):
            _add(path, lang)
            continue

        # Template / markup files (HTML, CSS, YAML, SQL, etc.)
        if lang := TEMPLATE_EXT_LANGUAGE.get(extension):
            _add(path, lang)
            continue

        # Doc files — include if in a docs/ sub-dir OR at root
        if lang := DOC_EXT_LANGUAGE.get(extension):
            parts = set(path.relative_to(repo_dir).parts[:-1])
            in_doc_dir = bool(parts & DOC_DIRS)
            at_root = len(path.relative_to(repo_dir).parts) == 1
            if in_doc_dir or at_root:
                _add(path, lang)

    if len(results) >= settings.max_files:
        logger.warning(
            "File discovery reached MAX_FILES=%d for %s; remaining files were not indexed",
            settings.max_files,
            repo_dir,
        )

    return results


def _iter_files(repo_dir: Path):
    """Walk the tree, pruning directories that should be skipped."""
    stack = [repo_dir]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in sorted(entries, key=lambda e: e.name.lower()):
            if entry.is_symlink():
                continue  # never follow symlinks
            if entry.is_dir():
                if entry.name in SKIP_DIRS:
                    continue
                stack.append(entry)
            elif entry.is_file():
                yield entry


def read_text(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None
    if "\x00" in text:
        return None     # a binary file; Postgres cannot store this character
    return text
