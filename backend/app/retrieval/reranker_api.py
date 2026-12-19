"""Jina rerank API client."""

from __future__ import annotations

import httpx

from ..config import get_settings

MAX_DOC_CHARS = 1500


def score(question: str, texts: list[str]) -> list[float]:
    """One relevance score per text, in the order of texts. Raises on any failure."""
    settings = get_settings()
    documents = []
    for t in texts:
        documents.append(t[:MAX_DOC_CHARS])
    resp = httpx.post(
        settings.reranker_url,
        headers={"Authorization": f"Bearer {settings.embedding_api_key}"},
        json={
            "model": settings.reranker_model,
            "query": question,
            "documents": documents,
            "top_n": len(texts),
        },
        timeout=settings.reranker_api_timeout_s,
    )
    resp.raise_for_status()
    scores = [0.0] * len(texts)
    for item in resp.json()["results"]:
        scores[item["index"]] = float(item["relevance_score"])
    return scores
