"""Pinning: add chunks for named symbols, used constants and overview docs to the results."""

from __future__ import annotations

import logging
import re

from ..domain import RetrievedChunk, classify_chunk_type
from . import hybrid

logger = logging.getLogger("devmind.query")

# ─── Exact names: symbols the question names go first ────────────────────────
# Vector and keyword search can miss a chunk even when the question names it
# exactly (eval r06: "StateGraph.validate"). Names are taken from code-like
# tokens; a bare name that matches more than two definitions is skipped.
_NAMED_SYMBOL_RE = re.compile(
    r"`([^`\s]+)`"                                   # `inline code`
    r"|\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)\b"        # Class.method
    r"|\b([A-Za-z_]\w*)\(\)"                         # name()
    r"|\b([a-z0-9]+_[a-z0-9_]+)\b"                   # snake_case
    r"|\b([A-Z][a-z0-9]+[A-Z]\w*)\b"                 # CamelCase
    r"|\b([A-Z]\w+)\s+(?:class|object|type|enum|exception|error|decorator)\b"  # the Send class
    r"|\b([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b"              # CONSTANT_NAME
)
_FILE_EXT_RE = re.compile(r"\.(?:py|pyi|js|jsx|ts|tsx|go|rs|java|rb|md|json|toml|ya?ml|txt|cfg)$")
_NOT_NAMES = {
    "What", "Which", "When", "Where", "Why", "How", "Who", "The", "This", "That", "These",
    "Those", "There", "Then", "And", "But", "For", "Each", "Every", "Some", "Any", "Its",
}
_MAX_PINNED_NAMES = 3
_MAX_PINNED_CHUNKS = 4
_MAX_WINDOWS_PER_SYMBOL = 2


def named_symbols(question: str) -> list[str]:
    names: list[str] = []
    for m in _NAMED_SYMBOL_RE.finditer(question):
        name = next(g for g in m.groups() if g).strip("().,:;")
        if _FILE_EXT_RE.search(name) or "/" in name or len(name) < 3 or name in _NOT_NAMES:
            continue
        if name not in names:
            names.append(name)
    return names


def _symbol_base(record: dict) -> str:
    """Symbol without a window suffix: "StateGraph.compile:1177-1236" -> "StateGraph.compile"."""
    return (record.get("symbol") or "").split(":")[0]


def _definitions_for(name: str, others: list[str], usable: list[dict], include_peripheral: bool) -> list[dict]:
    """Records for `name`, or [] when it is unknown or too ambiguous."""
    found = [r for r in usable if _symbol_base(r) == name or _symbol_base(r).endswith("." + name)]
    if not found and "." in name:            # Command.PARENT -> Command
        return _definitions_for(name.rsplit(".", 1)[0], others, usable, include_peripheral)
    if not include_peripheral and any(not hybrid.is_peripheral(r["file_path"]) for r in found):
        found = [r for r in found if not hybrid.is_peripheral(r["file_path"])]
    exact = [r for r in found if _symbol_base(r) == name]
    found = exact or found
    definitions = {(r["file_path"], _symbol_base(r)) for r in found}
    if len(definitions) > 2:
        # "In create_react_agent, how does should_continue ..." -> the one inside it.
        inside = [r for r in found if any(o in _symbol_base(r) for o in others)]
        found = inside
        definitions = {(r["file_path"], _symbol_base(r)) for r in found}
    return found if found and len(definitions) <= 2 else []


def pin_named_symbols(repo_id: str, question: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    from ..services import symbol_lookup

    names = named_symbols(question)
    if not names:
        return chunks
    records = symbol_lookup._load_records(repo_id)
    include_tests = hybrid.mentions_tests(question)
    include_peripheral = hybrid.mentions_peripheral(question)
    usable = [
        r for r in records
        if r.get("start_line", 0) > 0
        and (include_tests or (r.get("chunk_type") or classify_chunk_type(r["file_path"], "")) != "test")
    ]

    pinned: list[RetrievedChunk] = []
    top = max((c.score for c in chunks), default=1.0)
    constants = _constant_definitions(records)
    for name in names[:_MAX_PINNED_NAMES]:
        if name in constants:   # a module constant: the chunk that assigns it
            for r in constants[name][:1]:
                if len(pinned) < _MAX_PINNED_CHUNKS:
                    pinned.append(RetrievedChunk.from_record(r, score=top + 0.01, source="symbol"))
            continue
        others = [n for n in names if n != name]
        groups: dict[tuple[str, str], list[dict]] = {}
        for r in _definitions_for(name, others, usable, include_peripheral):
            groups.setdefault((r["file_path"], _symbol_base(r)), []).append(r)
        for group in groups.values():
            # Windows of one long definition: in line order. Overloads (same
            # name, several whole definitions): the longest, i.e. the real one, first.
            windowed = any(":" in (r.get("symbol") or "") for r in group)
            group.sort(key=lambda r: r["start_line"] if windowed else r["start_line"] - r["end_line"])
            for r in group[:_MAX_WINDOWS_PER_SYMBOL]:
                if len(pinned) < _MAX_PINNED_CHUNKS:
                    pinned.append(RetrievedChunk.from_record(r, score=top + 0.01, source="symbol"))
    if not pinned:
        return chunks
    logger.debug("Exact-name lookup pinned %s", [c.symbol for c in pinned])
    pinned_ids = {c.id for c in pinned}
    return pinned + [c for c in chunks if c.id not in pinned_ids]


# ─── Constants used by the retrieved code ────────────────────────────────────
# Error messages, defaults and keys are often module constants used by a helper
# of the retrieved function (eval r20: _execute_tool_async -> _handle_tool_error
# -> TOOL_CALL_ERROR_TEMPLATE). The call graph records calls, not constants.
_CONSTANT_DEF_RE = re.compile(r"^([A-Z][A-Z0-9]*_[A-Z0-9_]+)\s*(?::[^=\n]+)?=", re.MULTILINE)
_CONSTANT_USE_RE = re.compile(r"\b([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b")
_CALL_NAME_RE = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_CONSTANT_SCAN_TOP = 5        # retrieved code chunks whose constants are followed
_MAX_CONSTANT_CHUNKS = 2      # constant definitions added
_MAX_HELPER_CHUNKS = 2        # same-file helpers added because they use a constant


def _constant_definitions(records: list[dict]) -> dict[str, list[dict]]:
    """CONSTANT_NAME -> module-level chunks that assign it."""
    defs: dict[str, list[dict]] = {}
    for r in records:
        if (r.get("symbol") or "").startswith("<module>"):
            for m in _CONSTANT_DEF_RE.finditer(r.get("code") or ""):
                defs.setdefault(m.group(1), []).append(r)
    return defs


def add_used_constants(repo_id: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Append the constant definitions the top chunks use, directly or through a same-file helper."""
    from ..services import symbol_lookup

    records = symbol_lookup._load_records(repo_id)
    defs = _constant_definitions(records)
    if not defs:
        return chunks
    have = {c.id for c in chunks}
    functions_by_file: dict[str, list[dict]] = {}
    for r in records:
        sym = r.get("symbol") or ""
        if r.get("start_line", 0) > 0 and not sym.startswith("<module>") and r.get("chunk_type", "code") == "code":
            functions_by_file.setdefault(r["file_path"], []).append(r)

    def definition(name: str, file_path: str) -> dict | None:
        candidates = defs.get(name) or []
        same_file = [r for r in candidates if r["file_path"] == file_path]
        if same_file:
            return same_file[0]
        return candidates[0] if len(candidates) == 1 else None

    def used(code: str) -> list[str]:
        assigned = {m.group(1) for m in _CONSTANT_DEF_RE.finditer(code)}
        return [n for n in dict.fromkeys(_CONSTANT_USE_RE.findall(code)) if n not in assigned]

    floor = min((c.score for c in chunks), default=0.0)
    added: list[RetrievedChunk] = []
    constants = helpers = 0

    def add(record: dict) -> None:
        added.append(RetrievedChunk.from_record(record, score=floor - 0.01, source="constant"))
        have.add(record["id"])

    for c in [c for c in chunks if c.chunk_type == "code"][:_CONSTANT_SCAN_TOP]:
        for name in used(c.code):
            r = definition(name, c.file_path)
            if r and r["id"] not in have and constants < _MAX_CONSTANT_CHUNKS:
                add(r)
                constants += 1
        own = (c.symbol or "").split(":", 1)[0].rsplit(".", 1)[-1]
        called = {n for n in _CALL_NAME_RE.findall(c.code) if n != own}
        for helper in functions_by_file.get(c.file_path, []):
            if helpers >= _MAX_HELPER_CHUNKS or constants >= _MAX_CONSTANT_CHUNKS:
                break
            name = (helper.get("symbol") or "").split(":", 1)[0].rsplit(".", 1)[-1]
            if name not in called or helper["id"] in have:
                continue
            found = [d for n in used(helper.get("code") or "")
                     if (d := definition(n, c.file_path)) and d["id"] not in have]
            if found:
                add(helper)
                helpers += 1
                add(found[0])
                constants += 1
    if added:
        logger.debug("Added %d constant/helper chunk(s): %s", len(added), [a.symbol for a in added])
    return chunks + added


_OVERVIEW_README_SECTIONS = 2


def pin_overview_docs(repo_id: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Overview questions: the root README's first sections go first.

    The reranker is trained on passages, not on "what is this repo" vs. code, and
    eval r21 got unrelated code instead of the README.
    """
    from ..services import symbol_lookup

    records = symbol_lookup._load_records(repo_id)
    readme = sorted(
        (r for r in records if r["file_path"].lower() in ("readme.md", "readme.rst", "readme.txt", "readme")),
        key=lambda r: r.get("start_line", 0),
    )[:_OVERVIEW_README_SECTIONS]
    top = max((c.score for c in chunks), default=1.0)
    pinned = [RetrievedChunk.from_record(r, score=top + 0.01, source="overview") for r in readme]
    pinned_ids = {c.id for c in pinned}
    return pinned + [c for c in chunks if c.id not in pinned_ids]
