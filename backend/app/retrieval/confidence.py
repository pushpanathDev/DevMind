"""Confidence shown with an answer: the best rerank score among the context chunks."""

from __future__ import annotations

from ..domain import RetrievedChunk

HIGH_CONFIDENCE = 0.60
MEDIUM_CONFIDENCE = 0.40

# Phrases an answer uses when the retrieved sources do not cover the question
NOT_IN_SOURCES_PHRASES = (
    "do not include", "does not include", "no component", "no mention", "does not provide",
    "do not provide", "not present", "does not contain", "do not contain", "cannot find",
    "could not find", "no implementation", "not in the retrieved", "not in the provided",
)


def compute_confidence(contexts: list[RetrievedChunk], synthesis_mode: bool) -> float | None:
    """Max chunk score, or None for overviews, refused questions and unreranked chunks."""
    if synthesis_mode or not contexts:
        return None
    # Without a code chunk the answer step refuses the question
    if not any(c.chunk_type == "code" for c in contexts):
        return None
    # Reranking failed or is off: the scores are search-order scores, not relevance
    if not any(c.reranker_score is not None for c in contexts):
        return None
    best = contexts[0].score
    for c in contexts:
        if c.score > best:
            best = c.score
    return best


def says_not_in_sources(answer: str) -> bool:
    """True when the start of the answer says the sources do not cover the question."""
    start = answer[:300].lower()
    for phrase in NOT_IN_SOURCES_PHRASES:
        if phrase in start:
            return True
    return False


def confidence_label(value: float | None) -> str | None:
    if value is None:
        return None
    if value >= HIGH_CONFIDENCE:
        return "High"
    if value >= MEDIUM_CONFIDENCE:
        return "Medium"
    return "Low"
