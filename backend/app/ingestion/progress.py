"""Lightweight in-process ingestion progress bus.

During a run_ingestion() call the pipeline emits step events into a per-repo
asyncio.Queue.  The SSE stream endpoint drains that queue and forwards events
to the browser so the UI can advance the pipeline step animation in real time.

Steps (in order):
  clone  → parse  → chunk  → embed  → index

Each event is a plain dict:
  {"step": "clone", "state": "start" | "done" | "error", "msg": "..."}

The queue is created on first emit and cleaned up when the repo reaches a
terminal state (ready | failed).
"""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("devmind.ingestion.progress")

# repo_id → asyncio.Queue of step-event dicts
_queues: dict[str, asyncio.Queue] = {}


def _get_or_create(repo_id: str) -> asyncio.Queue:
    if repo_id not in _queues:
        _queues[repo_id] = asyncio.Queue(maxsize=64)
    return _queues[repo_id]


def emit(repo_id: str, step: str, state: str, msg: str = "") -> None:
    """
    Emit a progress event from a sync context (ingestion pipeline thread).

    Uses put_nowait so it never blocks; drops silently if the queue is full
    or there is no running event loop (background threads without an SSE
    consumer connected).
    """
    event = {"step": step, "state": state, "msg": msg}
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            q = _get_or_create(repo_id)
            loop.call_soon_threadsafe(q.put_nowait, event)
    except Exception:
        pass  # non-fatal — UI falls back to status polling


async def drain(repo_id: str, timeout: float = 0.5) -> list[dict]:
    """
    Non-blocking drain: return all events currently queued for repo_id.

    Used by the SSE endpoint each polling cycle.
    """
    q = _get_or_create(repo_id)
    events: list[dict] = []
    while True:
        try:
            events.append(q.get_nowait())
        except asyncio.QueueEmpty:
            break
    return events


def cleanup(repo_id: str) -> None:
    """Remove the queue once the repo reaches a terminal state."""
    _queues.pop(repo_id, None)
