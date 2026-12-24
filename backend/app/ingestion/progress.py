"""Lightweight in-process ingestion progress bus.

During a run_ingestion() call the pipeline emits step events into a per-repo
queue.Queue (thread-safe, no event loop needed). The SSE stream endpoint drains
that queue and forwards events to the browser so the UI can advance the
pipeline step animation in real time.

Steps (in order):
  clone  → parse  → chunk  → embed  → index

Each event is a plain dict:
  {"step": "clone", "state": "start" | "done" | "error", "msg": "..."}

An event may also carry "sample": real data from the repo for the animations
(see ingestion/samples.py). The other fields stay the same.

The queue is created on first use and cleaned up when the repo reaches a
terminal state (ready | failed).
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
    """Return all events currently queued for repo_id (used by the SSE endpoint)."""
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
    """Remove the queue once the repo reaches a terminal state."""
    _queues.pop(repo_id, None)
