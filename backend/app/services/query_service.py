"""Querying: retrieve() finds chunks, astream_answer_question() streams the answer."""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from ..config import get_settings
from ..db import Repo, SessionLocal
from ..domain import RetrievedChunk
from ..llm import groq_client
from ..llm.groq_client import _is_rate_limit_error, _retry_after_seconds
from ..llm.context import context_sources
from ..retrieval import embedder, hybrid, query_rewriter
from ..retrieval.flow import expand_flow_start
from ..retrieval.pinning import add_used_constants, pin_named_symbols, pin_overview_docs
from ..retrieval.question_kind import (
    is_backend_implementation_question,
    is_deep_question,
    is_flow_question,
    is_overview_question,
)
from ..retrieval.confidence import compute_confidence, confidence_label, says_not_in_sources
from ..retrieval.stitcher import stitch_context
from . import symbol_lookup
from ..llm.citations import fix_citations, flag_unknown_files
from ..user_errors import friendly_error

logger = logging.getLogger("devmind.query")

_CHUNK_TYPE_PRIORITY = {"code": 0, "config": 1, "frontend": 2, "test": 3, "documentation": 4, "generated": 5}


def _prioritize_chunk_types(
    chunks: list[RetrievedChunk],
    final_k: int,
    backend_intent: bool = False,
    max_chunks_per_file: int | None = None,
    demote_peripheral: bool = False,
    overview: bool = False,
) -> list[RetrievedChunk]:
    """Prefer implementation evidence without discarding useful fallback context.

    Chunks of symbols named in the question ("symbol") come first, then
    call-graph expansion ("graph"). With demote_peripheral, SDK/client/CLI/
    integration code ranks after the main package within the same chunk type.
    For overview questions, docs rank with code.
    """
    # Supporting chunks (callees from other files, constants) are always kept, last.
    stitched = [chunk for chunk in chunks if {"stitched", "constant"} & set(chunk.sources)]
    pinned = [chunk for chunk in chunks if {"overview", "symbol"} & set(chunk.sources)]
    mandatory = pinned + [
        chunk
        for chunk in chunks
        if "graph" in chunk.sources and "stitched" not in chunk.sources and chunk not in pinned
    ]
    priorities = _CHUNK_TYPE_PRIORITY.copy()
    if backend_intent:
        priorities.update({"frontend": 6, "test": 7, "documentation": 8, "generated": 9})
    if overview:
        priorities.update({"documentation": 0, "generated": 0})
    ranked = sorted(
        [chunk for chunk in chunks if chunk not in mandatory and chunk not in stitched],
        key=lambda chunk: (
            priorities.get(chunk.chunk_type, 4),
            demote_peripheral and hybrid.is_peripheral(chunk.file_path),
            -chunk.score,
        ),
    )
    if max_chunks_per_file is None:
        primary = mandatory + ranked[: max(0, final_k - len(mandatory))]
        return primary + stitched

    selected: list[RetrievedChunk] = []
    per_file: dict[str, int] = {}

    def add(chunk: RetrievedChunk) -> None:
        path = chunk.file_path or ""
        if per_file.get(path, 0) < max_chunks_per_file:
            selected.append(chunk)
            per_file[path] = per_file.get(path, 0) + 1

    for chunk in mandatory:
        add(chunk)
    for chunk in ranked:
        if len(selected) >= final_k:
            break
        add(chunk)
    for chunk in stitched:
        add(chunk)
    return selected


def _has_code_chunks(chunks: list[RetrievedChunk]) -> bool:
    return any(chunk.chunk_type == "code" for chunk in chunks)


class RepoNotReadyError(RuntimeError):
    pass


def _is_connection_error(exc: Exception) -> bool:
    """Transport-level errors that mean a stale or broken Groq connection."""
    text = str(exc).lower()
    markers = ("connection refused", "ssl", "broken pipe", "eof", "connect error", "remotedisconnected")
    return any(m in text for m in markers)


def _ensure_ready(repo_id: str) -> str:
    """Raise unless the repo is ready; returns the repo name."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise RepoNotReadyError(f"Repo {repo_id} not found")
        if repo.status != "ready":
            raise RepoNotReadyError(f"Repo {repo_id} is not ready (status={repo.status})")
        return repo.name


def _get_repo_map(repo_id: str) -> str | None:
    """Load the repo map text from the DB. Returns None if not yet generated."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return None
        return getattr(repo, "repo_map", None)


def _expand_queries(question: str) -> list[str]:
    """Overview questions: the question plus broad orientation queries."""
    return [
        question,
        "project purpose description overview README features",
        "main entry point application startup configuration",
        "key modules components architecture design patterns",
    ]


# Questions longer than this are split into one search per part (query_rewriter.decompose).
_DECOMPOSE_MIN_WORDS = 40
_PART_SEARCH_WORKERS = 2
_PART_HITS = 6            # minimum hits searched per part


def _per_part_retrieve(repo_id: str, question: str, parts: list[str], final_k: int,
                       timings: dict) -> list[RetrievedChunk]:
    """One search per part, each ranked against its own part, merged round-robin.

    Every part keeps its best hits: a 7-stage trace question got no code for
    most stages when ranked against the whole question.
    """
    per_part = max(2, -(-final_k // len(parts)) + 1)
    # One embedding request for the question and all parts; the searches
    # below then read the vectors from the query cache.
    t = time.perf_counter()
    embedder.embed_queries([question] + parts)
    timings["embed"] = timings.get("embed", 0.0) + time.perf_counter() - t
    # Two searches run at a time and do not rerank: the merged hits are
    # reranked once, against the whole question, after the loop below.
    # Each search keeps its own timings; they are added up below, so the sum
    # of a stage can be longer than the wall time (two searches run at once).
    part_timings = [{} for p in parts]
    with ThreadPoolExecutor(max_workers=_PART_SEARCH_WORKERS) as pool:
        futures = [pool.submit(hybrid.retrieve, repo_id, p, max(per_part, _PART_HITS),
                               timings=t, rerank=False)
                   for p, t in zip(parts, part_timings)]
        ranked: list[list[RetrievedChunk]] = []
        for p, f in zip(parts, futures):
            try:
                ranked.append(f.result())
            except Exception as exc:  # noqa: BLE001 — the other parts still count
                logger.warning("Search for part failed (%s): %.60s", exc, p)
                ranked.append([])   # still answered, from the code the other searches found
    for t in part_timings:
        for stage, secs in t.items():
            timings[stage] = timings.get(stage, 0.0) + secs
    ranked = [hits[:per_part] for hits in ranked]
    out: list[RetrievedChunk] = []
    seen: set[str] = set()
    for rank in range(per_part):
        for hits in ranked:
            if rank < len(hits) and hits[rank].id not in seen and len(out) < final_k:
                seen.add(hits[rank].id)
                out.append(hits[rank])
    if not out:   # every part search failed: search the question whole
        return hybrid.retrieve(repo_id, question, final_k=final_k, timings=timings)
    return _rerank_pool(question, out, timings)


def _rerank_pool(question: str, pool: list[RetrievedChunk], timings: dict) -> list[RetrievedChunk]:
    """Rerank a fused pool against the user's own question, once. Keeps the order if it fails."""
    t = time.perf_counter()
    try:
        scores = hybrid._rerank_scores(question, pool)
    except Exception as exc:  # noqa: BLE001 — reranking is optional
        logger.warning("Reranking fused results failed; keeping RRF order: %s", exc)
        scores = None
    timings["rerank"] = timings.get("rerank", 0.0) + time.perf_counter() - t
    if scores is not None:
        for c, s in zip(pool, scores):
            c.reranker_score = float(s)
            c.score = float(s)
        pool.sort(key=lambda c: c.score, reverse=True)
    return pool


def _multi_query_retrieve(repo_id: str, queries: list[str], final_k: int,
                          timings: dict) -> list[RetrievedChunk]:
    """Run the sub-queries in parallel (the cross-encoder is thread-safe), RRF-fuse, rerank."""
    all_ranked: list[list[RetrievedChunk]] = []
    last_exc: Exception | None = None
    # One embedding request for all queries; the searches read the cache.
    t = time.perf_counter()
    embedder.embed_queries(queries)
    timings["embed"] = timings.get("embed", 0.0) + time.perf_counter() - t
    # Each query keeps its own timings; they are added up below, so the sum of
    # a stage can be longer than the wall time (the queries run at once).
    query_timings = [{} for q in queries]
    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        future_to_q = {
            pool.submit(hybrid.retrieve, repo_id, q, final_k * 2,
                        timings=t, rerank=False): q
            for q, t in zip(queries, query_timings)
        }
        for future in as_completed(future_to_q):
            q = future_to_q[future]
            try:
                hits = future.result()
                if hits:
                    all_ranked.append(hits)
                    logger.debug("Sub-query returned %d hits: %.60s", len(hits), q)
            except Exception as exc:
                last_exc = exc
                logger.warning("Sub-query '%.60s' failed: %s", q, exc)

    for t in query_timings:
        for stage, secs in t.items():
            timings[stage] = timings.get(stage, 0.0) + secs

    if not all_ranked:
        if last_exc is not None:
            raise last_exc  # every sub-query failed: surface why, don't answer from nothing
        return []

    fused = hybrid._rrf_fuse(all_ranked, rrf_k=60)
    # Fusion leaves RRF scores, so chunks from the generic sub-queries can
    # outrank the answer. Rerank the pool against the user's own question.
    pool = _rerank_pool(queries[0], fused[: get_settings().rerank_top_n], timings)
    return pool[:final_k]


# ─── Public API ───────────────────────────────────────────────────────────────

def retrieve(repo_id: str, question: str, final_k: int | None = None, *,
           timings: dict | None = None) -> list[RetrievedChunk]:
    """Retrieve the chunks that answer a question; timings gets seconds per stage."""
    if timings is None:
        timings = {}
    repo_name = _ensure_ready(repo_id)
    settings = get_settings()
    flow_intent = is_flow_question(question)
    k = final_k or settings.final_k
    # k is the output count; the flow file cap is applied after ranking.
    file_limit = 2 if flow_intent else None
    backend_intent = is_backend_implementation_question(question)

    overview = is_overview_question(question, repo_name)
    t = time.perf_counter()
    parts = query_rewriter.decompose(question) if (
        not overview and len(question.split()) > _DECOMPOSE_MIN_WORDS
    ) else []
    timings["decompose"] = time.perf_counter() - t
    if overview:
        logger.debug("Overview question — multi-query expansion")
        chunks = _multi_query_retrieve(
            repo_id, _expand_queries(question), final_k=k, timings=timings,
        )
    elif parts:
        chunks = _per_part_retrieve(repo_id, question, parts, final_k=max(k, int(k * 1.5)),
                                    timings=timings)
    elif is_deep_question(question):
        logger.debug("Deep question — wider net")
        chunks = hybrid.retrieve(repo_id, question, final_k=max(k, int(k * 1.5)),
                                 timings=timings)
    else:
        chunks = hybrid.retrieve(repo_id, question, final_k=k, timings=timings)

    t = time.perf_counter()
    chunks = pin_named_symbols(repo_id, question, chunks)
    if overview:
        chunks = pin_overview_docs(repo_id, chunks)
    chunks = stitch_context(chunks, repo_id)
    chunks = add_used_constants(repo_id, chunks)
    if flow_intent:
        chunks = expand_flow_start(repo_id, question, chunks)
    timings["expand"] = time.perf_counter() - t

    # Type preference goes last: the steps above add and reorder candidates.
    chunks = _prioritize_chunk_types(
        chunks, k, backend_intent=backend_intent,
        max_chunks_per_file=file_limit,
        demote_peripheral=not hybrid.mentions_peripheral(question),
        overview=overview,
    )
    for rank, chunk in enumerate(chunks, start=1):
        methods = ",".join(
            "semantic" if source == "dense" else "graph" if source == "graph" else source
            for source in chunk.sources
        ) or "unknown"
        logger.info(
            "Retrieval diagnostic | repo=%s | rank=%d | file=%s | type=%s | score=%.4f | method=%s",
            repo_id, rank, chunk.file_path, chunk.chunk_type, chunk.score, methods,
        )
    return chunks


def _chunk_to_dict(c: RetrievedChunk) -> dict:
    return {
        "file":       c.file_path,
        "start_line": c.start_line,
        "end_line":   c.end_line,
        "language":   c.language,
        "symbol":     c.symbol,
        "kind":       c.kind,
        "chunk_type": c.chunk_type,
        "code":       c.code,
        "score":      c.score,
        "sources":    c.sources,
        "is_stitch":  "stitched" in c.sources,
    }


_RETRIEVAL_TIMEOUT = 120.0
_KEEPALIVE_INTERVAL = 15.0


async def astream_answer_question(repo_id: str, question: str, final_k: int | None = None,
                                  conversation_history: list[dict] | None = None):
    """Yield status, error, rate_limit, meta, token, replace and done events."""
    # Retrieval can take 30–90 s when embedding retries fire; proxies with a
    # 60 s read timeout drop a silent connection, so a status event goes out every 15 s.
    search_question = question
    t_start = time.perf_counter()
    timings: dict[str, float] = {}   # stage -> seconds, logged at the end
    try:
        if conversation_history:
            # Follow-ups ("which agent uses it?") are searched as standalone questions.
            t = time.perf_counter()
            search_question = await asyncio.to_thread(
                query_rewriter.standalone_question, question, conversation_history,
            )
            timings["standalone"] = time.perf_counter() - t
        logger.info("Stream retrieval start | repo=%s | question=%.80s", repo_id, search_question)
        task = asyncio.create_task(
            asyncio.to_thread(retrieve, repo_id, search_question, final_k,
                              timings=timings)
        )
        found = None
        elapsed = 0.0
        while elapsed < _RETRIEVAL_TIMEOUT:
            done, _ = await asyncio.wait({task}, timeout=min(_KEEPALIVE_INTERVAL, _RETRIEVAL_TIMEOUT - elapsed))
            if done:
                found = task.result()
                break
            elapsed += _KEEPALIVE_INTERVAL
            yield {"type": "status", "content": "Retrieving…"}
        if found is None:
            task.cancel()
            raise asyncio.TimeoutError()
        contexts = found
        logger.info("Stream retrieval done  | repo=%s | chunks=%d", repo_id, len(contexts))
    except asyncio.TimeoutError:
        logger.error("Retrieval timed out after %.0fs for repo %s", _RETRIEVAL_TIMEOUT, repo_id)
        yield {"type": "error", "content": (
            f"Searching the code took longer than {_RETRIEVAL_TIMEOUT:.0f} s, usually because the "
            "embedding or LLM service is rate-limited. Please try again in a minute."
        )}
        yield {"type": "done"}
        return
    except RepoNotReadyError:
        raise
    except Exception as exc:
        logger.error("Retrieval failed in stream: %s", exc, exc_info=True)
        yield {"type": "error", "content": friendly_error(exc)}
        yield {"type": "done"}
        return

    has_code = _has_code_chunks(contexts)
    signal = "code_evidence_found" if has_code else "no_code_evidence_documentation_fallback"
    is_overview = is_overview_question(question, _ensure_ready(repo_id))
    confidence = compute_confidence(contexts, is_overview)
    yield {
        "type":              "meta",
        "citations":         [c.citation() for c in contexts],
        "contexts":          [_chunk_to_dict(c) for c in contexts],
        "confidence":        confidence,
        "confidence_label":  confidence_label(confidence),
        "rewritten_queries": [search_question] if search_question != question else [],
        "code_chunks_found": has_code,
        "retrieval_signal":  signal,
    }

    is_deep = is_deep_question(question)
    repo_map = _get_repo_map(repo_id)
    logger.info("LLM stream start | repo=%s | synthesis=%s | deep=%s | contexts=%d | repo_map=%s",
                repo_id, is_overview, is_deep, len(contexts), "yes" if repo_map else "no")

    sent: list[str] = []     # every token sent to the client
    answer: list[str] = []   # tokens of the attempt that produced the answer
    t_llm = time.perf_counter()
    for attempt in range(2):
        answer = []
        try:
            async for token in groq_client.astream_answer(
                question, contexts, synthesis_mode=is_overview, deep_mode=is_deep,
                conversation_history=conversation_history, repo_map=repo_map,
            ):
                if not sent:
                    timings["llm_first_token"] = time.perf_counter() - t_llm
                sent.append(token)
                answer.append(token)
                yield {"type": "token", "text": token}
            break
        except Exception as exc:
            if _is_rate_limit_error(exc):
                retry_secs = _retry_after_seconds(exc) or 60.0
                logger.warning("Groq rate limit hit | retry_after=%.1fs | repo=%s", retry_secs, repo_id)
                yield {"type": "rate_limit", "retry_after": retry_secs,
                       "content": f"Groq rate limit reached. Retry in {retry_secs:.0f}s."}
                yield {"type": "done"}
                return
            if attempt == 0 and _is_connection_error(exc):
                logger.warning("Groq connection error on stream; resetting client and retrying | repo=%s | error=%s",
                               repo_id, exc)
                groq_client.reset_async_client()
                continue
            logger.error("LLM streaming failed: %s", exc, exc_info=True)
            yield {"type": "error", "content": friendly_error(exc)}
            yield {"type": "done"}
            return

    timings["llm_total"] = time.perf_counter() - t_llm
    logger.info("LLM stream done | repo=%s | tokens_streamed=%d", repo_id, len(sent))
    stages = ["standalone", "decompose", "embed", "dense", "bm25", "rerank", "expand",
              "llm_first_token", "llm_total"]
    logger.info("timing total=%.1fs %s", time.perf_counter() - t_start,
                " ".join(f"{s}={timings.get(s, 0.0):.1f}" for s in stages))
    # Markers can be split across tokens, so citations are fixed on the full
    # text and sent once as a replacement (the UI and the saved message use it).
    fixed = fix_citations("".join(answer), context_sources(contexts))
    known = {r.get("file_path", "") for r in symbol_lookup._load_records(repo_id)}
    fixed = flag_unknown_files(fixed, known)
    if fixed != "".join(sent):
        yield {"type": "replace", "text": fixed}
    # No badge on an answer that says the sources do not cover the question
    if confidence is not None and says_not_in_sources(fixed):
        yield {"type": "meta_update", "confidence": None, "confidence_label": None}
    yield {"type": "done"}
