"""Index-time embeddings include the file path and symbol name.

A window of a long method ("Pregel.stream:2748-2810") has no hint of which
method it belongs to in its code alone. BM25 already indexes path + symbol.
"""

import inspect

import pytest
from sqlalchemy.exc import DataError

import app.db as db
from app.domain import Chunk
from app.services import film_service, ingestion_service
from app.user_errors import UserFacingError


def test_embedding_text_has_path_symbol_and_code():
    c = Chunk(id="1", repo_id="r", file_path="libs/lg/pregel/main.py", start_line=2748, end_line=2810,
              language="python", symbol="Pregel.stream:2748-2810", kind="block", code="while loop.tick():")
    text = ingestion_service._embedding_text(c)
    assert "libs/lg/pregel/main.py" in text and "Pregel.stream" in text and "while loop.tick():" in text


def test_both_ingestion_paths_embed_with_the_helper():
    src = inspect.getsource(ingestion_service)
    assert "embed_texts([c.code for c" not in src
    assert src.count("_embedding_text(chunk)") >= 2


def test_too_many_chunks_fails_before_embedding(monkeypatch):
    svc = ingestion_service
    statuses, embedded = [], []
    chunk = Chunk(id="1", repo_id="r1", file_path="a.py", start_line=1, end_line=2, language="python",
                  symbol="f", kind="function", code="def f(): ...")

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, model, repo_id):
            return type("R", (), {"git_url": "https://github.com/a/b"})()

        def scalar(self, stmt):
            return None

    monkeypatch.setattr(svc, "SessionLocal", FakeSession)
    monkeypatch.setattr(svc, "_set_status", lambda repo_id, **f: statuses.append(f))
    monkeypatch.setattr(svc.cloner, "clone_repo", lambda url, path: None)
    monkeypatch.setattr(svc.cloner, "cleanup_repo", lambda path: None)
    monkeypatch.setattr(svc.walker, "discover_source_files", lambda path: [])
    monkeypatch.setattr(svc.chunker, "chunk_repo", lambda files, repo_id: [chunk] * 4)
    monkeypatch.setattr(svc.embedder, "embed_texts", lambda texts, on_batch=None: embedded.append(texts))
    monkeypatch.setattr(svc.progress, "emit", lambda *a, **k: None)
    monkeypatch.setattr(svc.progress, "cleanup", lambda repo_id: None)
    monkeypatch.setattr(svc.get_settings(), "max_chunks", 3)

    svc.run_ingestion("r1")

    assert embedded == []
    assert statuses[-1] == {"status": "failed",
                            "error": "Repo is too large for this deployment: 4 chunks, limit 3."}


# ─── Re-indexing on the in-memory database ─────────────────────────────────────

KEPT = "Re-indexing failed, so the previous index is still in use. Reason: "


@pytest.fixture
def repo_dir(memory_db, monkeypatch, tmp_path):
    """Repo r1, indexed once from two files. No clone and no embedding call."""
    svc = ingestion_service
    source = tmp_path / "repos" / "r1"
    source.mkdir(parents=True)
    (source / "a.py").write_text("def one():\n    return two()\n\n\ndef two():\n    return 2\n")
    (source / "b.py").write_text("def three():\n    return 3\n")
    monkeypatch.setattr(svc.get_settings(), "data_dir", tmp_path)
    monkeypatch.setattr(svc.cloner, "clone_repo", lambda url, path: None)
    monkeypatch.setattr(svc.cloner, "cleanup_repo", lambda path: None)
    monkeypatch.setattr(svc, "_head_sha", lambda path: "sha")
    monkeypatch.setattr(svc.embedder, "embed_texts", lambda texts, on_batch=None: [[1.0] * db.EMBEDDING_DIM] * len(texts))
    with db.SessionLocal() as session:
        session.add(db.Repo(id="r1", user_id="u1", git_url="https://github.com/a/b", name="b"))
        session.commit()
    svc.run_ingestion("r1")
    assert _index()[:2] == ("ready", "")
    return source


def _index():
    """Status, error, counts, chunk symbols and call edges of r1."""
    with db.SessionLocal() as session:
        repo = session.get(db.Repo, "r1")
        symbols = []
        for row in session.query(db.ChunkRow).order_by(db.ChunkRow.symbol):
            symbols.append(row.symbol)
        edges = []
        for row in session.query(db.CallEdge):
            edges.append((row.caller_sym, row.callee_sym))
        return repo.status, repo.error, (repo.file_count, repo.chunk_count, repo.edge_count), symbols, edges


def _fail(*args, **kwargs):
    raise UserFacingError("Embedding failed.")


def test_reindex_replaces_the_old_index(repo_dir):
    assert _index() == ("ready", "", (2, 3, 1), ["one", "three", "two"], [("one", "two")])
    (repo_dir / "b.py").unlink()
    (repo_dir / "a.py").write_text("def two():\n    return four()\n\n\ndef four():\n    return 4\n")
    repo = ingestion_service.reindex_repo("r1")
    assert (repo["status"], repo["file_count"], repo["chunk_count"], repo["edge_count"]) == ("pending", 2, 3, 1)
    ingestion_service.run_ingestion("r1")
    assert _index() == ("ready", "", (1, 2, 1), ["four", "two"], [("two", "four")])


def test_the_film_is_kept_when_the_repo_is_ready(repo_dir):
    film = film_service.get("r1")
    assert [f["p"] for f in film["files"]] == ["a.py", "b.py"]
    assert [p["n"] for p in film["pieces"]] == ["one", "two", "three"]
    assert film["edges"] == [[0, 1, 1]]
    assert film_service._work == {}


def test_a_new_run_drops_the_old_film_and_a_failing_film_step_does_not_fail_it(repo_dir, monkeypatch):
    film_service._films["r1"]["old"] = True

    def broken(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(ingestion_service.film_service.film, "film_pieces", broken)
    ingestion_service.run_ingestion("r1")
    assert _index()[:2] == ("ready", "")
    film = film_service.get("r1")
    assert "old" not in film and "pieces" not in film and "files" in film


def test_deleting_a_repo_drops_its_film(repo_dir):
    assert ingestion_service.delete_repo("r1")
    assert film_service.get("r1") == {}


@pytest.mark.parametrize("module,name", [("embedder", "embed_texts"), ("call_graph", "persist_edges")])
def test_a_failed_reindex_keeps_the_old_index(repo_dir, monkeypatch, module, name):
    before = _index()
    (repo_dir / "a.py").write_text("def new():\n    return 1\n")
    monkeypatch.setattr(getattr(ingestion_service, module), name, _fail)
    ingestion_service.reindex_repo("r1")
    ingestion_service.run_ingestion("r1")
    assert _index() == ("ready", KEPT + "Embedding failed.") + before[2:]


def test_a_too_large_reindex_keeps_the_old_index(repo_dir, monkeypatch):
    before = _index()
    monkeypatch.setattr(ingestion_service.get_settings(), "max_chunks", 2)
    monkeypatch.setattr(ingestion_service.embedder, "embed_texts", lambda texts, on_batch=None: pytest.fail("embedded"))
    ingestion_service.run_ingestion("r1")
    error = KEPT + "Repo is too large for this deployment: 3 chunks, limit 2."
    assert _index() == ("ready", error) + before[2:]


def test_a_reindex_that_finds_no_files_keeps_the_old_index(repo_dir):
    before = _index()
    (repo_dir / "a.py").unlink()
    (repo_dir / "b.py").unlink()
    ingestion_service.run_ingestion("r1")
    assert _index() == ("ready", KEPT + "No supported source files / chunks found") + before[2:]


def test_a_failed_first_index_is_failed(repo_dir, monkeypatch):
    with db.SessionLocal() as session:
        session.query(db.ChunkRow).delete()
        session.commit()
    monkeypatch.setattr(ingestion_service.embedder, "embed_texts", _fail)
    ingestion_service.run_ingestion("r1")
    assert _index()[:2] == ("failed", "Embedding failed.")


def test_an_sql_error_shows_no_sql(repo_dir, monkeypatch, caplog):
    def broken(*args):
        raise DataError("INSERT INTO call_edges (id) VALUES (1)", {}, Exception("value too long"))

    sent = []
    monkeypatch.setattr(ingestion_service.call_graph, "persist_edges", broken)
    monkeypatch.setattr(ingestion_service.progress, "emit", lambda *args, **kwargs: sent.append(args))
    ingestion_service.run_ingestion("r1")
    message = "Something went wrong while indexing. Please try again."
    assert _index()[:2] == ("ready", KEPT + message)
    assert sent[-1] == ("r1", "error", "error", message)
    assert "INSERT INTO call_edges" in caplog.text
