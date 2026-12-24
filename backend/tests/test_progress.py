from concurrent.futures import ThreadPoolExecutor

import pytest

from app.ingestion import progress
from app.retrieval import embedder
from app.user_errors import UserFacingError


def test_events_from_worker_thread_are_drained_in_order():
    def work():
        progress.emit("t1", "clone", "start")
        progress.emit("t1", "clone", "done", "ok")

    with ThreadPoolExecutor(1) as pool:
        pool.submit(work).result()
    events = progress.drain("t1")
    assert events == [
        {"step": "clone", "state": "start", "msg": ""},
        {"step": "clone", "state": "done", "msg": "ok"},
    ]
    progress.cleanup("t1")


def test_drain_on_empty_queue_returns_empty_list():
    assert progress.drain("t2") == []
    progress.cleanup("t2")


def test_drain_on_unknown_repo_creates_no_queue():
    assert progress.drain("t4") == []
    assert "t4" not in progress._queues


def test_cleanup_removes_the_queue():
    progress.emit("t3", "parse", "start")
    progress.cleanup("t3")
    assert "t3" not in progress._queues


def test_emit_adds_a_sample_only_when_there_is_one():
    progress.emit("s1", "embed", "progress", sample={"done": 128, "total": 300})
    progress.emit("s1", "parse", "done", "1 files", sample=None)
    progress.emit("s1", "chunk", "done", sample={})
    assert progress.drain("s1") == [
        {"step": "embed", "state": "progress", "msg": "", "sample": {"done": 128, "total": 300}},
        {"step": "parse", "state": "done", "msg": "1 files"},
        {"step": "chunk", "state": "done", "msg": ""},
    ]
    progress.cleanup("s1")


def test_embed_texts_calls_back_after_each_batch(monkeypatch):
    class Model:
        def encode(self, texts, batch_label=""):
            return [[1.0]] * len(texts)

    monkeypatch.setattr(embedder, "_get_model", lambda: (Model(), "api:m"))
    monkeypatch.setattr(embedder, "_API_BATCH_SIZE", 2)
    seen = []
    vectors = embedder.embed_texts(["a", "b", "c", "d", "e"], on_batch=lambda done, total: seen.append((done, total)))
    assert len(vectors) == 5
    assert seen == [(2, 5), (4, 5), (5, 5)]
    assert len(embedder.embed_texts(["a"])) == 1       # the callback is optional


def test_a_failed_batch_gives_no_callback(monkeypatch):
    class Model:
        def encode(self, texts, batch_label=""):
            raise RuntimeError("down")

    monkeypatch.setattr(embedder, "_get_model", lambda: (Model(), "api:m"))
    seen = []
    with pytest.raises(UserFacingError, match="Embedding failed at batch 1 of 1"):
        embedder.embed_texts(["a"], on_batch=lambda done, total: seen.append(done))
    assert seen == []
