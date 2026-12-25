"""Build the repo map: a text with every file of the repo and the symbols it defines.

It goes into the prompt only for overview questions when no main code was
found (llm/context.py), so the model still sees how the repo is built.

The idea comes from aider's repo map.
"""

from __future__ import annotations

import logging
from collections import defaultdict

from ..domain import Chunk
from .call_graph import _LINE_WINDOW_RE

logger = logging.getLogger("devmind.ingestion.repo_map")

_MAX_MAP_CHARS = 12_000   # a longer map is cut


def build_repo_map(chunks: list[Chunk]) -> str:
    """Build a tree-style repo map from chunks.

    Returns a compact string like::

        app/
          models.py
            class User
            class Product
          views.py
            def home
            def checkout
        utils/
          graph.py
            class Graph
            def shortest_path
    """
    by_file: dict[str, list[Chunk]] = defaultdict(list)
    for chunk in chunks:
        by_file[chunk.file_path].append(chunk)

    for file_chunks in by_file.values():
        file_chunks.sort(key=lambda chunk: chunk.start_line)

    tree = _build_tree(by_file)
    lines = _render_tree(tree, indent=0)

    text = "\n".join(lines)
    if len(text) > _MAX_MAP_CHARS:
        text = text[:_MAX_MAP_CHARS] + "\n… [repo map truncated]"

    logger.info("Repo map: %d files, %d symbols, %d chars",
                len(by_file), len(chunks), len(text))
    return text


def _symbol_label(chunk: Chunk) -> str:
    """One-line label for a symbol: 'def foo' or 'class Bar'."""
    kind = chunk.kind
    name = chunk.symbol

    if not name or _LINE_WINDOW_RE.match(name):     # a window such as L1-60 has no name
        return ""

    if kind in ("function", "method", "arrow_function"):
        return f"def {name}"
    if kind == "class":
        return f"class {name}"
    if kind == "section":
        return f"§ {name}"
    if kind == "block":
        return ""
    return f"{kind} {name}" if kind else name


def _build_tree(by_file: dict[str, list[Chunk]]) -> dict:
    """The folders as nested dicts: "folder/" -> a dict like this one, "file.py" -> its symbol labels."""
    root: dict = {}
    for file_path, chunks in sorted(by_file.items()):
        parts = file_path.replace("\\", "/").split("/")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})

        filename = parts[-1]
        symbols = []
        for chunk in chunks:
            label = _symbol_label(chunk)
            if label:
                symbols.append(label)
        node[filename] = symbols

    return root


def _render_tree(tree: dict, indent: int) -> list[str]:
    """The tree as indented lines, folders before files."""
    lines: list[str] = []
    prefix = "  " * indent

    folders = []
    files = []
    for name in sorted(tree):
        if name.endswith("/"):
            folders.append(name)
        else:
            files.append(name)

    for name in folders:
        lines.append(f"{prefix}{name}")
        lines.extend(_render_tree(tree[name], indent + 1))

    for name in files:
        lines.append(f"{prefix}{name}")
        for symbol in tree[name]:
            lines.append(f"{prefix}  {symbol}")

    return lines
