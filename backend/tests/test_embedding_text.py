"""Index-time embeddings include the file path and symbol name.

A window of a long method ("Pregel.stream:2748-2810") has no hint of which
method it belongs to in its code alone. BM25 already indexes path + symbol.
"""

import inspect

from app.domain import Chunk
from app.services import ingestion_service


def test_embedding_text_has_path_symbol_and_code():
    c = Chunk(id="1", repo_id="r", file_path="libs/lg/pregel/main.py", start_line=2748, end_line=2810,
              language="python", symbol="Pregel.stream:2748-2810", kind="block", code="while loop.tick():")
    text = ingestion_service._embedding_text(c)
    assert "libs/lg/pregel/main.py" in text and "Pregel.stream" in text and "while loop.tick():" in text


def test_both_ingestion_paths_embed_with_the_helper():
    src = inspect.getsource(ingestion_service)
    assert "embed_texts([c.code for c" not in src
    assert src.count("_embedding_text(c)") >= 2


def test_too_many_chunks_fails_before_embedding(monkeypatch):
    svc = ingestion_service
    statuses, embedded = [], []

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, model, repo_id):
            return type("R", (), {"git_url": "https://github.com/a/b"})()

    monkeypatch.setattr(svc, "SessionLocal", FakeSession)
    monkeypatch.setattr(svc, "_set_status", lambda repo_id, **f: statuses.append(f))
    monkeypatch.setattr(svc.chunk_store, "delete_chunks", lambda repo_id: None)
    monkeypatch.setattr(svc.cloner, "clone_repo", lambda url, path: None)
    monkeypatch.setattr(svc.cloner, "cleanup_repo", lambda path: None)
    monkeypatch.setattr(svc.walker, "discover_source_files", lambda path: [])
    monkeypatch.setattr(svc.chunker, "chunk_repo", lambda files, repo_id: ["c"] * 4)
    monkeypatch.setattr(svc.embedder, "embed_texts", lambda texts: embedded.append(texts))
    monkeypatch.setattr(svc.prog, "emit", lambda *a: None)
    monkeypatch.setattr(svc.prog, "cleanup", lambda repo_id: None)
    monkeypatch.setattr(svc.get_settings(), "max_chunks", 3)

    svc.run_ingestion("r1")

    assert embedded == []
    assert statuses[-1] == {"status": "failed",
                            "error": "Repo is too large for this deployment: 4 chunks, limit 3."}
