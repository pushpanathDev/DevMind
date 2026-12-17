"""Chunk storage on Postgres: dense search with pgvector, BM25 in memory.

Rows live in the chunks table. The BM25 index is built per repo from its rows
on first use and kept in memory with the records. Identifiers are tokenized
with camelCase and snake_case split, so ``rateLimit`` matches ``rate_limit``.
"""

from __future__ import annotations

import re
import threading

from sqlalchemy import delete, select

from ..db import ChunkRow, SessionLocal
from ..domain import Chunk, RetrievedChunk

# Render free has 512 MB: keep records and BM25 for at most this many repos.
MAX_CACHED_REPOS = 2
BATCH = 500

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
_CAMEL_RE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[0-9]+")

_records: dict[str, list[dict]] = {}
_indexes: dict[str, object] = {}
_versions: dict[str, int] = {}
# Parallel searches on a cold cache must load the rows and build BM25 only once.
_lock = threading.Lock()

_COLUMNS = (
    ChunkRow.id, ChunkRow.repo_id, ChunkRow.file_path, ChunkRow.start_line,
    ChunkRow.end_line, ChunkRow.language, ChunkRow.symbol, ChunkRow.kind,
    ChunkRow.code, ChunkRow.chunk_type,
)


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        tokens.append(raw.lower())
        parts = _CAMEL_RE.findall(raw)
        if len(parts) > 1:
            tokens.extend(p.lower() for p in parts)
    return tokens


def add_chunks(repo_id: str, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
    with SessionLocal() as session:
        for start in range(0, len(chunks), BATCH):
            rows = []
            for c, e in zip(chunks[start:start + BATCH], embeddings[start:start + BATCH]):
                rows.append(ChunkRow(
                    repo_id=repo_id, id=c.id, file_path=c.file_path,
                    start_line=c.start_line, end_line=c.end_line, language=c.language,
                    symbol=c.symbol, kind=c.kind, chunk_type=c.chunk_type,
                    code=c.code, embedding=list(e),
                ))
            session.add_all(rows)
            session.flush()
        session.commit()
    forget(repo_id)


def delete_chunks(repo_id: str) -> None:
    with SessionLocal() as session:
        session.execute(delete(ChunkRow).where(ChunkRow.repo_id == repo_id))
        session.commit()
    forget(repo_id)


def _dense(repo_id: str, query_vec: list[float], k: int, filters: list) -> list[RetrievedChunk]:
    distance = ChunkRow.embedding.cosine_distance(query_vec).label("distance")
    stmt = select(*_COLUMNS, distance).where(ChunkRow.repo_id == repo_id, *filters).order_by(distance).limit(k)
    with SessionLocal() as session:
        rows = session.execute(stmt).all()
    out: list[RetrievedChunk] = []
    for row in rows:
        rec = dict(row._mapping)
        out.append(RetrievedChunk.from_record(rec, score=1.0 - float(rec["distance"]), source="dense"))
    return out


def dense(repo_id: str, query_vec: list[float], k: int, exclude_tests: bool = False) -> list[RetrievedChunk]:
    filters = [ChunkRow.chunk_type != "test"] if exclude_tests else []
    return _dense(repo_id, query_vec, k, filters)


def dense_in_file(repo_id: str, query_vec: list[float], file_path: str, k: int = 1) -> list[RetrievedChunk]:
    """Best code chunks inside one file (no generated code, no tests)."""
    filters = [ChunkRow.file_path == file_path, ChunkRow.chunk_type.not_in(["generated", "test"])]
    return _dense(repo_id, query_vec, k, filters)


def load_records(repo_id: str) -> list[dict]:
    """All chunks of a repo as Chunk.to_record() dicts, cached per repo."""
    records = _records.get(repo_id)
    if records is not None:
        return records
    with _lock:
        records = _records.get(repo_id)
        if records is not None:
            return records
        stmt = select(*_COLUMNS).where(ChunkRow.repo_id == repo_id).order_by(ChunkRow.file_path, ChunkRow.start_line)
        with SessionLocal() as session:
            records = [dict(row._mapping) for row in session.execute(stmt)]
        # Evict the oldest repo when full.
        while len(_records) >= MAX_CACHED_REPOS:
            oldest = next(iter(_records))
            _records.pop(oldest, None)
            _indexes.pop(oldest, None)
        _records[repo_id] = records
    return records


def bm25(repo_id: str, text: str, k: int, exclude_tests: bool = False) -> list[RetrievedChunk]:
    records = load_records(repo_id)
    if not records:
        return []
    tokens = tokenize(text)
    if not tokens:
        return []

    # Reuse the index only if it was built from these same records.
    index = _indexes.get(repo_id) if _records.get(repo_id) is records else None
    if index is None:
        with _lock:
            index = _indexes.get(repo_id) if _records.get(repo_id) is records else None
            if index is None:
                from rank_bm25 import BM25Okapi

                corpus = []
                for r in records:
                    corpus.append(tokenize(f"{r['symbol']} {r['kind']} {r['file_path']} {r['code']}"))
                index = BM25Okapi(corpus)
                if _records.get(repo_id) is records:
                    _indexes[repo_id] = index

    scores = index.get_scores(tokens)
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)

    out: list[RetrievedChunk] = []
    for i in ranked:
        if len(out) >= k or scores[i] <= 0:
            break
        if exclude_tests and records[i].get("chunk_type") == "test":
            continue
        out.append(RetrievedChunk.from_record(records[i], score=float(scores[i]), source="bm25"))
    return out


def forget(repo_id: str) -> None:
    _records.pop(repo_id, None)
    _indexes.pop(repo_id, None)
    _versions[repo_id] = _versions.get(repo_id, 0) + 1


def version(repo_id: str) -> int:
    return _versions.get(repo_id, 0)
