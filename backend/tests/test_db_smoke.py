"""Smoke test of chunk_store on a real Postgres, inside a throwaway schema.

The schema fixture (tests/conftest.py) makes test_<8 hex> with a separate connection and drops it in
teardown. The app is pointed at it with schema_translate_map, not search_path
(the Supabase transaction pooler does not keep session settings).
"""

from dataclasses import asdict

import pytest
from sqlalchemy import delete, func, select

import app.db as db
from app.domain import Chunk
from app.retrieval import chunk_store

pytestmark = pytest.mark.db


def _vector(i: int) -> list[float]:
    vec = [0.0] * db.EMBEDDING_DIM
    vec[i] = 1.0
    return vec


def test_chunk_store_on_a_throwaway_schema(schema):
    user = db.User(github_id="smoke-" + schema, email=schema + "@example.com", name="smoke")
    with db.SessionLocal() as session:
        session.add(user)
        session.flush()
        repo = db.Repo(user_id=user.id, git_url="https://example.com/smoke.git", name="smoke")
        session.add(repo)
        session.commit()
        repo_id = repo.id

    chunks = [
        Chunk(id="a" * 16, repo_id=repo_id, file_path="app/core.py", start_line=1, end_line=2,
              language="python", symbol="compute_total", kind="function",
              code="def compute_total(items):\n    return sum(items)"),
        Chunk(id="b" * 16, repo_id=repo_id, file_path="tests/test_core.py", start_line=1, end_line=2,
              language="python", symbol="test_compute_total", kind="function",
              code="def test_compute_total():\n    assert compute_total([1]) == 1"),
        Chunk(id="c" * 16, repo_id=repo_id, file_path="app/render.py", start_line=1, end_line=2,
              language="python", symbol="render_page", kind="function",
              code="def render_page():\n    return zebra_banner()"),
    ]
    assert chunks[1].chunk_type == "test"
    with db.SessionLocal() as session:
        chunk_store.replace_chunks(session, repo_id, chunks, [_vector(0), _vector(1), _vector(2)])
        session.commit()

    query = _vector(1)
    query[2] = 0.3
    hits = chunk_store.dense(repo_id, query, k=3)
    assert [h.id for h in hits][:2] == ["b" * 16, "c" * 16]
    hits = chunk_store.dense(repo_id, query, k=3, exclude_tests=True)
    assert hits[0].id == "c" * 16
    assert "b" * 16 not in [h.id for h in hits]

    hits = chunk_store.bm25(repo_id, "zebra_banner", k=3)
    assert hits and hits[0].id == "c" * 16

    records = chunk_store.load_records(repo_id)
    assert len(records) == 3
    for rec in records:
        assert set(rec) == set(asdict(chunks[0]))

    with db.SessionLocal() as session:
        session.execute(delete(db.Repo).where(db.Repo.id == repo_id))
        session.commit()
        left = session.execute(select(func.count()).select_from(db.ChunkRow).where(db.ChunkRow.repo_id == repo_id)).scalar()
    assert left == 0
    chunk_store.forget(repo_id)
