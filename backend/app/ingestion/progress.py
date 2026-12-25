"""A queue of progress events per repo that is being indexed.

run_ingestion() runs in a thread and puts its step events into the queue
(queue.Queue is safe between threads). The stream endpoint empties the queue
and sends the events to the browser, which shows the steps as they happen.

Steps (in order):
  clone  → parse  → chunk  → embed  → index

Each event is a plain dict:
  {"step": "clone", "state": "start" | "done" | "error", "msg": "..."}

An event may also carry "sample": real data from the repo for the animations.

The queue is created on first use and removed when the repo is ready or failed.
"""

from __future__ import annotations

import queue

# repo_id → queue of step-event dicts
_queues: dict[str, queue.Queue] = {}


def emit(repo_id: str, step: str, state: str, msg: str = "", sample: dict | None = None) -> None:
    """Emit a progress event from the ingestion thread."""
    event = {"step": step, "state": state, "msg": msg}
    if sample:
        event["sample"] = sample
    _queues.setdefault(repo_id, queue.Queue()).put_nowait(event)


def drain(repo_id: str) -> list[dict]:
    """Take all events out of the queue of repo_id (used by the stream endpoint)."""
    q = _queues.get(repo_id)
    if q is None:
        return []
    events: list[dict] = []
    while True:
        try:
            events.append(q.get_nowait())
        except queue.Empty:
            break
    return events


def cleanup(repo_id: str) -> None:
    """Remove the queue once the repo is ready or failed."""
    _queues.pop(repo_id, None)
