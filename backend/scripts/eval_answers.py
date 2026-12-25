"""Answer check: does the final answer cite the expected file, contain the must_include
strings, refuse when it should, and how many flags were added?

Runs the real answer path (query_service.astream_answer_question: retrieve, prompt,
model call, citation fix, unknown file/name flags) against already-indexed repos,
for the chosen question ids only. Writes all records, with answer text, as JSON
after every question, so a stopped run keeps what it collected.

Usage (from backend/):
    .venv/Scripts/python.exe scripts/eval_answers.py <questions.json> <repo_id|auto> <user_id> <ids comma-separated|all> [out.json]

With "auto", each question's "repo" field is matched (case-insensitive) against the
last path part of the git url of the user's repos.
"""

from __future__ import annotations

import asyncio
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

FLAG = "(not found in this repo)"  # added by flag_unknown_files

# An answer counts as refused when it contains one of these (lowercase). The first is
# the canned _INSUFFICIENT_CONTEXT_MESSAGE; the rest are how the model says
# "not in the repo / provided code" (system prompt rule 1).
REFUSAL_PHRASES = [
    "i couldn't answer this reliably",
    "not in the retrieved code",
    "not in the provided",
    "not in the sources",
    "not in the repo",
    "not in this repo",
    "not found in the retrieved",
    "not found in the provided",
    "not present in the",
    "does not appear in the",
    "doesn't appear in the",
    "is not in the",
    "isn't in the",
    "no evidence",
    "no mention of",
    "not mentioned in",
    "does not contain any",
    "doesn't contain any",
    "do not contain any",
    "don't contain any",
]


def repo_ids_of(user_id: str) -> dict[str, str]:
    """{repo name in lower case: repo id} for the repos of a user."""
    from app.db import Repo, SessionLocal

    repo_ids = {}
    with SessionLocal() as session:
        for repo in session.query(Repo).filter(Repo.user_id == user_id).all():
            name = repo.git_url.rstrip("/").split("/")[-1].removesuffix(".git").lower()
            repo_ids[name] = repo.id
    return repo_ids


async def ask(repo_id: str, question: str) -> dict:
    """The answer to one question as the user sees it at the end of the stream."""
    from app.services import query_service

    result = {"answer": "", "error": None, "rate_limited": False, "confidence": None,
              "confidence_label": None, "context_chunks": 0}
    tokens = []
    replaced = None
    async for event in query_service.astream_answer_question(repo_id, question):
        if event["type"] == "meta":
            result["confidence"] = event["confidence"]
            result["confidence_label"] = event["confidence_label"]
            result["context_chunks"] = len(event["contexts"])
        elif event["type"] == "meta_update":
            result["confidence_label"] = event["confidence_label"]   # None: the badge is hidden
        elif event["type"] == "token":
            tokens.append(event["text"])
        elif event["type"] == "replace":
            replaced = event["text"]
        elif event["type"] in ("error", "rate_limit"):
            result["error"] = event["content"]
            if event["type"] == "rate_limit" or "rate-limited right now" in event["content"]:
                result["rate_limited"] = True
    if replaced is None:
        result["answer"] = "".join(tokens)
    else:
        result["answer"] = replaced
    return result


def grade(item: dict, answer: str) -> tuple[dict, list[str]]:
    """The grades of one answer, and the refusal phrases found in it."""
    from app.llm.citations import FILE_LOCATION_PATTERN

    answer_lower = answer.lower()
    expected = item["expected_file"]
    cites = None      # negatives have no expected file
    if expected:
        cites = expected in answer or expected.split("/")[-1] in answer
    must = item.get("must_include", [])
    must_hits = []
    for text in must:
        if text.lower() in answer_lower:
            must_hits.append(text)
    refusals = []
    for phrase in REFUSAL_PHRASES:
        if phrase in answer_lower:
            refusals.append(phrase)
    cited_files = set()
    for match in re.finditer(FILE_LOCATION_PATTERN, answer):
        cited_files.add(match.group(1))
    grades = {
        "cites_expected": cites, "must_hits": must_hits, "must_count": f"{len(must_hits)}/{len(must)}",
        "must_complete": bool(must) and len(must_hits) == len(must), "refused": bool(refusals),
        "flags": answer.count(FLAG), "cited_files": sorted(cited_files),
    }
    return grades, refusals


def print_result(result: dict, refusals: list[str]) -> None:
    """One line for a graded answer."""
    cites_text = "no"
    if result["cites_expected"] is None:
        cites_text = "-"
    elif result["cites_expected"]:
        cites_text = "yes"
    refused_text = "no"
    if refusals:
        refused_text = f"yes {refusals}"
    line = (f"{result['id']} {result['kind']} cites={cites_text} must={result['must_count']} "
            f"refused={refused_text} flags={result['flags']} "
            f"confidence={result['confidence']} {result['seconds']}s")
    if result["error"]:
        line += f" ERROR {result['error']}"
    print(line, flush=True)


def print_table(results: list[dict]) -> dict:
    """Print one row per kind of question; return the same numbers for the JSON file."""
    print(f"\n{'kind':<10}{'count':>6}{'cites':>7}{'must':>6}{'refused':>9}{'flags>0':>9}{'med s':>7}")
    summary = {}
    for kind in ("specific", "flow", "overview", "negative", None):
        count = 0
        cited = 0
        complete = 0
        refused = 0
        flagged = 0
        seconds = []
        for result in results:
            if result["kind"] != kind:
                continue
            count += 1
            seconds.append(result["seconds"])
            if result["cites_expected"]:
                cited += 1
            if result["must_complete"]:
                complete += 1
            if result["refused"]:
                refused += 1
            if result["flags"] > 0:
                flagged += 1
        if count == 0:
            continue
        median = statistics.median(seconds)
        summary[str(kind)] = {"count": count, "cites": cited, "must_complete": complete,
                              "refused": refused, "flags_gt_0": flagged, "median_seconds": median}
        print(f"{str(kind):<10}{count:>6}{cited:>7}{complete:>6}{refused:>9}{flagged:>9}{median:>7.1f}")
    return summary


async def main() -> None:
    questions_file, repo_arg, user_id = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    ids = sys.argv[4].split(",")
    out = Path(sys.argv[5]) if len(sys.argv) > 5 else None
    questions = []
    for item in json.loads(questions_file.read_text(encoding="utf-8"))["questions"]:
        if ids == ["all"] or item["id"] in ids:
            questions.append(item)
    repo_ids = {}
    if repo_arg == "auto":
        repo_ids = repo_ids_of(user_id)

    results = []
    stopped = None
    missing = []      # ids without an answer after a rate limit
    for item in questions:
        if stopped:
            missing.append(item["id"])
            continue
        repo_id = repo_ids[item["repo"].lower()] if repo_arg == "auto" else repo_arg
        started = time.monotonic()
        reply = await ask(repo_id, item["question"])
        seconds = round(time.monotonic() - started, 1)
        if reply["rate_limited"]:
            stopped = f"{item['id']}: {reply['error']}"
            missing.append(item["id"])
            continue

        grades, refusals = grade(item, reply["answer"])
        result = {"id": item["id"], "repo": item.get("repo"), "kind": item.get("kind"),
                  "question": item["question"], "expected_file": item["expected_file"]}
        result.update(grades)
        result.update({"confidence": reply["confidence"], "confidence_label": reply["confidence_label"],
                       "context_chunks": reply["context_chunks"], "seconds": seconds,
                       "error": reply["error"], "answer": reply["answer"]})
        results.append(result)
        print_result(result, refusals)
        if out:
            out.write_text(json.dumps({"results": results}, indent=2), encoding="utf-8")

    summary = print_table(results)
    cited = 0
    flags = 0
    for result in results:
        if result["cites_expected"]:
            cited += 1
        flags += result["flags"]
    print(f"\nCite expected file: {cited}/{len(results)}   Total flags: {flags}")
    if stopped:
        print(f"Stopped on rate limit at {stopped}")
        print(f"Missing ids: {','.join(missing)}")
    if out:
        out.write_text(json.dumps({"cited": cited, "total": len(results), "flags": flags,
                                   "summary": summary, "stopped": stopped, "missing": missing,
                                   "results": results}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
