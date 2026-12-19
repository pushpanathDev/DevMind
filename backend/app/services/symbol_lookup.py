"""Exact and fuzzy symbol lookup.

Match priority (first hit wins, in this order):
  1. Exact             symbol == query, window suffix ignored
  2. Member            "compile" -> "StateGraph.compile"
  3. Case-insensitive  lower(symbol) == lower(query)
  4. Prefix            symbol starts with the query
  5. Substring         query is inside the symbol
  6. BM25 fallback     sparse search over the chunks

Embedding search is fuzzy; a question that names "validate_token" wants that
exact definition, not the five most similar chunks. Direct lookup by name is
far more precise for that case.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..domain import RetrievedChunk
from ..retrieval import chunk_store
from ..retrieval.hybrid import is_peripheral


@dataclass
class SymbolMatch:
    chunk: RetrievedChunk
    match_type: str   # exact | member | case_insensitive | prefix | substring | bm25


def _is_side_record(rec: dict) -> bool:
    """Test files and SDK / example copies."""
    return rec.get("chunk_type") == "test" or is_peripheral(rec.get("file_path", ""))


def _sort_within_tier(recs: list[dict]) -> list[dict]:
    """Implementation before tests and peripheral copies, class headers first, @overload stubs last."""
    def order(r: dict) -> tuple:
        return (
            r.get("chunk_type") == "test",
            is_peripheral(r.get("file_path", "")),
            r.get("kind") != "class",
            (r.get("code") or "").lstrip().startswith("@overload"),
        )

    return sorted(recs, key=order)


def _split_by_side(recs: list[dict]) -> tuple[list[dict], list[dict]]:
    main = []
    side = []
    for r in recs:
        if _is_side_record(r):
            side.append(r)
        else:
            main.append(r)
    return main, side


def lookup(repo_id: str, query: str, k: int = 10) -> list[SymbolMatch]:
    """Symbols matching ``query``, best match type first, at most ``k``."""
    query = query.strip()
    if not query:
        return []
    records = _load_records(repo_id)
    if not records:
        return []

    # Collect the records into tiers.
    q_lower = query.lower()
    exact = []
    member = []
    case_i = []
    prefix = []
    substring = []
    for rec in records:
        sym = rec.get("symbol", "")
        if not sym or sym == "<anonymous>":
            continue
        sym_lower = sym.lower()
        base = sym.split(":", 1)[0]          # drop window suffix "compile:1177-1236"
        if sym == query or base == query:
            exact.append(rec)
        elif base.rsplit(".", 1)[-1] == query:
            member.append(rec)
        elif sym_lower == q_lower:
            case_i.append(rec)
        elif sym_lower.startswith(q_lower):
            prefix.append(rec)
        elif q_lower in sym_lower:
            substring.append(rec)

    # Exact names in tests / examples come after members in the main package:
    # "should_continue" means create_react_agent.should_continue, not the
    # nine copies in libs/cli examples.
    exact_main, exact_side = _split_by_side(exact)
    member_main, member_side = _split_by_side(member)
    tiers = [
        (exact_main, "exact"),
        (member_main, "member"),
        (exact_side, "exact"),
        (member_side, "member"),
        (case_i, "case_insensitive"),
        (prefix, "prefix"),
        (substring, "substring"),
    ]
    results: list[SymbolMatch] = []
    for recs, match_type in tiers:
        for rec in _sort_within_tier(recs):
            if len(results) >= k:
                return results
            chunk = RetrievedChunk.from_record(rec, score=1.0, source="symbol")
            results.append(SymbolMatch(chunk=chunk, match_type=match_type))

    # BM25 fallback when there is still room.
    if len(results) < k:
        seen_ids = set()
        for m in results:
            seen_ids.add(m.chunk.id)
        for hit in chunk_store.bm25(repo_id, query, (k - len(results)) * 3):  # over-fetch, then skip seen
            if len(results) >= k:
                break
            if hit.id not in seen_ids:
                results.append(SymbolMatch(chunk=hit, match_type="bm25"))
    return results


def _load_records(repo_id: str) -> list[dict]:
    return chunk_store.load_records(repo_id)
