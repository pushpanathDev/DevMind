"""Leftovers from an old pathfinding demo.

Eval 2026-10-28: BM25 tagged 126 LangGraph chunks with "algorithm ... pathfinding"
keywords (90 because "trie" matches "retries"); the RAG prompt and the query
rewriter talk about A*, heapq and f_score.
"""

from dataclasses import asdict

from app.domain import Chunk
from app.llm import context
from app.retrieval import chunk_store


def test_rag_prompt_has_no_algorithm_demo_rule():
    assert "A*" not in context._SYSTEM_PROMPT
    assert "priority queues" not in context._SYSTEM_PROMPT


def test_bm25_does_not_add_synthetic_algorithm_keywords(monkeypatch):
    captured = {}

    class FakeBM25:
        def __init__(self, corpus):
            captured["corpus"] = corpus

        def get_scores(self, tokens):
            return [0.0]

    import rank_bm25
    monkeypatch.setattr(rank_bm25, "BM25Okapi", FakeBM25)
    c = Chunk(id="1", repo_id="r", file_path="pkg/retry.py", start_line=1, end_line=3, language="python",
              symbol="run_with_retry", kind="function", code="for retries in range(3):\n    entries.append(x)")
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [asdict(c)])
    chunk_store.bm25("r", "retry", 5)
    assert "pathfinding" not in captured["corpus"][0]
    assert "trie" not in captured["corpus"][0]
