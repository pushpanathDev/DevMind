"""Retrieval accuracy eval: does the expected file appear in the top 6 chunks?

Runs the real retrieval pipeline (query_service.retrieve: hybrid dense/BM25
+ rerank + stitching) against an already-indexed repo. Expected locations are
fixed in the questions file, before running. Writes results as JSON.

Usage (from backend/):
    .venv/Scripts/python.exe scripts/eval_retrieval.py <questions.json> <repo_id> <user_id> [out.json]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TOP_K = 6

# Questions come from a JSON file, e.g. scripts/flask_questions.json (pallets/flask):
# {"questions": [{"id", "question", "expected_file", "symbol"}, ...]}


def main() -> None:
    questions_file, repo_id, user_id = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    out = Path(sys.argv[4]) if len(sys.argv) > 4 else None
    questions = json.loads(questions_file.read_text(encoding="utf-8"))["questions"]

    from app.services import query_service

    results = []
    for i, item in enumerate(questions, start=1):
        question, expected_file, symbol = item["question"], item["expected_file"], item["symbol"]
        t0 = time.monotonic()
        chunks = query_service.retrieve(repo_id, question, final_k=TOP_K)[:TOP_K]
        ms = int((time.monotonic() - t0) * 1000)
        files = []
        for c in chunks:
            files.append(c.file_path)
        rank = next((r for r, f in enumerate(files, start=1) if f == expected_file), None)
        top6 = []
        for c in chunks:
            top6.append(f"{c.file_path}:{c.symbol}")
        results.append({
            "n": i, "id": item["id"], "question": question, "expected_file": expected_file, "symbol": symbol,
            "hit": rank is not None, "rank": rank, "retrieval_ms": ms,
            "top6": top6,
        })
        print(f"{i:2d} {'HIT ' if rank else 'MISS'} rank={rank} {ms}ms  {expected_file}", flush=True)

    hits = sum(r["hit"] for r in results)
    print(f"\nHit rate @ top {TOP_K}: {hits}/{len(results)}")
    if out:
        out.write_text(json.dumps({"top_k": TOP_K, "hits": hits, "total": len(results),
                                   "results": results}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
