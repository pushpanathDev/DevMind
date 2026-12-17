"""Chunk records are read from the database once per repo and kept in memory;
forget (called on every re-index or delete) makes the next load read again."""

import threading
import time
from types import SimpleNamespace

import rank_bm25

from app.retrieval import chunk_store
from app.services import symbol_lookup


def test_records_are_cached_until_forget(monkeypatch):
    reads = []
    rows = [[{"symbol": "a"}]]

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, stmt):
            reads.append(1)
            return [SimpleNamespace(_mapping=r) for r in rows[0]]

    monkeypatch.setattr(chunk_store, "SessionLocal", FakeSession)
    chunk_store.forget("r")
    try:
        assert symbol_lookup._load_records("r") == [{"symbol": "a"}]
        assert symbol_lookup._load_records("r") == [{"symbol": "a"}]
        assert len(reads) == 1

        rows[0] = [{"symbol": "b"}]          # re-index
        before = chunk_store.version("r")
        chunk_store.forget("r")
        assert chunk_store.version("r") > before
        assert symbol_lookup._load_records("r") == [{"symbol": "b"}]
        assert len(reads) == 2
    finally:
        chunk_store.forget("r")


def test_parallel_cold_searches_load_and_build_once(monkeypatch):
    reads = []
    builds = []

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, stmt):
            reads.append(1)
            time.sleep(0.05)
            return [SimpleNamespace(_mapping=_rec(1, "check", "def check(): rate_limit()"))]

    class FakeIndex:
        def __init__(self, corpus):
            builds.append(1)
            time.sleep(0.05)
            self.size = len(corpus)

        def get_scores(self, tokens):
            return [1.0] * self.size

    monkeypatch.setattr(chunk_store, "SessionLocal", FakeSession)
    monkeypatch.setattr(rank_bm25, "BM25Okapi", FakeIndex)
    chunk_store.forget("r")
    start = threading.Barrier(4)

    def search():
        start.wait()
        chunk_store.bm25("r", "rate_limit", 5)

    threads = [threading.Thread(target=search) for _ in range(4)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(reads) == 1
        assert len(builds) == 1
    finally:
        chunk_store.forget("r")


def _rec(i, symbol, code, chunk_type="code"):
    return {"id": str(i), "repo_id": "r", "file_path": f"pkg/m{i}.py", "start_line": 1, "end_line": 5,
            "language": "python", "symbol": symbol, "kind": "function", "code": code, "chunk_type": chunk_type}


def test_bm25_ranks_the_matching_chunk_first(monkeypatch):
    records = [
        _rec(1, "send", "def send(msg):\n    queue.put(msg)"),
        _rec(2, "check", "def check(user):\n    return rate_limit(user) and rate_limit(user.org)"),
        _rec(3, "test_check", "def test_check():\n    assert rate_limit(u)", "test"),
        _rec(4, "load", "def load(path):\n    return open(path).read()"),
        _rec(5, "save", "def save(path, data):\n    write(path, data)"),
    ]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    hits = chunk_store.bm25("r", "rate_limit", 5)
    assert [h.symbol for h in hits] == ["check", "test_check"]
    hits = chunk_store.bm25("r", "rate_limit", 5, exclude_tests=True)
    assert [h.symbol for h in hits] == ["check"]
