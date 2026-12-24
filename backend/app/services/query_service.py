"""Querying: retrieve() finds chunks, astream_answer_question() streams the answer."""

from __future__ import annotations

import asyncio
import logging
import threading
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
from ..retrieval.pinning import (
    OVERVIEW_CODE_PARTS, add_callers, add_used_constants, call_flow, focus_names, main_code, part_links,
    pin_named_symbols, pin_overview,
)
from ..retrieval.question_kind import (
    is_backend_implementation_question,
    is_deep_question,
    is_flow_question,
    is_overview_question,
)
from ..retrieval.confidence import compute_confidence, confidence_label, says_not_in_sources
from ..retrieval.stitcher import stitch_context
from . import symbol_lookup
from ..llm.citations import (
    fit_citations, fix_citations, flag_unknown_files, remove_br, widen_part_citations,
)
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
    stitched = []
    pinned = []
    for chunk in chunks:
        if {"stitched", "constant"} & set(chunk.sources):
            stitched.append(chunk)
        if {"overview", "symbol"} & set(chunk.sources):
            pinned.append(chunk)
    mandatory = list(pinned)
    for chunk in chunks:
        if "graph" in chunk.sources and "stitched" not in chunk.sources and chunk not in pinned:
            mandatory.append(chunk)
    priorities = _CHUNK_TYPE_PRIORITY.copy()
    if backend_intent:
        priorities.update({"frontend": 6, "test": 7, "documentation": 8, "generated": 9})
    if overview:
        priorities.update({"documentation": 0, "generated": 0})
    rest = []
    for chunk in chunks:
        if chunk not in mandatory and chunk not in stitched:
            rest.append(chunk)
    ranked = sorted(
        rest,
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
    part_timings = []
    for p in parts:
        part_timings.append({})
    with ThreadPoolExecutor(max_workers=_PART_SEARCH_WORKERS) as pool:
        futures = []
        for p, pt in zip(parts, part_timings):
            futures.append(pool.submit(hybrid.retrieve, repo_id, p, max(per_part, _PART_HITS),
                                       timings=pt, rerank=False))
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
    trimmed = []
    for hits in ranked:
        trimmed.append(hits[:per_part])
    ranked = trimmed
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
    query_timings = []
    for q in queries:
        query_timings.append({})
    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        future_to_q = {}
        for q, qt in zip(queries, query_timings):
            future = pool.submit(hybrid.retrieve, repo_id, q, final_k * 2,
                                 timings=qt, rerank=False)
            future_to_q[future] = q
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
    code = main_code(repo_id) if overview else []
    # With enough main code there is no room for search hits. A small repo has less: it is searched too.
    code_is_enough = len(code) == OVERVIEW_CODE_PARTS
    t = time.perf_counter()
    parts = query_rewriter.decompose(question) if (
        not overview and len(question.split()) > _DECOMPOSE_MIN_WORDS
    ) else []
    timings["decompose"] = time.perf_counter() - t
    if code_is_enough:
        chunks = []
    elif overview:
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
        chunks = pin_overview(repo_id, chunks, code)
    if not code_is_enough:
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
_STEP_TEXT_CHARS = 120      # characters kept of detail and found in an agent_step event


def _meta_event(contexts: list[RetrievedChunk], question: str, search_question: str,
                is_overview: bool) -> dict:
    """Build the meta event: the sources, the confidence and how they were found."""
    citations = []
    context_dicts = []
    for chunk in contexts:
        citations.append(chunk.citation())
        context_dicts.append(_chunk_to_dict(chunk))

    rewritten_queries = []
    if search_question != question:
        rewritten_queries.append(search_question)

    has_code = _has_code_chunks(contexts)
    signal = "code_evidence_found" if has_code else "no_code_evidence_documentation_fallback"
    confidence = compute_confidence(contexts, is_overview)
    return {
        "type":              "meta",
        "citations":         citations,
        "contexts":          context_dicts,
        "confidence":        confidence,
        "confidence_label":  confidence_label(confidence),
        "rewritten_queries": rewritten_queries,
        "code_chunks_found": has_code,
        "retrieval_signal":  signal,
    }


# Held while an agent question runs: one question can use all Groq keys for a minute.
_agent_slot = threading.Lock()


def _run_agent(repo_id: str, question: str, contexts: list[RetrievedChunk], on_step):
    """Run the agent, or return None if another agent question is running."""
    if not _agent_slot.acquire(blocking=False):
        return None
    try:
        # Imported here: it is slow to load, and normal RAG does not need it.
        from ..agent import graph
        return graph.run_agent(repo_id, question, contexts, on_step)
    finally:
        _agent_slot.release()


def _step_event(number: int, step: dict) -> dict:
    """The event for one finished tool call: what was looked up, one line on what was found, a preview and a scene."""
    arguments = step["arguments"]
    if step["action"] == "read_lines":
        detail = f"{arguments['path']}:{arguments['line_start']}-{arguments['line_end']}"
    else:
        detail = arguments["text"]
    found = step["result"].split("\n")[0]
    if found.startswith("EXACT MATCHES: "):
        count = found.removeprefix("EXACT MATCHES: ")
        found = f"{count} exact match" if count == "1" else f"{count} exact matches"
    elif found.startswith("Not run: "):       # the planner's text for a repeated call
        found = "Already checked"
    elif step["action"] in ("find_symbol", "callers_of"):
        found = found.split("  ")[0]      # the location, without the symbol and the code
    return {
        "type": "agent_step", "number": number, "action": step["action"],
        "detail": detail[:_STEP_TEXT_CHARS], "found": found[:_STEP_TEXT_CHARS], "seconds": step["seconds"],
        "preview": step["preview"], "scene": step["scene"],
    }


async def _agent_events(repo_id: str, question: str, contexts: list[RetrievedChunk]):
    """Run the agent in a thread and yield its events. Puts the chunks it picked into contexts."""
    loop = asyncio.get_running_loop()
    finished_steps = asyncio.Queue()
    closed = threading.Event()

    def on_step(step: dict) -> None:      # called in the agent's thread
        if closed.is_set():
            raise RuntimeError("The client left")
        loop.call_soon_threadsafe(finished_steps.put_nowait, step)

    started = time.perf_counter()
    steps = 0
    task = asyncio.create_task(asyncio.to_thread(_run_agent, repo_id, question, contexts, on_step))
    task.add_done_callback(lambda _: finished_steps.put_nowait(None))      # None: no more steps
    try:
        while True:
            try:
                step = await asyncio.wait_for(finished_steps.get(), _KEEPALIVE_INTERVAL)
            except asyncio.TimeoutError:
                yield {"type": "status", "content": "Following the code…"}
                continue
            if step is None:
                break
            steps += 1
            yield _step_event(steps, step)
    finally:
        # If the client left, the agent stops at its next step and frees the slot.
        closed.set()
        task.cancel()

    fallback = True
    if task.exception():
        logger.error("Agent failed | repo=%s | %s", repo_id, type(task.exception()).__name__)
        stopped = "model_error"
    elif task.result() is None:
        stopped = "busy"
    else:
        stopped = task.result().stopped
        for chunk in task.result().contexts:
            if chunk not in contexts:
                fallback = False
        contexts[:] = task.result().contexts
    seconds = round(time.perf_counter() - started, 1)
    logger.info("Agent done | repo=%s | stopped=%s | steps=%d | seconds=%.1f | fallback=%s",
                repo_id, stopped, steps, seconds, fallback)
    yield {"type": "agent_done", "stopped": stopped, "steps": steps, "seconds": seconds, "fallback": fallback}


def answer_contexts(repo_id: str, question: str, retrieved: list[RetrievedChunk], contexts: list[RetrievedChunk],
                    is_deep: bool) -> tuple[list[RetrievedChunk], bool]:
    """The chunks for the answer and whether it is a deep one. contexts: what is left after the agent."""
    if contexts != retrieved:
        return contexts, True
    # Normal RAG chunks: the agent looks up callers itself.
    return add_callers(repo_id, question, contexts), is_deep


def final_text(answer: str, contexts: list[RetrievedChunk], repo_id: str, overview: bool = False) -> str:
    """The finished answer with its citations, file names and line breaks corrected."""
    sources = context_sources(contexts)
    known_files = set()
    for record in symbol_lookup._load_records(repo_id):
        known_files.add(record.get("file_path", ""))
    text = flag_unknown_files(fix_citations(answer, sources), known_files)
    text = fit_citations(text, sources)
    if overview:
        parts = []
        for c in contexts:
            if "overview" in c.sources and c.chunk_type == "code":
                parts.append(c)
        text = widen_part_citations(text, parts)
    return remove_br(text)


def _final_events(answer_text: str, sent_text: str, contexts: list[RetrievedChunk],
                  repo_id: str, confidence: float | None, overview: bool) -> list[dict]:
    """Return the replace and meta_update events the finished answer needs."""
    # Markers can be split across tokens, so citations are fixed on the full
    # text and sent once as a replacement (the UI and the saved message use it).
    fixed = final_text(answer_text, contexts, repo_id, overview)

    events = []
    if fixed != sent_text:
        events.append({"type": "replace", "text": fixed})
    # No badge on an answer that says the sources do not cover the question
    if confidence is not None and says_not_in_sources(fixed):
        events.append({"type": "meta_update", "confidence": None, "confidence_label": None})
    return events


def _log_timings(timings: dict[str, float], started: float) -> None:
    """Log the total time and the seconds spent in each stage."""
    stages = ["standalone", "decompose", "embed", "dense", "bm25", "rerank", "expand",
              "agent", "llm_first_token", "llm_total"]
    parts = []
    for stage in stages:
        parts.append(f"{stage}={timings.get(stage, 0.0):.1f}")
    logger.info("timing total=%.1fs %s", time.perf_counter() - started, " ".join(parts))


def _error_events(text: str) -> list[dict]:
    """Return the error event and the done event that closes the stream."""
    return [{"type": "error", "content": text}, {"type": "done"}]


async def astream_answer_question(repo_id: str, question: str, final_k: int | None = None,
                                  conversation_history: list[dict] | None = None, mode: str = "rag"):
    """Yield status, agent_step, agent_done, error, rate_limit, meta, token, replace, meta_update
    and done events. In mode "agent" the agent looks for more code after the normal retrieval."""
    search_question = question
    t_start = time.perf_counter()
    timings: dict[str, float] = {}   # stage -> seconds, logged at the end
    try:
        # Step 1: follow-ups ("which agent uses it?") are searched as standalone questions.
        if conversation_history:
            t = time.perf_counter()
            search_question = await asyncio.to_thread(
                query_rewriter.standalone_question, question, conversation_history,
            )
            timings["standalone"] = time.perf_counter() - t

        # Step 2: wait for retrieval. It can take 30–90 s when embedding retries fire, and
        # proxies drop a connection silent for 60 s, so a status event goes out every 15 s.
        logger.info("Stream retrieval start | repo=%s | question=%.80s", repo_id, search_question)
        task = asyncio.create_task(
            asyncio.to_thread(retrieve, repo_id, search_question, final_k,
                              timings=timings)
        )
        contexts = None
        time_left = _RETRIEVAL_TIMEOUT
        while time_left > 0:
            done, _ = await asyncio.wait({task}, timeout=min(_KEEPALIVE_INTERVAL, time_left))
            if done:
                contexts = task.result()
                break
            time_left -= _KEEPALIVE_INTERVAL
            yield {"type": "status", "content": "Retrieving…"}
        if contexts is None:
            task.cancel()
            raise asyncio.TimeoutError()
        logger.info("Stream retrieval done  | repo=%s | chunks=%d", repo_id, len(contexts))
    except asyncio.TimeoutError:
        logger.error("Retrieval timed out after %.0fs for repo %s", _RETRIEVAL_TIMEOUT, repo_id)
        for event in _error_events(
            f"Searching the code took longer than {_RETRIEVAL_TIMEOUT:.0f} s, usually because the "
            "embedding or LLM service is rate-limited. Please try again in a minute."
        ):
            yield event
        return
    except RepoNotReadyError:
        raise
    except Exception as exc:
        logger.error("Retrieval failed in stream: %s", exc, exc_info=True)
        for event in _error_events(friendly_error(exc)):
            yield event
        return

    # Step 3: the agent follows the code from these chunks. Overviews already have the main code.
    is_overview = is_overview_question(question, _ensure_ready(repo_id))
    is_deep = is_deep_question(question)
    retrieved = list(contexts)
    if mode == "agent" and not is_overview:
        t = time.perf_counter()
        async for event in _agent_events(repo_id, search_question, contexts):
            yield event
        timings["agent"] = time.perf_counter() - t
    contexts, is_deep = await asyncio.to_thread(
        answer_contexts, repo_id, search_question, retrieved, contexts, is_deep)

    # Step 4: send the sources first, so the UI can show them while the answer is written.
    meta = _meta_event(contexts, question, search_question, is_overview)
    confidence = meta["confidence"]
    yield meta

    # Step 5: stream the answer from the LLM.
    repo_map = _get_repo_map(repo_id)
    logger.info("LLM stream start | repo=%s | synthesis=%s | deep=%s | contexts=%d | repo_map=%s",
                repo_id, is_overview, is_deep, len(contexts), "yes" if repo_map else "no")

    # Two lists because a retry can resend tokens; the saved answer must come
    # only from the attempt that finished.
    sent: list[str] = []     # every token sent to the client
    answer: list[str] = []   # tokens of the attempt that produced the answer
    focus = focus_names(search_question)
    flow = []
    if is_overview:
        links = await asyncio.to_thread(part_links, repo_id, contexts)
        for link in links:
            focus.append(link["text"])
        flow = call_flow(links)
    t_llm = time.perf_counter()
    for attempt in range(2):
        answer = []
        try:
            async for token in groq_client.astream_answer(
                question, contexts, synthesis_mode=is_overview, deep_mode=is_deep,
                conversation_history=conversation_history, repo_map=repo_map,
                focus=focus, flow=flow,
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
            for event in _error_events(friendly_error(exc)):
                yield event
            return

    timings["llm_total"] = time.perf_counter() - t_llm
    logger.info("LLM stream done | repo=%s | tokens_streamed=%d", repo_id, len(sent))
    _log_timings(timings, t_start)

    # Step 6: corrections that need the full answer text, then done.
    for event in _final_events("".join(answer), "".join(sent), contexts, repo_id, confidence,
                               is_overview):
        yield event
    yield {"type": "done"}
