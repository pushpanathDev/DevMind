"""Flow expansion: follow a named start symbol into the files it flows into."""

from __future__ import annotations

import builtins
import logging
import re

from ..domain import RetrievedChunk, symbol_base
from ..services import graph_service, symbol_lookup
from . import chunk_store, embedder

logger = logging.getLogger("devmind.query")

# ─── Flow expansion: follow a named starting symbol into other files ─────────
# "Starting from StateGraph.compile() in .../state.py, trace the flow" retrieves
# state.py, but the answer lives in files that do not mention compile: what it
# calls, and the base classes of what it builds (compile -> CompiledStateGraph
# -> Pregel in pregel/main.py). The call graph has no edge for that last hop.

_FLOW_EXPANSION_MAX_FILES = 5
_SCORE_STEP = 1e-3   # only keeps the added chunks in order, just above or below the best score
_CODE_EXTENSIONS = ("py", "js", "jsx", "ts", "tsx", "go", "rs", "java", "rb", "kt", "cs", "cpp", "c", "h", "php")
_NAME = r"`?([\w./-]+)(?:\(\))?`?"   # trailing "." / "," is stripped later
_FLOW_TARGET_RES = (
    re.compile(r"`([^`]+)`"),
    re.compile(rf"\bstarting\s+(?:from|at|with)\s+{_NAME}(?=[\s,.;:]|$)", re.IGNORECASE),
    re.compile(rf"\bfrom\s+{_NAME}\s+in\s+(?:the\s+)?(?:file\s+)?{_NAME}(?=[\s,.;:]|$)", re.IGNORECASE),
    re.compile(rf"\bin\s+(?:the\s+)?(?:file\s+)?{_NAME}(?=[\s,.;:]|$)", re.IGNORECASE),
)
_INSTANTIATION_RE = re.compile(r"\b([A-Z]\w+)\s*[\[(]")
_CLASS_BASES_RE = re.compile(r"class\s+\w+\s*\((.*?)\)\s*:", re.DOTALL)


def _is_file_token(token: str) -> bool:
    return "/" in token or token.rsplit(".", 1)[-1].lower() in _CODE_EXTENSIONS


def flow_start_targets(question: str) -> tuple[list[str], list[str]]:
    """Symbols and files a flow question names as its starting point."""
    symbols: list[str] = []
    files: list[str] = []
    for pattern in _FLOW_TARGET_RES:
        for match in pattern.finditer(question):
            for token in match.groups():
                token = (token or "").strip().rstrip(".,;:").removesuffix("()")
                if not token or not re.match(r"^[\w./-]+$", token):
                    continue
                if _is_file_token(token):
                    if token not in files:
                        files.append(token)
                elif re.search(r"[A-Z_.]", token) and token not in symbols:   # a plain lowercase word is no symbol
                    symbols.append(token)
    return symbols, files


def _defines_start(record: dict, symbol: str, start_files: set[str]) -> bool:
    """True when the record is a window of `symbol`, in a start file if the question names one."""
    if symbol_base(record.get("symbol", "")) != symbol:
        return False
    path = record.get("file_path", "")
    return not start_files or any(path.endswith(f) for f in start_files)


def _base_class_files(symbol: str, start_files: set[str], records: list[dict]) -> list[tuple[str, str]]:
    """(file, base class) for base classes of classes the symbol's code instantiates."""
    by_class: dict[str, dict] = {}
    code_parts: list[str] = []
    for record in records:
        if record.get("kind") == "class":
            by_class[record["symbol"]] = record
        if _defines_start(record, symbol, start_files):
            code_parts.append(record.get("code", ""))
    code = "\n".join(code_parts)
    found: list[tuple[str, str]] = []
    for class_name in dict.fromkeys(_INSTANTIATION_RE.findall(code)):   # each name once, in order
        header = by_class.get(class_name)
        bases = _CLASS_BASES_RE.search(header.get("code", "")) if header else None
        if not bases:
            continue
        for base in re.split(r",(?![^\[]*\])", bases.group(1)):
            base_name = base.strip().split("[", 1)[0].split(".")[-1]
            base_record = by_class.get(base_name)
            if base_record and base_name not in ("Generic", "object", "Protocol"):
                found.append((base_record["file_path"], base_name))
    return found


def _flow_candidates(
    repo_id: str, symbols: list[str], start_files: set[str], records: list[dict],
) -> list[tuple[str, str, str]]:
    """(file, symbol, reason) for the files the start symbols flow into, best first."""
    candidates: list[tuple[str, str, str]] = []
    # Base classes first: that is where the behaviour of what the symbol builds lives.
    for symbol in symbols:
        for path, base in _base_class_files(symbol, start_files, records):
            candidates.append((path, symbol, f"base class {base}"))
    for symbol in symbols:
        counts: dict[str, int] = {}   # file -> number of calls into it
        for edge in graph_service.callees(repo_id, symbol):
            callee = edge.get("callee_sym") or ""
            path = edge.get("callee_file")
            if not path or hasattr(builtins, callee):   # unresolved or a builtin (list, len, ...)
                continue
            if any(path.endswith(f) for f in start_files):
                continue
            counts[path] = counts.get(path, 0) + 1
        for path, _ in sorted(counts.items(), key=lambda item: -item[1]):
            candidates.append((path, symbol, "callee"))
    return candidates


def _best_chunks(
    repo_id: str, question: str, candidates: list[tuple[str, str, str]], chunks: list[RetrievedChunk],
) -> list[RetrievedChunk]:
    """The best code chunk of each candidate file that `chunks` does not cover yet."""
    # A file seen only through a low-ranked stitched chunk still needs its best code chunk.
    have: set[str] = set()
    for chunk in chunks:
        if chunk.chunk_type == "code" and "stitched" not in chunk.sources:
            have.add(chunk.file_path)

    added: list[RetrievedChunk] = []
    query_vec = None   # embedded only when a file has to be searched
    for path, symbol, reason in candidates:
        if len(added) >= _FLOW_EXPANSION_MAX_FILES:
            break
        if path in have:
            continue
        if query_vec is None:
            query_vec = embedder.embed_query(question)
        try:
            best = chunk_store.dense_in_file(repo_id, query_vec, path, k=1)
        except Exception as exc:   # noqa: BLE001 — expansion is optional
            logger.warning("Call graph expansion: could not read %s: %s", path, exc)
            continue
        if not best:
            continue
        chunk = best[0]
        chunk.sources = ["callgraph"]
        added.append(chunk)
        have.add(path)
        logger.debug("Call graph expansion added %s for symbol %s (%s)", path, symbol, reason)
    return added


def _rank_start_symbols(
    symbols: list[str], start_files: set[str], records: list[dict],
    chunks: list[RetrievedChunk], anchor: float,
) -> list[RetrievedChunk]:
    """Score the start symbols' own chunks above `anchor`; return those not in `chunks`.

    Each symbol gets its first window (signature, docstring) and its last one
    (the return, where control is handed on).
    """
    picks: list[dict] = []
    for symbol in symbols:
        windows: list[dict] = []
        for record in records:
            if record.get("id") and _defines_start(record, symbol, start_files):
                windows.append(record)
        windows.sort(key=lambda record: (record.get("file_path", ""), record.get("start_line", 0)))
        if windows:
            picks.append(windows[0])
        if len(windows) > 1:
            picks.append(windows[-1])

    by_id: dict[str, RetrievedChunk] = {}
    for chunk in chunks:
        by_id[chunk.id] = chunk
    start_chunks: list[RetrievedChunk] = []
    labels: list[str] = []
    for i, record in enumerate(picks):
        score = anchor + _SCORE_STEP * (len(picks) - i)
        if record["id"] in by_id:
            by_id[record["id"]].score = score
        else:
            start_chunks.append(RetrievedChunk.from_record(record, score=score, source="flowstart"))
        labels.append(f"{record['file_path']}:{record.get('start_line')}")
    if labels:
        logger.debug("Flow start symbol chunks ranked first: %s", labels)
    return start_chunks


def expand_flow_start(
    repo_id: str, question: str, chunks: list[RetrievedChunk],
) -> list[RetrievedChunk]:
    """Add the best code chunk from up to 5 files the named start symbol flows into."""
    symbols, files = flow_start_targets(question)
    if not symbols:
        return chunks
    start_files = set(files)
    records = symbol_lookup._load_records(repo_id)
    candidates = _flow_candidates(repo_id, symbols, start_files, records)
    added = _best_chunks(repo_id, question, candidates, chunks)

    # Rank the added files right after the best code chunk already retrieved.
    all_scores: list[float] = []
    code_scores: list[float] = []
    for chunk in chunks:
        all_scores.append(chunk.score)
        if chunk.chunk_type == "code":
            code_scores.append(chunk.score)
    anchor = max(code_scores or all_scores or [1.0])
    for i, chunk in enumerate(added, start=1):
        chunk.score = anchor - _SCORE_STEP * i

    start_chunks = _rank_start_symbols(symbols, start_files, records, chunks, anchor)
    return start_chunks + chunks + added
