"""Add the code that the found chunks call in other files.

A chunk often calls a function in another file. Add that function's chunk, at
most 3, only direct calls, only from files that are not in the result yet. The
added chunks have the source "stitched".
"""

from __future__ import annotations

import logging
import re

from sqlalchemy import or_

from ..domain import RetrievedChunk, bare_name, symbol_base
from ..services import symbol_lookup

logger = logging.getLogger("devmind.retrieval.stitcher")

_MAX_STITCHED = 3   # at most this many extra chunks per question


def stitch_context(
    chunks: list[RetrievedChunk],
    repo_id: str,
    max_stitched: int = _MAX_STITCHED,
) -> list[RetrievedChunk]:
    """Augment the retrieved chunk list with callee chunks from other files.

    Returns the original list + stitched chunks appended at the end.
    If the call graph is unavailable or empty, returns the original list unchanged.
    """
    if not chunks:
        return chunks

    already_retrieved_ids: set[str] = set()
    already_retrieved_files: set[str] = set()
    for chunk in chunks:
        already_retrieved_ids.add(chunk.id)
        already_retrieved_files.add(chunk.file_path)

    callee_symbols = _collect_cross_file_callees(chunks, repo_id)
    if not callee_symbols:
        return chunks

    min_primary_score = min(chunk.score for chunk in chunks)
    stitched_score = min_primary_score - max(abs(min_primary_score) * 0.5, 1e-6)

    stitched: list[RetrievedChunk] = []
    for callee_sym, callee_file in callee_symbols:
        if len(stitched) >= max_stitched:
            break
        if callee_file in already_retrieved_files:
            continue   # already have context from this file

        chunk = _fetch_callee_chunk(callee_sym, callee_file, repo_id)
        if chunk and chunk.id not in already_retrieved_ids:
            # Keep supporting chunks out of the primary graph-result tier and
            # rank them below every directly retrieved chunk.
            chunk.sources = ["stitched"]
            chunk.score = stitched_score
            stitched.append(chunk)
            already_retrieved_ids.add(chunk.id)
            already_retrieved_files.add(callee_file)
            logger.debug("Stitched %s from %s into context", callee_sym, callee_file)

    if stitched:
        logger.info(
            "Context stitching added %d callee chunks for repo %s",
            len(stitched), repo_id,
        )

    return chunks + stitched


def _collect_cross_file_callees(
    chunks: list[RetrievedChunk],
    repo_id: str,
) -> list[tuple[str, str]]:
    """(callee_sym, callee_file) of the calls the chunks make into other files, best-ranked chunk first."""
    from ..db import CallEdge, SessionLocal     # imported here: tests replace SessionLocal in app.db

    # Call edges store bare scope names ("compile") while chunks are named
    # Class.method ("StateGraph.compile[:a-b]"); look up both forms.

    # (file, symbol) of each retrieved chunk -> its rank. Only calls made by the
    # retrieved functions count: taking every edge of a retrieved file let any
    # other function in it fill the slots (eval r15: coerce_timeout_policy).
    rank_by_caller: dict[tuple[str, str], int] = {}
    rank_by_file: dict[str, int] = {}
    for rank, chunk in enumerate(chunks):
        rank_by_file.setdefault(chunk.file_path, rank)
        if chunk.symbol:
            rank_by_caller.setdefault((chunk.file_path, symbol_base(chunk.symbol)), rank)
            rank_by_caller.setdefault((chunk.file_path, bare_name(chunk.symbol)), rank)
    caller_syms: list[str] = []
    for _, symbol in rank_by_caller:
        if symbol not in caller_syms:
            caller_syms.append(symbol)
    caller_files = list(rank_by_file)
    results: list[tuple[str, str]] = []

    try:
        with SessionLocal() as session:
            edges = (
                session.query(CallEdge)
                .filter(
                    CallEdge.repo_id == repo_id,
                    or_(
                        CallEdge.caller_sym.in_(caller_syms),
                        CallEdge.caller_file.in_(caller_files),
                    ),
                    CallEdge.callee_file.isnot(None),
                )
                # A fixed order, so the same question always gets the same extra chunks.
                .order_by(CallEdge.caller_file, CallEdge.line, CallEdge.callee_sym)
                .all()
            )
        from_functions: list[tuple[int, CallEdge]] = []   # (rank of the calling chunk, edge)
        from_files: list[tuple[int, CallEdge]] = []       # YAML $ref and JS imports: no function calls them
        for edge in edges:
            if edge.callee_file == edge.caller_file:
                continue
            rank = rank_by_caller.get((edge.caller_file, edge.caller_sym))
            if rank is not None:
                from_functions.append((rank, edge))
            elif edge.caller_sym.startswith("file:") and edge.caller_file in rank_by_file:
                from_files.append((rank_by_file[edge.caller_file], edge))
        from_functions.sort(key=lambda pair: pair[0])
        from_files.sort(key=lambda pair: pair[0])

        seen: set[str] = set()
        for _, edge in from_functions + from_files:
            if edge.callee_sym not in seen:
                results.append((edge.callee_sym, edge.callee_file))
                seen.add(edge.callee_sym)
    except Exception as exc:
        logger.warning("Call graph lookup for stitching failed for repo %s: %s", repo_id, exc)

    return results


def _fetch_callee_chunk(
    symbol: str,
    file_path: str,
    repo_id: str,
) -> RetrievedChunk | None:
    """The chunk that defines `symbol` in `file_path`, from the cached chunk records.

    Order: a chunk named symbol / Class.symbol; else a code chunk in the file whose
    text defines it (a method inside a class chunk, e.g. BranchSpec.from_path).
    """
    try:
        in_file: list[dict] = []
        for record in symbol_lookup._load_records(repo_id):
            if record.get("file_path") == file_path and record.get("start_line", 0) > 0:
                in_file.append(record)
        bare = symbol.rsplit(".", 1)[-1]     # not bare_name: a $ref is a path and may hold a colon

        def order(record: dict) -> tuple[bool, int]:
            """By line, but @overload stubs last: they stand before the real definition (Pregel.stream)."""
            is_stub = (record.get("code") or "").lstrip().startswith("@overload")
            return is_stub, record["start_line"]

        def length(record: dict) -> int:
            return record["end_line"] - record["start_line"]

        named: list[dict] = []
        for record in in_file:
            name = symbol_base(record["symbol"])
            if name == symbol or name == bare or name.endswith("." + bare):
                named.append(record)
        if named:
            return RetrievedChunk.from_record(min(named, key=order))
        definition = re.compile(rf"\b(?:def|class|function)\s+{re.escape(bare)}\b")
        defining: list[dict] = []
        for record in in_file:
            if definition.search(record.get("code") or ""):
                defining.append(record)
        if defining:
            return RetrievedChunk.from_record(min(defining, key=length))
    except Exception as exc:
        logger.warning("Callee chunk fetch failed for %s in repo %s: %s", symbol, repo_id, exc)

    return None
