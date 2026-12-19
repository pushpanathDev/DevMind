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


async def main() -> None:
    questions_file, repo_arg, user_id = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    ids = sys.argv[4].split(",")
    out = Path(sys.argv[5]) if len(sys.argv) > 5 else None
    questions = json.loads(questions_file.read_text(encoding="utf-8"))["questions"]
    if ids != ["all"]:
        picked = []
        for q in questions:
            if q["id"] in ids:
                picked.append(q)
        questions = picked

    from app.llm.citations import FILE_LOCATION_PATTERN
    from app.services import query_service

    repo_ids = {}
    if repo_arg == "auto":
        from app.db import Repo, SessionLocal

        with SessionLocal() as session:
            for repo in session.query(Repo).filter(Repo.user_id == user_id).all():
                name = repo.git_url.rstrip("/").split("/")[-1].removesuffix(".git").lower()
                repo_ids[name] = repo.id

    results = []
    stopped = None
    for item in questions:
        repo_id = repo_ids[item["repo"].lower()] if repo_arg == "auto" else repo_arg
        t0 = time.monotonic()
        tokens, replaced, confidence, error, rate_limited = [], None, None, None, False
        label, context_chunks = None, 0
        async for evt in query_service.astream_answer_question(repo_id, item["question"]):
            if evt["type"] == "meta":
                confidence = evt["confidence"]
                label = evt["confidence_label"]
                context_chunks = len(evt["contexts"])
            elif evt["type"] == "meta_update":
                label = evt["confidence_label"]   # None: the badge is hidden
            elif evt["type"] == "token":
                tokens.append(evt["text"])
            elif evt["type"] == "replace":
                replaced = evt["text"]
            elif evt["type"] in ("error", "rate_limit"):
                error = evt["content"]
                if evt["type"] == "rate_limit" or "rate-limited right now" in error:
                    rate_limited = True
        if rate_limited:
            stopped = f"{item['id']}: {error}"
            break

        answer = replaced if replaced is not None else "".join(tokens)
        low = answer.lower()
        expected = item["expected_file"]
        cites = None
        if expected:
            cites = expected in answer or expected.split("/")[-1] in answer
        must = item.get("must_include", [])
        must_hits = []
        for s in must:
            if s.lower() in low:
                must_hits.append(s)
        matched = []
        for p in REFUSAL_PHRASES:
            if p in low:
                matched.append(p)
        seconds = round(time.monotonic() - t0, 1)
        cited = set()
        for m in re.finditer(FILE_LOCATION_PATTERN, answer):
            cited.add(m.group(1))
        cited_files = sorted(cited)
        results.append({"id": item["id"], "repo": item.get("repo"), "kind": item.get("kind"),
                        "question": item["question"], "expected_file": expected,
                        "cites_expected": cites, "must_hits": must_hits,
                        "must_count": f"{len(must_hits)}/{len(must)}",
                        "must_complete": bool(must) and len(must_hits) == len(must), "refused": bool(matched),
                        "flags": answer.count(FLAG), "confidence": confidence,
                        "confidence_label": label, "cited_files": cited_files,
                        "context_chunks": context_chunks,
                        "seconds": seconds, "error": error, "answer": answer})
        cites_text = "-" if cites is None else ("yes" if cites else "no")
        print(f"{item['id']} {item.get('kind')} cites={cites_text} must={len(must_hits)}/{len(must)} "
              f"refused={'yes ' + str(matched) if matched else 'no'} flags={answer.count(FLAG)} "
              f"confidence={confidence} {seconds}s{' ERROR ' + error if error else ''}", flush=True)
        if out:
            out.write_text(json.dumps({"results": results}, indent=2), encoding="utf-8")

    done_ids = set()
    for r in results:
        done_ids.add(r["id"])
    missing = []
    for q in questions:
        if q["id"] not in done_ids:
            missing.append(q["id"])

    print(f"\n{'kind':<10}{'count':>6}{'cites':>7}{'must':>6}{'refused':>9}{'flags>0':>9}{'med s':>7}")
    summary = {}
    for kind in ("specific", "flow", "overview", "negative", None):
        rows = []
        for r in results:
            if r["kind"] == kind:
                rows.append(r)
        if not rows:
            continue
        cited = sum(1 for r in rows if r["cites_expected"])
        complete = sum(1 for r in rows if r["must_complete"])
        refused = sum(1 for r in rows if r["refused"])
        flagged = sum(1 for r in rows if r["flags"] > 0)
        median = statistics.median(r["seconds"] for r in rows)
        summary[str(kind)] = {"count": len(rows), "cites": cited, "must_complete": complete,
                              "refused": refused, "flags_gt_0": flagged, "median_seconds": median}
        print(f"{str(kind):<10}{len(rows):>6}{cited:>7}{complete:>6}{refused:>9}{flagged:>9}{median:>7.1f}")

    cited = sum(1 for r in results if r["cites_expected"])
    flags = sum(r["flags"] for r in results)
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
