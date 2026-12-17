"""Hybrid retrieval: dense + BM25 fused with RRF, then API rerank."""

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
    texts = [f"{c.file_path} {c.symbol}\n{compact(c.code)}" for c in candidates]
    return reranker_api.score(question, texts)


def _rrf_fuse(
    ranked_lists: list[list[RetrievedChunk]], rrf_k: int = 60
) -> list[RetrievedChunk]:
    """Reciprocal Rank Fusion across multiple ranked lists, keyed by chunk id."""
    fused: dict[str, RetrievedChunk] = {}
    scores: dict[str, float] = {}

    for ranked in ranked_lists:
        for rank, item in enumerate(ranked):
            scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (rrf_k + rank + 1)
            if item.id not in fused:
                fused[item.id] = item
            else:
                existing = fused[item.id]
                for src in item.sources:
                    if src not in existing.sources:
                        existing.sources.append(src)
                if not existing.code and item.code:
                    existing.code = item.code

    for cid, item in fused.items():
        item.rrf_score = scores[cid]
        item.score = scores[cid]

    return sorted(fused.values(), key=lambda c: c.score, reverse=True)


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

    # ── 1. Dense + BM25 search ────────────────────────────────────────────────
    # BM25 does not need the vector, so it runs in a thread while the question
    # is embedded and searched. The stage timings overlap now: embed + dense +
    # bm25 can add up to more than the wall time.
    def run_bm25() -> list[RetrievedChunk]:
        t0 = time.perf_counter()
        hits = chunk_store.bm25(repo_id, question, settings.sparse_k, exclude_tests=exclude_tests)
        timings["bm25"] = timings.get("bm25", 0.0) + time.perf_counter() - t0
        return hits

    with ThreadPoolExecutor(max_workers=1) as pool:
        sparse_future = pool.submit(run_bm25)
        t = time.perf_counter()
        query_vec = embedder.embed_query(question)
        timings["embed"] = timings.get("embed", 0.0) + time.perf_counter() - t
        t = time.perf_counter()
        dense_hits = chunk_store.dense(repo_id, query_vec, settings.dense_k, exclude_tests=exclude_tests)
        timings["dense"] = timings.get("dense", 0.0) + time.perf_counter() - t
        sparse_hits = sparse_future.result()

    # ── 2. RRF fusion ─────────────────────────────────────────────────────────
    fused = _rrf_fuse([dense_hits, sparse_hits], settings.rrf_k)
    if exclude_tests and len(fused) < final_k:
        # Not enough non-test code: let test chunks fill the remaining slots.
        seen = {c.id for c in fused}
        t = time.perf_counter()
        more_dense = chunk_store.dense(repo_id, query_vec, settings.dense_k)
        timings["dense"] = timings.get("dense", 0.0) + time.perf_counter() - t
        t = time.perf_counter()
        more_bm25 = chunk_store.bm25(repo_id, question, settings.sparse_k)
        timings["bm25"] = timings.get("bm25", 0.0) + time.perf_counter() - t
        with_tests = _rrf_fuse([more_dense, more_bm25], settings.rrf_k)
        fused += [c for c in with_tests if c.id not in seen]
    if not fused:
        return []

    candidates = fused[: settings.rerank_top_n]

    # ── 3. Cross-encoder reranking ────────────────────────────────────────────
    rerank_scores = None
    if rerank:
        t = time.perf_counter()
        try:
            rerank_scores = _rerank_scores(question, candidates)
        except Exception as exc:  # noqa: BLE001 — reranking is optional
            logger.warning("Reranking failed; keeping RRF order: %s", exc)
        timings["rerank"] = timings.get("rerank", 0.0) + time.perf_counter() - t
    if rerank_scores is not None:
        for c, s in zip(candidates, rerank_scores):
            c.reranker_score = float(s)
            c.score = float(s)
        candidates.sort(key=lambda c: c.score, reverse=True)

    # Stable re-sort: fill-in test chunks, then SDK/client/integration code,
    # rank after the main package unless the question asks for them.
    demote_peripheral = not mentions_peripheral(question)
    candidates.sort(key=lambda c: (
        exclude_tests and c.chunk_type == "test",
        demote_peripheral and is_peripheral(c.file_path),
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
