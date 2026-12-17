"""Exact and fuzzy symbol lookup (Phase 2).

Why is this needed alongside RAG retrieval?

  RAG (embedding similarity) is probabilistic and best for fuzzy questions.
  When a user or agent asks "show me the validate_token function" they want
  an EXACT match, not the top-5 most semantically similar chunks.  Searching
  by symbol name directly is orders of magnitude more precise for that use case.

Match priority (tried in order, returns on first hit):
  1. Exact          symbol == query  (case-sensitive)
  2. Case-insensitive  lower(symbol) == lower(query)
  3. Prefix         symbol.startswith(query)  (find all overloads / variants)
  4. Substring      query in symbol  (partial name match)
  5. BM25 fallback  sparse retrieval over symbol names only

The BM25 fallback is especially useful for camelCase/snake_case mismatches
because the tokeniser already splits on case boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..domain import RetrievedChunk
from ..retrieval import chunk_store


@dataclass
class SymbolMatch:
    chunk: RetrievedChunk
    match_type: str   # exact | case_insensitive | prefix | substring | bm25


def lookup(
    repo_id: str,
    query: str,
    k: int = 10,
) -> list[SymbolMatch]:
    """
    Search for symbols matching ``query`` in ``repo_id``.

    Returns up to ``k`` matches ordered by match quality
    (exact > case_insensitive > prefix > substring > bm25).
    """
    query = query.strip()
    if not query:
        return []

    records = _load_records(repo_id)
    if not records:
        return []

    q_lower = query.lower()

    exact:        list[dict] = []
    member:       list[dict] = []
    case_i:       list[dict] = []
    prefix:       list[dict] = []
    substring:    list[dict] = []

    for rec in records:
        sym: str = rec.get("symbol", "")
        if not sym or sym in ("<anonymous>", ""):
            continue
        sym_lower = sym.lower()
        base = sym.split(":", 1)[0]          # drop window suffix "compile:1177-1236"

        if sym == query or base == query:
            exact.append(rec)
        elif base.rsplit(".", 1)[-1] == query:   # "compile" -> "StateGraph.compile"
            member.append(rec)
        elif sym_lower == q_lower:
            case_i.append(rec)
        elif sym_lower.startswith(q_lower):
            prefix.append(rec)
        elif q_lower in sym_lower:
            substring.append(rec)

    results: list[SymbolMatch] = []

    from ..retrieval.hybrid import is_peripheral

    def side(r: dict) -> bool:
        return r.get("chunk_type") == "test" or is_peripheral(r.get("file_path", ""))

    def _add(recs: list[dict], mtype: str) -> None:
        # Within a tier: implementation before tests and peripheral copies
        # (SDK, examples), class headers first, @overload stubs last.
        recs = sorted(recs, key=lambda r: (r.get("chunk_type") == "test", is_peripheral(r.get("file_path", "")),
                                           r.get("kind") != "class",
                                           (r.get("code") or "").lstrip().startswith("@overload")))
        for rec in recs:
            if len(results) >= k:
                return
            results.append(SymbolMatch(chunk=RetrievedChunk.from_record(rec, score=1.0, source="symbol"), match_type=mtype))

    # Exact names in tests / examples come after members in the main package:
    # "should_continue" means create_react_agent.should_continue, not the
    # nine copies in libs/cli examples (agent run 6).
    _add([r for r in exact if not side(r)],  "exact")
    _add([r for r in member if not side(r)], "member")
    _add([r for r in exact if side(r)],      "exact")
    _add([r for r in member if side(r)],     "member")
    _add(case_i,    "case_insensitive")
    _add(prefix,    "prefix")
    _add(substring, "substring")

    # BM25 fallback if we still have room
    if len(results) < k:
        remaining = k - len(results)
        seen_ids = {m.chunk.id for m in results}
        bm25_hits = chunk_store.bm25(repo_id, query, remaining * 3)  # over-fetch then filter
        for hit in bm25_hits:
            if len(results) >= k:
                break
            if hit.id not in seen_ids:
                results.append(SymbolMatch(chunk=hit, match_type="bm25"))

    return results[:k]


def _load_records(repo_id: str) -> list[dict]:
    return chunk_store.load_records(repo_id)


