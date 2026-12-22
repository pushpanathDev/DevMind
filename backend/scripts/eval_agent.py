"""Agent against plain RAG on the multi-hop questions.

For each question the normal retrieval runs once. Plain RAG answers from those
chunks; the agent starts from them, follows the code, and answers from what it
returns. Both answers use the same model, prompt and settings. Results are saved
after every question and saved ids are skipped, so the run can be split in batches.

Usage (from backend/):
    .venv/Scripts/python.exe scripts/eval_agent.py <user_id> <ids comma-separated> <out.json>
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import time
from pathlib import Path

import groq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

QUESTIONS = Path(__file__).with_name("multihop_questions.json")
PAUSE_S = 20             # before every answer call: Groq per-minute limit
JINA_LIMIT = 600_000     # tokens, over all batches


def count_jina_tokens() -> tuple[list[int], list[int]]:
    """Read the usage field of every Jina response. Returns the token counts and the failed rerank codes."""
    from app.retrieval import embedder, reranker_api

    tokens = []
    failed = []
    urlopen = embedder.request.urlopen
    post = reranker_api.httpx.post

    def counting_urlopen(req, timeout):
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read()
        tokens.append(json.loads(body)["usage"]["total_tokens"])
        return io.BytesIO(body)

    def counting_post(*args, **kwargs):
        resp = post(*args, **kwargs)
        if resp.status_code == 200:
            tokens.append(resp.json()["usage"]["total_tokens"])
        else:
            failed.append(resp.status_code)
        return resp

    embedder.request.urlopen = counting_urlopen
    reranker_api.httpx.post = counting_post
    return tokens, failed


def shown_files(question: str, contexts: list, deep: bool) -> tuple[list[str], int]:
    """Files of the chunks that the real answer prompt shows, and how many chunks it shows."""
    from app.config import get_settings
    from app.llm.context import _build_messages

    messages, _ = _build_messages(question, contexts, False, get_settings(), deep_mode=deep)
    count = messages[-1]["content"].count("\n=== END SOURCE ")
    files = []
    for c in contexts[:count]:
        if c.file_path not in files:
            files.append(c.file_path)
    return files, count


async def write_answer(question: str, contexts: list, deep: bool) -> tuple[str, float]:
    """One answer from the normal answer path, and its seconds without the pause."""
    from app.llm import groq_client
    from app.llm.citations import fix_citations
    from app.llm.context import context_sources

    await asyncio.sleep(PAUSE_S)
    started = time.monotonic()
    parts = []
    async for token in groq_client.astream_answer(question, contexts, deep_mode=deep):
        parts.append(token)
    text = fix_citations("".join(parts), context_sources(contexts))
    return text, time.monotonic() - started


def side_record(item: dict, files: list[str], chunks: int, answer: str, seconds: float) -> dict:
    """What is stored for one side: coverage, terms, answer and time."""
    found_files = []
    for f in item["expected_files"]:
        if f in files:
            found_files.append(f)
    found_terms = []
    for term in item["must_terms"]:
        if term.lower() in answer.lower():
            found_terms.append(term)
    coverage = None      # negatives have no expected files
    if item["expected_files"]:
        coverage = round(len(found_files) / len(item["expected_files"]), 3)
    return {
        "coverage": coverage, "expected_found": found_files, "terms_found": found_terms,
        "files": files, "chunks_shown": chunks, "seconds": round(seconds, 1), "answer": answer,
    }


async def main() -> None:
    user_id, ids, out = sys.argv[1], sys.argv[2].split(","), Path(sys.argv[3])

    from app.agent import graph
    from app.db import Repo, SessionLocal
    from app.llm.groq_client import PoolExhaustedError
    from app.retrieval.question_kind import is_deep_question
    from app.services import query_service

    data = {"jina_tokens": 0, "results": []}
    if out.exists():
        data = json.loads(out.read_text(encoding="utf-8"))
    saved_ids = set()
    for r in data["results"]:
        saved_ids.add(r["id"])
    earlier_tokens = data["jina_tokens"]

    repo_ids = {}
    with SessionLocal() as session:
        for repo in session.query(Repo).filter(Repo.user_id == user_id).all():
            name = repo.git_url.rstrip("/").split("/")[-1].removesuffix(".git").lower()
            repo_ids[name] = repo.id

    tokens, failed = count_jina_tokens()

    def save() -> None:
        data["jina_tokens"] = earlier_tokens + sum(tokens)
        out.write_text(json.dumps(data, indent=2), encoding="utf-8")

    for item in json.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]:
        if item["id"] not in ids or item["id"] in saved_ids:
            continue
        if earlier_tokens + sum(tokens) >= JINA_LIMIT:
            print(f"STOPPED before {item['id']}: Jina token limit reached")
            break
        question = item["question"]
        repo_id = repo_ids[item["repo"]]
        deep = is_deep_question(question)
        tokens_before, failed_before = sum(tokens), len(failed)

        started = time.monotonic()
        initial = query_service.retrieve(repo_id, question)
        retrieval_s = time.monotonic() - started
        retrieval_tokens = sum(tokens) - tokens_before

        started = time.monotonic()
        result = graph.run_agent(repo_id, question, initial)
        agent_s = time.monotonic() - started
        if result.stopped == "rate_limited":
            print(f"STOPPED at {item['id']}: the agent ran out of Groq keys, not saved")
            break

        same = result.contexts == initial
        try:
            rag_answer, rag_answer_s = await write_answer(question, initial, deep)
            agent_answer, agent_answer_s = rag_answer, rag_answer_s
            if not same:
                agent_answer, agent_answer_s = await write_answer(question, result.contexts, deep)
        except (PoolExhaustedError, groq.RateLimitError) as exc:
            print(f"STOPPED at {item['id']}: Groq rate limit ({type(exc).__name__}), not saved")
            break

        rag_files, rag_chunks = shown_files(question, initial, deep)
        agent_files, agent_chunks = shown_files(question, result.contexts, deep)
        added = []
        for f in agent_files:
            if f not in rag_files:
                added.append(f)
        lost = []
        for f in rag_files:
            if f not in agent_files:
                lost.append(f)
        repeated = 0
        for step in result.steps:
            if step["result"] == graph.REPEATED:
                repeated += 1

        rag = side_record(item, rag_files, rag_chunks, rag_answer, retrieval_s + rag_answer_s)
        agent = side_record(item, agent_files, agent_chunks, agent_answer,
                            retrieval_s + agent_s + agent_answer_s)
        agent.update({
            "stopped": result.stopped, "steps": result.steps, "repeated_calls": repeated,
            "files_added": added, "files_lost": lost, "agent_seconds": round(agent_s, 1),
        })
        data["results"].append({
            "id": item["id"], "repo": item["repo"], "question": question,
            "negative": item.get("negative", False), "same_contexts": same,
            "retrieval_seconds": round(retrieval_s, 1), "retrieval_tokens": retrieval_tokens,
            "question_tokens": sum(tokens) - tokens_before, "rerank_failures": len(failed) - failed_before,
            "rag": rag, "agent": agent,
        })
        save()
        print(f"{item['id']} saved: stopped={result.stopped} steps={len(result.steps)} repeated={repeated} "
              f"same={same} tokens={sum(tokens) - tokens_before} rerank_failures={len(failed) - failed_before}",
              flush=True)

    save()
    print(f"Jina tokens so far: {data['jina_tokens']}")


if __name__ == "__main__":
    asyncio.run(main())
