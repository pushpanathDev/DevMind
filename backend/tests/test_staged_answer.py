"""Per-part retrieval and item-number citations."""

from app.domain import RetrievedChunk
from app.retrieval import query_rewriter
from app.services import query_service, symbol_lookup

LONG_Q = " ".join(["Trace compile, the run loop, node calls and checkpoint saving, marking links VERIFIED."] * 4)


def _chunk(name, path, start, body="", calls=""):
    code = f"def {name}(self):\n    {body or 'x = 1'}\n" + (f"    {calls}()\n" if calls else "")
    return RetrievedChunk(id=f"{path}:{start}", file_path=path, start_line=start, end_line=start + 3,
                          language="python", symbol=name, kind="function", code=code, score=1.0,
                          chunk_type="code")


def test_retrieve_returns_each_parts_hits(monkeypatch):
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(query_rewriter, "decompose", lambda q: ["part one", "part two"])
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: None)
    monkeypatch.setattr(query_service.hybrid, "retrieve",
                        lambda repo_id, q, final_k=None, *a, timings=None, rerank=True:
                        [_chunk(f"{q.replace(' ', '_')}_{i}", f"{q}.py", i * 10) for i in range(final_k)])
    monkeypatch.setattr(query_service.hybrid, "_rerank_scores", lambda q, c: None)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: [])
    monkeypatch.setattr(query_service, "stitch_context", lambda chunks, repo_id: chunks)
    out = query_service.retrieve("r", LONG_Q)
    assert {"part_one_0", "part_two_0"} <= {c.symbol for c in out}


def test_a_part_whose_search_failed_is_still_answered(monkeypatch):
    """Run 14: two of six part searches failed, and their parts vanished from the answer."""
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(query_rewriter, "decompose", lambda q: ["part one", "part two"])
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: None)

    def search(repo_id, q, final_k=None, *a, timings=None, rerank=True):
        if q == "part one":
            raise KeyError("bindings")
        return [_chunk("hit", "b.py", 1)]

    monkeypatch.setattr(query_service.hybrid, "retrieve", search)
    monkeypatch.setattr(query_service.hybrid, "_rerank_scores", lambda q, c: None)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: [])
    monkeypatch.setattr(query_service, "stitch_context", lambda chunks, repo_id: chunks)
    out = query_service.retrieve("r", LONG_Q)
    assert "hit" in [c.symbol for c in out]


def test_item_number_citations_resolve():
    """Run 14: answers cited "[5:1902-1961]" (evidence item 5, those lines)."""
    from app.llm.citations import fix_citations
    sources = [[("libs/a/state.py", 100, 120)], [("libs/b/main.py", 1900, 1965)]]
    assert fix_citations("see [2:1902-1961] and [1: L101-L103]", sources) == \
        "see [libs/b/main.py:1902-1961] and [libs/a/state.py:101-103]"
    assert fix_citations("list [9:1-2] stays out", sources) == "list stays out"
    assert fix_citations("[libs/a/state.py:100-120]", sources) == "[libs/a/state.py:100-120]"
