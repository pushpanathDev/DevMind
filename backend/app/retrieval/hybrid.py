"""Search by meaning (dense) and by words (BM25), join both lists, then rerank them.

The two lists have scores that cannot be compared, so they are joined by rank.
This is Reciprocal Rank Fusion (RRF): a chunk gets 1 / (rrf_k + rank) from each
list it is in, so a chunk near the top of both lists comes first. With a bigger
rrf_k the first ranks count less.
"""

from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

from ..config import get_settings
from ..domain import RetrievedChunk
from ..llm.code_view import compact
from . import chunk_store, embedder, reranker_api

logger = logging.getLogger("devmind.retrieval.hybrid")


def _rerank_scores(question: str, candidates: list[RetrievedChunk]) -> list[float] | None:
    """Reranker scores per candidate, or None to keep the fused order.

    RERANKER_PROVIDER: "jina" (Jina rerank API) or "none".
    """
    provider = get_settings().reranker_provider.strip().lower()
    if provider != "jina" or not candidates:
        return None
    # Path and symbol name tell the reranker which function a window of code
    # belongs to; collapsed docstrings leave room for the body in its 512 tokens.
    texts: list[str] = []
    for chunk in candidates:
        texts.append(f"{chunk.file_path} {chunk.symbol}\n{compact(chunk.code)}")
    return reranker_api.score(question, texts)


def _rrf_fuse(ranked_lists: list[list[RetrievedChunk]], rrf_k: int) -> list[RetrievedChunk]:
    """Join ranked lists into one, best RRF score first. A chunk in several lists appears once."""
    fused: dict[str, RetrievedChunk] = {}
    scores: dict[str, float] = {}

    for ranked in ranked_lists:
        for rank, chunk in enumerate(ranked, start=1):
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (rrf_k + rank)
            if chunk.id not in fused:
                fused[chunk.id] = chunk
            else:
                existing = fused[chunk.id]
                for source in chunk.sources:
                    if source not in existing.sources:
                        existing.sources.append(source)

    for chunk_id, chunk in fused.items():
        chunk.score = scores[chunk_id]

    return sorted(fused.values(), key=lambda chunk: chunk.score, reverse=True)


def _add_time(timings: dict, stage: str, started: float) -> None:
    """Add the seconds since `started` to a stage."""
    timings[stage] = timings.get(stage, 0.0) + time.perf_counter() - started


def _search(
    repo_id: str, question: str, exclude_tests: bool, timings: dict,
) -> tuple[list[float], list[RetrievedChunk], list[RetrievedChunk]]:
    """Question vector, dense hits and BM25 hits."""
    settings = get_settings()

    # BM25 does not need the vector, so it runs in a thread while the question
    # is embedded and searched. The stage timings overlap: their sum can be
    # more than the wall time.
    def run_bm25() -> list[RetrievedChunk]:
        started = time.perf_counter()
        hits = chunk_store.bm25(repo_id, question, settings.sparse_k, exclude_tests=exclude_tests)
        _add_time(timings, "bm25", started)
        return hits

    with ThreadPoolExecutor(max_workers=1) as pool:
        sparse_future = pool.submit(run_bm25)
        started = time.perf_counter()
        query_vec = embedder.embed_query(question)
        _add_time(timings, "embed", started)
        started = time.perf_counter()
        dense_hits = chunk_store.dense(repo_id, query_vec, settings.dense_k, exclude_tests=exclude_tests)
        _add_time(timings, "dense", started)
        sparse_hits = sparse_future.result()
    return query_vec, dense_hits, sparse_hits


def _fill_with_tests(
    repo_id: str, question: str, query_vec: list[float], fused: list[RetrievedChunk], timings: dict,
) -> None:
    """Search again with tests included and append the chunks not in `fused` yet."""
    settings = get_settings()
    started = time.perf_counter()
    dense_hits = chunk_store.dense(repo_id, query_vec, settings.dense_k)
    _add_time(timings, "dense", started)
    started = time.perf_counter()
    sparse_hits = chunk_store.bm25(repo_id, question, settings.sparse_k)
    _add_time(timings, "bm25", started)

    seen: set[str] = set()
    for chunk in fused:
        seen.add(chunk.id)
    for chunk in _rrf_fuse([dense_hits, sparse_hits], settings.rrf_k):
        if chunk.id not in seen:
            fused.append(chunk)


def apply_rerank(question: str, candidates: list[RetrievedChunk], timings: dict) -> None:
    """Score and sort the candidates with the reranker; if it fails they keep the RRF order."""
    scores = None
    started = time.perf_counter()
    try:
        scores = _rerank_scores(question, candidates)
    except Exception as exc:  # noqa: BLE001 — reranking is optional
        logger.warning("Reranking failed; keeping RRF order: %s", exc)
    _add_time(timings, "rerank", started)
    if scores is None:
        return
    for chunk, score in zip(candidates, scores):
        chunk.reranker_score = float(score)
        chunk.score = float(score)
    candidates.sort(key=lambda chunk: chunk.score, reverse=True)


def retrieve(
    repo_id: str,
    question: str,
    final_k: int | None = None,
    *,
    timings: dict | None = None,
    rerank: bool = True,
) -> list[RetrievedChunk]:
    """Dense + BM25 search, RRF fusion, then rerank (rerank=False keeps the fused order)."""
    settings = get_settings()
    final_k = final_k or settings.final_k
    if timings is None:
        timings = {}   # stage -> seconds, added up over calls
    # Tests are often >50% of a repo and crowd implementation code out of the
    # candidate pool. Leave them out unless the question is about tests.
    exclude_tests = not mentions_tests(question)

    query_vec, dense_hits, sparse_hits = _search(repo_id, question, exclude_tests, timings)
    fused = _rrf_fuse([dense_hits, sparse_hits], settings.rrf_k)
    if exclude_tests and len(fused) < final_k:
        # Not enough non-test code: let test chunks fill the remaining slots.
        _fill_with_tests(repo_id, question, query_vec, fused, timings)
    if not fused:
        return []

    candidates = fused[: settings.rerank_top_n]
    if rerank:
        apply_rerank(question, candidates, timings)

    # Stable re-sort: fill-in test chunks, then SDK/client/integration code,
    # rank after the main package unless the question asks for them.
    demote_peripheral = not mentions_peripheral(question)
    candidates.sort(key=lambda chunk: (
        exclude_tests and chunk.chunk_type == "test",
        demote_peripheral and is_peripheral(chunk.file_path),
    ))
    return candidates[:final_k]


# Folders that hold code around the library rather than the library itself.
_PERIPHERAL_DIRS = {
    "sdk", "sdks", "client", "clients", "integration", "integrations", "examples", "example",
    "bench", "benchmark", "benchmarks", "cookbook", "demo", "demos", "e2e", "scripts", "cli",
}
_PERIPHERAL_INTENT_RE = re.compile(
    r"\b(sdk|client|clients|integrations?|examples?|bench(mark)?s?|cookbook|demos?|cli|scripts?)\b",
    re.IGNORECASE,
)


def is_peripheral(file_path: str) -> bool:
    """True for SDK, client, CLI, integration, example and benchmark code."""
    for part in file_path.replace("\\", "/").lower().split("/")[:-1]:
        if (
            part in _PERIPHERAL_DIRS
            or part.startswith(("sdk-", "sdk_"))
            or part.endswith(("-sdk", "_sdk", "_cli", "-cli"))
        ):
            return True
    return False


def mentions_peripheral(question: str) -> bool:
    """True when the user asks about SDK/client/CLI/integration/example code."""
    return bool(_PERIPHERAL_INTENT_RE.search(question))


_TEST_INTENT_RE = re.compile(
    r"\b(tests?|testing|pytest|unittest|specs?|fixtures?|mocks?|test suite|coverage)\b",
    re.IGNORECASE,
)


def mentions_tests(question: str) -> bool:
    """True when the user is asking about tests, so test code should rank normally."""
    return bool(_TEST_INTENT_RE.search(question))
