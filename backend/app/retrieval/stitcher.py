"""P2.2 — Multi-file context stitching.

Problem
───────
A retrieved chunk often contains a function *call* to code in another file.
The LLM sees the caller but not the callee — so it can describe what is called
but not *how* it works.  This is especially common for:

  - Algorithm entry points that delegate to helpers in utility modules
  - ORM model methods called from views
  - Service layer functions called from API handlers

Solution
────────
After the primary retrieval round, we inspect the call graph for every
retrieved symbol.  If a callee lives in a *different file*, we fetch its
chunk from the repo's chunk records in Postgres and add it to the context — provided we still have
room in the LLM context window and haven't already retrieved it.

This is intentionally conservative:
  - Maximum `max_stitched` extra chunks added (default 3)
  - Only direct callees (depth-1) — no recursive expansion
  - Only if the callee's file is different from the caller's file
  - Only if the callee's chunk is not already in the retrieved set
  - The stitched chunks are labelled `sources=["stitched"]` for provenance

Result: when the user asks "how does checkoutCart work?", the answer includes
both the `checkoutCart` view function *and* the `calculate_total()` model
method it calls — even if the latter was not in the top-10 retrieval results.
"""

from __future__ import annotations

import logging
import re

from sqlalchemy import or_

from ..domain import RetrievedChunk

logger = logging.getLogger("devmind.retrieval.stitcher")

_MAX_STITCHED = 3   # cap on extra chunks added per query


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
    for c in chunks:
        already_retrieved_ids.add(c.id)
        already_retrieved_files.add(c.file_path)

    callee_symbols = _collect_cross_file_callees(chunks, repo_id)
    if not callee_symbols:
        return chunks

    min_primary_score = min(chunk.score for chunk in chunks)
    stitched_score = min_primary_score - max(abs(min_primary_score) * 0.5, 1e-6)

    stitched: list[RetrievedChunk] = []
    for callee_sym, callee_file, edge_type in callee_symbols:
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
            chunk.rrf_score = None
            chunk.reranker_score = None
            stitched.append(chunk)
            already_retrieved_ids.add(chunk.id)
            already_retrieved_files.add(callee_file)
            logger.debug(
                "Stitched %s target %s from %s into context", edge_type, callee_sym, callee_file
            )

    if stitched:
        logger.info(
            "Context stitching added %d callee chunks for repo %s",
            len(stitched), repo_id,
        )

    return chunks + stitched


def _collect_cross_file_callees(
    chunks: list[RetrievedChunk],
    repo_id: str,
) -> list[tuple[str, str, str]]:
    """Return [(callee_sym, callee_file, edge_type)] for cross-file targets.

    Queries the call_edges table for every symbol in the retrieved set.
    """
    from ..db import CallEdge, SessionLocal

    # Call edges store bare scope names ("compile") while chunks are named
    # Class.method ("StateGraph.compile[:a-b]"); look up both forms.
    def _bare(symbol: str) -> str:
        return symbol.split(":", 1)[0].rsplit(".", 1)[-1]

    # (file, symbol) of each retrieved chunk -> its rank. Only calls made by the
    # retrieved functions count: taking every edge of a retrieved file let any
    # other function in it fill the slots (eval r15: coerce_timeout_policy).
    rank_by_caller: dict[tuple[str, str], int] = {}
    rank_by_file: dict[str, int] = {}
    for rank, c in enumerate(chunks):
        rank_by_file.setdefault(c.file_path, rank)
        if c.symbol:
            rank_by_caller.setdefault((c.file_path, c.symbol.split(":", 1)[0]), rank)
            rank_by_caller.setdefault((c.file_path, _bare(c.symbol)), rank)
    caller_syms: list[str] = []
    for _, sym in rank_by_caller:
        if sym not in caller_syms:
            caller_syms.append(sym)
    caller_files = list(rank_by_file)
    if not caller_syms and not caller_files:
        return []
    results: list[tuple[str, str, str]] = []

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
                .all()
            )
        ranked: list[tuple[tuple[int, int], CallEdge]] = []
        for edge in edges:
            if not edge.callee_file or edge.callee_file == edge.caller_file:
                continue
            rank = rank_by_caller.get((edge.caller_file, edge.caller_sym))
            if rank is not None:
                ranked.append(((0, rank), edge))
            elif (edge.caller_sym or "").startswith("file:") and edge.caller_file in rank_by_file:
                # File-level references (YAML $ref, JS imports) have no function caller.
                ranked.append(((1, rank_by_file[edge.caller_file]), edge))
        seen: set[str] = set()
        for _, edge in sorted(ranked, key=lambda t: t[0]):
            if edge.callee_sym not in seen:
                results.append((edge.callee_sym, edge.callee_file, edge.edge_type))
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
    from ..services.symbol_lookup import _load_records

    try:
        in_file: list[dict] = []
        for r in _load_records(repo_id):
            if r.get("file_path") == file_path and r.get("start_line", 0) > 0:
                in_file.append(r)
        bare = symbol.rsplit(".", 1)[-1]

        def base(r: dict) -> str:
            return (r.get("symbol") or "").split(":", 1)[0]

        named: list[dict] = []
        for r in in_file:
            name = base(r)
            if name == symbol or name == bare or name.endswith("." + bare):
                named.append(r)
        if named:
            # The real definition, not an @overload stub before it (Pregel.stream).
            return RetrievedChunk.from_record(min(named, key=lambda r: (
                (r.get("code") or "").lstrip().startswith("@overload"), r["start_line"])))
        definition = re.compile(rf"\b(?:def|class|function)\s+{re.escape(bare)}\b")
        defining: list[dict] = []
        for r in in_file:
            if definition.search(r.get("code") or ""):
                defining.append(r)
        if defining:
            return RetrievedChunk.from_record(min(defining, key=lambda r: r["end_line"] - r["start_line"]))
    except Exception as exc:
        logger.warning("Callee chunk fetch failed for %s in repo %s: %s", symbol, repo_id, exc)

    return None
