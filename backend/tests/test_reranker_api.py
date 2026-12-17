"""Jina rerank client: the HTTP call is faked, no network."""

from app.config import get_settings
from app.retrieval import reranker_api


class _Resp:
    def raise_for_status(self):
        pass

    def json(self):
        # Jina returns results sorted by score, not in document order.
        return {"results": [
            {"index": 2, "relevance_score": 0.9},
            {"index": 0, "relevance_score": 0.5},
            {"index": 1, "relevance_score": 0.1},
        ]}


def test_score_returns_scores_in_document_order(monkeypatch):
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(url=url, json=json)
        return _Resp()

    monkeypatch.setattr(reranker_api.httpx, "post", post)
    s = get_settings()
    assert reranker_api.score("how is it built?", ["a", "b", "c"]) == [0.5, 0.1, 0.9]
    assert sent["url"] == s.reranker_url
    assert sent["json"]["model"] == s.reranker_model
    assert sent["json"]["query"] == "how is it built?"
    assert sent["json"]["top_n"] == 3
