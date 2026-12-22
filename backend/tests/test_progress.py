from concurrent.futures import ThreadPoolExecutor

from app.ingestion import progress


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
