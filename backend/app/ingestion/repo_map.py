"""Build a compact repo map: file → top-level symbols.

The repo map is a text representation (~500–2000 tokens) of every file
in the repo and the symbols it defines.  It is injected into every LLM
call so the model always knows the full structure of the codebase, even
when retrieved chunks don't cover it.

Inspired by aider's repo-map approach.
"""

from __future__ import annotations

import logging
from collections import defaultdict

from ..domain import Chunk

logger = logging.getLogger("devmind.ingestion.repo_map")

_MAX_MAP_CHARS = 12_000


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
    for c in chunks:
        by_file[c.file_path].append(c)

    for file_chunks in by_file.values():
        file_chunks.sort(key=lambda c: c.start_line)

    tree = _build_tree(by_file)
    lines = _render_tree(tree, indent=0)

    text = "\n".join(lines)
    if len(text) > _MAX_MAP_CHARS:
        text = text[:_MAX_MAP_CHARS] + "\n… [repo map truncated]"

    logger.info("Repo map: %d files, %d symbols, %d chars",
                len(by_file), sum(len(v) for v in by_file.values()), len(text))
    return text


def _symbol_label(chunk: Chunk) -> str:
    """One-line label for a symbol: 'def foo' or 'class Bar'."""
    kind = chunk.kind
    name = chunk.symbol

    if not name or name.startswith("L"):
        return ""

    if kind in ("function", "method", "arrow_function", "generator_function"):
        return f"def {name}"
    if kind == "class":
        return f"class {name}"
    if kind == "section":
        return f"§ {name}"
    if kind == "block":
        return ""
    return f"{kind} {name}" if kind else name


def _build_tree(by_file: dict[str, list[Chunk]]) -> dict:
    """Build a nested dict representing the directory tree.

    Leaf nodes have a special '_symbols' key with the symbol labels.
    """
    root: dict = {}
    for file_path, chunks in sorted(by_file.items()):
        parts = file_path.replace("\\", "/").split("/")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})

        filename = parts[-1]
        symbols = []
        for c in chunks:
            label = _symbol_label(c)
            if label:
                symbols.append(label)
        node[filename] = {"_symbols": symbols}

    return root


def _render_tree(tree: dict, indent: int) -> list[str]:
    """Render the tree dict into indented lines."""
    lines: list[str] = []
    prefix = "  " * indent

    dirs = sorted(k for k in tree if k.endswith("/"))
    files = sorted(k for k in tree if not k.endswith("/"))

    for d in dirs:
        lines.append(f"{prefix}{d}")
        lines.extend(_render_tree(tree[d], indent + 1))

    for f in files:
        node = tree[f]
        if isinstance(node, dict) and "_symbols" in node:
            symbols = node["_symbols"]
            if symbols:
                lines.append(f"{prefix}{f}")
                for s in symbols:
                    lines.append(f"{prefix}  {s}")
            else:
                lines.append(f"{prefix}{f}")
        else:
            lines.append(f"{prefix}{f}")

    return lines
