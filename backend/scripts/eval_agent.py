"""Agent against plain RAG on the multi-hop questions.

For each question the normal retrieval runs once. Plain RAG answers from those
chunks, plus the callers a "what calls X" question asks for; the agent starts from them, follows the code, and answers from what it
returns. The chunks, the focus names and the final text come from the same functions as
in the app; an answer from chunks that the agent changed gets the longer output limit (deep_mode). Results are saved after every question and
saved ids are skipped, so the run can be split in batches.
An agent run that ends in rate_limited is saved too, with the chunks it returned.

Usage (from backend/):
    .venv/Scripts/python.exe scripts/eval_agent.py <questions.json> <user_id> <ids comma-separated> <out.json>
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

PAUSE_S = 20             # before every answer call: Groq per-minute limit
JINA_LIMIT = 250_000     # tokens, over all batches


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


def count_groq_tokens() -> list[int]:
    """Total tokens of every planner and select call that Groq answered."""
    from app.agent import graph

    tokens = []

    class CountingGroq(graph.ChatGroq):
        def _generate(self, *args, **kwargs):
            result = super()._generate(*args, **kwargs)
            tokens.append(result.llm_output["token_usage"]["total_tokens"])
            return result

    graph.ChatGroq = CountingGroq
    return tokens


def shown_chunks(question: str, contexts: list, deep: bool) -> list:
    """The chunks that the real answer prompt shows."""
    from app.config import get_settings
    from app.llm.context import _build_messages
    from app.retrieval.pinning import focus_names

    messages, _ = _build_messages(question, contexts, False, get_settings(), deep_mode=deep,
                                  focus=focus_names(question))
    return contexts[:messages[-1]["content"].count("\n=== END SOURCE ")]


async def write_answer(repo_id: str, question: str, contexts: list, deep: bool) -> tuple[str, float]:
    """One answer from the normal answer path, and its seconds without the pause."""
    from app.llm import groq_client
    from app.retrieval.pinning import focus_names
    from app.services import query_service

    await asyncio.sleep(PAUSE_S)
    started = time.monotonic()
    parts = []
    async for token in groq_client.astream_answer(question, contexts, deep_mode=deep,
                                                  focus=focus_names(question)):
        parts.append(token)
    seconds = time.monotonic() - started
    return query_service.final_text("".join(parts), contexts, repo_id), seconds


def side_record(item: dict, shown: list, answer: str, seconds: float) -> dict:
    """What is stored for one side: coverage, terms, chunks, answer and time."""
    files = []
    chunks = []
    for c in shown:
        chunks.append(f"{c.file_path}:{c.start_line}-{c.end_line}  {c.symbol}")
        if c.file_path not in files:
            files.append(c.file_path)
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
        "files": files, "chunks": chunks, "seconds": round(seconds, 1), "answer": answer,
    }


async def main() -> None:
    questions, user_id = Path(sys.argv[1]), sys.argv[2]
    ids, out = sys.argv[3].split(","), Path(sys.argv[4])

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
    groq_tokens = count_groq_tokens()

    def save() -> None:
        data["jina_tokens"] = earlier_tokens + sum(tokens)
        out.write_text(json.dumps(data, indent=2), encoding="utf-8")

    for item in json.loads(questions.read_text(encoding="utf-8"))["questions"]:
        if item["id"] not in ids or item["id"] in saved_ids:
            continue
        if earlier_tokens + sum(tokens) >= JINA_LIMIT:
            print(f"STOPPED before {item['id']}: Jina token limit reached")
            break
        question = item["question"]
        repo_id = repo_ids[item["repo"]]
        deep = is_deep_question(question)
        tokens_before, failed_before, groq_before = sum(tokens), len(failed), len(groq_tokens)

        started = time.monotonic()
        initial = query_service.retrieve(repo_id, question)
        retrieval_s = time.monotonic() - started
        retrieval_tokens = sum(tokens) - tokens_before

        started = time.monotonic()
        result = graph.run_agent(repo_id, question, initial)
        agent_s = time.monotonic() - started

        rag_contexts, rag_deep = query_service.answer_contexts(repo_id, question, initial, initial, deep)
        agent_contexts, agent_deep = query_service.answer_contexts(repo_id, question, initial, result.contexts, deep)
        try:
            rag_answer, rag_answer_s = await write_answer(repo_id, question, rag_contexts, rag_deep)
            agent_answer, agent_answer_s = await write_answer(repo_id, question, agent_contexts, agent_deep)
        except (PoolExhaustedError, groq.RateLimitError) as exc:
            print(f"STOPPED at {item['id']}: Groq rate limit ({type(exc).__name__}), not saved")
            break

        rag = side_record(item, shown_chunks(question, rag_contexts, rag_deep), rag_answer, retrieval_s + rag_answer_s)
        agent = side_record(item, shown_chunks(question, agent_contexts, agent_deep), agent_answer,
                            retrieval_s + agent_s + agent_answer_s)
        added = []
        for f in agent["files"]:
            if f not in rag["files"]:
                added.append(f)
        lost = []
        for f in rag["files"]:
            if f not in agent["files"]:
                lost.append(f)
        agent_calls = groq_tokens[groq_before:]
        agent.update({
            "stopped": result.stopped, "steps": result.steps,
            "files_added": added, "files_lost": lost, "agent_seconds": round(agent_s, 1),
            "groq_calls": len(agent_calls), "groq_tokens": sum(agent_calls),
        })
        data["results"].append({
            "id": item["id"], "repo": item["repo"], "question": question,
            "negative": item.get("negative", False), "same_contexts": result.contexts == initial,
            "retrieval_seconds": round(retrieval_s, 1), "retrieval_tokens": retrieval_tokens,
            "question_tokens": sum(tokens) - tokens_before, "rerank_failures": len(failed) - failed_before,
            "rag": rag, "agent": agent,
        })
        save()
        print(f"{item['id']} saved: stopped={result.stopped} steps={len(result.steps)} "
              f"groq={sum(agent_calls)} jina={sum(tokens) - tokens_before} "
              f"rerank_failures={len(failed) - failed_before}",
              flush=True)

    save()
    print(f"Jina tokens so far: {data['jina_tokens']}")


if __name__ == "__main__":
    asyncio.run(main())
