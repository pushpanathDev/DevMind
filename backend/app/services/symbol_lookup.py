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

from ..domain import RetrievedChunk, bare_name, symbol_base
from ..retrieval import chunk_store
from ..retrieval.hybrid import is_peripheral


@dataclass
class SymbolMatch:
    chunk: RetrievedChunk
    match_type: str   # exact | member | case_insensitive | prefix | substring | bm25


def _sort_within_tier(records: list[dict]) -> list[dict]:
    """Implementation before tests and peripheral code, class headers first, @overload stubs last."""
    def order(record: dict) -> tuple:
        return (
            record.get("chunk_type") == "test",
            is_peripheral(record["file_path"]),
            record.get("kind") != "class",
            (record.get("code") or "").lstrip().startswith("@overload"),
        )

    return sorted(records, key=order)


def _split_main(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """The records of the main package, then those of tests and peripheral code (SDK, examples)."""
    main = []
    tests_and_peripheral = []
    for record in records:
        if record.get("chunk_type") == "test" or is_peripheral(record["file_path"]):
            tests_and_peripheral.append(record)
        else:
            main.append(record)
    return main, tests_and_peripheral


def lookup(repo_id: str, query: str, k: int = 10) -> list[SymbolMatch]:
    """Symbols matching ``query``, best match type first, at most ``k``."""
    query = query.strip()
    if not query:
        return []
    records = _load_records(repo_id)
    if not records:
        return []

    # Collect the records into tiers.
    query_lower = query.lower()
    exact = []
    member = []
    same_letters = []     # only upper and lower case differ
    prefix = []
    substring = []
    for record in records:
        symbol = record.get("symbol", "")
        if not symbol or symbol == "<anonymous>":
            continue
        symbol_lower = symbol.lower()
        if symbol == query or symbol_base(symbol) == query:
            exact.append(record)
        elif bare_name(symbol) == query:
            member.append(record)
        elif symbol_lower == query_lower:
            same_letters.append(record)
        elif symbol_lower.startswith(query_lower):
            prefix.append(record)
        elif query_lower in symbol_lower:
            substring.append(record)

    # Exact names in tests / examples come after members in the main package:
    # "should_continue" means create_react_agent.should_continue, not the
    # nine copies in libs/cli examples.
    exact_main, exact_other = _split_main(exact)
    member_main, member_other = _split_main(member)
    tiers = [
        (exact_main, "exact"),
        (member_main, "member"),
        (exact_other, "exact"),
        (member_other, "member"),
        (same_letters, "case_insensitive"),
        (prefix, "prefix"),
        (substring, "substring"),
    ]
    results: list[SymbolMatch] = []
    for tier, match_type in tiers:
        for record in _sort_within_tier(tier):
            if len(results) >= k:
                return results
            chunk = RetrievedChunk.from_record(record, score=1.0, source="symbol")
            results.append(SymbolMatch(chunk=chunk, match_type=match_type))

    # BM25 fallback when there is still room.
    if len(results) < k:
        seen_ids = set()
        for match in results:
            seen_ids.add(match.chunk.id)
        for hit in chunk_store.bm25(repo_id, query, (k - len(results)) * 3):  # over-fetch, then skip seen
            if len(results) >= k:
                break
            if hit.id not in seen_ids:
                results.append(SymbolMatch(chunk=hit, match_type="bm25"))
    return results


def _load_records(repo_id: str) -> list[dict]:
    return chunk_store.load_records(repo_id)
