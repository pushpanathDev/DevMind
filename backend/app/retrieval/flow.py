"""Flow expansion: follow a named start symbol into the files it flows into."""

from __future__ import annotations

import logging
import re

from ..domain import RetrievedChunk
from . import chunk_store, embedder

logger = logging.getLogger("devmind.query")

# ─── Flow expansion: follow a named starting symbol into other files ─────────
# "Starting from StateGraph.compile() in .../state.py, trace the flow" retrieves
# state.py, but the answer lives in files that do not mention compile: what it
# calls, and the base classes of what it builds (compile -> CompiledStateGraph
# -> Pregel in pregel/main.py). The call graph has no edge for that last hop.

_FLOW_EXPANSION_MAX_FILES = 5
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
                target = files if _is_file_token(token) else symbols
                if not (target is symbols and not re.search(r"[A-Z_.]", token)) and token not in target:
                    target.append(token)   # plain lowercase words are not symbols
    return symbols, files


def _base_class_files(symbol: str, start_files: set[str], records: list[dict]) -> list[tuple[str, str]]:
    """(file, base class) for base classes of classes the symbol's code instantiates."""
    by_class = {r["symbol"]: r for r in records if r.get("kind") == "class"}
    code = "\n".join(
        r.get("code", "") for r in records
        if r.get("symbol", "").split(":", 1)[0] == symbol
        and (not start_files or any(r.get("file_path", "").endswith(f) for f in start_files))
    )
    found: list[tuple[str, str]] = []
    for cls in dict.fromkeys(_INSTANTIATION_RE.findall(code)):
        header = by_class.get(cls)
        bases = _CLASS_BASES_RE.search(header.get("code", "")) if header else None
        if not bases:
            continue
        for base in re.split(r",(?![^\[]*\])", bases.group(1)):
            base_name = base.strip().split("[", 1)[0].split(".")[-1]
            base_rec = by_class.get(base_name)
            if base_rec and base_name not in ("Generic", "object", "Protocol"):
                found.append((base_rec["file_path"], base_name))
    return found


def expand_flow_start(
    repo_id: str, question: str, chunks: list[RetrievedChunk],
) -> list[RetrievedChunk]:
    """Add the best code chunk from up to 5 files the named start symbol flows into."""
    import builtins

    from ..services import graph_service
    from ..services.symbol_lookup import _load_records

    symbols, files = flow_start_targets(question)
    if not symbols:
        return chunks
    start_files = set(files)
    # A file seen only through a low-ranked stitched chunk still needs its best code chunk for this question.
    have = {c.file_path for c in chunks if c.chunk_type == "code" and "stitched" not in c.sources}
    candidates: list[tuple[str, str, str]] = []   # (file, symbol, reason)

    records = _load_records(repo_id)
    # Base classes first: that is where the behaviour of what the symbol builds lives.
    for symbol in symbols:
        for path, base in _base_class_files(symbol, start_files, records):
            candidates.append((path, symbol, f"base class {base}"))
    for symbol in symbols:
        counts: dict[str, int] = {}
        for edge in graph_service.callees(repo_id, symbol):
            callee, path = edge.get("callee_sym") or "", edge.get("callee_file")
            if not path or hasattr(builtins, callee):   # unresolved or a builtin (list, len, ...)
                continue
            if start_files and any(path.endswith(f) for f in start_files):
                continue
            counts[path] = counts.get(path, 0) + 1
        for path, _ in sorted(counts.items(), key=lambda kv: -kv[1]):
            candidates.append((path, symbol, "callee"))

    added: list[RetrievedChunk] = []
    query_vec = None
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

    # Rank the added files right after the best code chunk already retrieved
    code_scores = [c.score for c in chunks if c.chunk_type == "code"]
    anchor = max(code_scores or [c.score for c in chunks] or [1.0])
    for i, chunk in enumerate(added, start=1):
        chunk.score = anchor - 1e-3 * i

    # The named start symbol itself goes first: its first window (signature,
    # docstring) and last window (the return, where control is handed on).
    picks: list[dict] = []
    for symbol in symbols:
        recs = sorted(
            (r for r in records
             if r.get("symbol", "").split(":", 1)[0] == symbol and r.get("id")
             and (not start_files or any(r.get("file_path", "").endswith(f) for f in start_files))),
            key=lambda r: (r.get("file_path", ""), r.get("start_line", 0)),
        )
        picks += recs[:1] + (recs[-1:] if len(recs) > 1 else [])
    by_id = {c.id: c for c in chunks}
    start_chunks: list[RetrievedChunk] = []
    for j, rec in enumerate(picks):
        score = anchor + 1e-3 * (len(picks) - j)
        if rec["id"] in by_id:
            by_id[rec["id"]].score = score
        else:
            start_chunks.append(RetrievedChunk.from_record(rec, score=score, source="flowstart"))
    if picks:
        logger.debug("Flow start symbol chunks ranked first: %s",
                     [f"{r['file_path']}:{r.get('start_line')}" for r in picks])
    return start_chunks + chunks + added
