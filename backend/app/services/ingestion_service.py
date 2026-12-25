"""Orchestrates ingestion: clone -> walk -> chunk -> embed -> replace the old index.

Routes stay thin; all the multi-step orchestration lives here. Status and
counts are written back to the database so the API can report progress.
"""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

from sqlalchemy import select

from ..config import get_settings
from ..db import ChunkRow, Repo, SessionLocal, new_id
from ..ingestion import call_graph, chunker, cloner, deduplicator, progress, repo_map, walker
from ..retrieval import chunk_store, embedder
from ..security import repo_name_from_url, validate_git_url
from ..user_errors import UserFacingError, friendly_error
from . import film_service, graph_service

logger = logging.getLogger("devmind.ingestion")


def _embedding_text(chunk) -> str:
    """Path and symbol first: a window of a long method has no hint of its name in the code."""
    return f"{chunk.file_path} {chunk.symbol}\n{chunk.code}"


def delete_repo(repo_id: str) -> bool:
    """Remove a repo from the database (its chunks cascade), memory and disk. False if it was already gone."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return False
        session.delete(repo)
        session.commit()

    chunk_store.forget(repo_id)
    graph_service.forget_main_parts(repo_id)
    film_service.forget(repo_id)
    call_graph.delete_call_graph(repo_id)
    cloner.cleanup_repo(get_settings().repos_dir / repo_id)
    logger.info("Deleted repo %s", repo_id)
    return True


def reindex_repo(repo_id: str) -> dict:
    """Set a repo to pending; the caller then runs run_ingestion. The old counts stay until it succeeds."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise KeyError(repo_id)
        repo.status = "pending"
        repo.error = ""
        session.commit()
        return repo.to_dict()


def create_repo(git_url: str, user_id: str) -> dict:
    """Validate the URL and create a pending repo row. Returns its dict."""
    safe_url = validate_git_url(git_url, get_settings().allowed_hosts)
    with SessionLocal() as session:
        repo = Repo(id=new_id(), user_id=user_id, git_url=safe_url, name=repo_name_from_url(safe_url), status="pending")
        session.add(repo)
        session.commit()
        return repo.to_dict()


def _set_status(repo_id: str, **fields) -> None:
    """Update Repo columns by keyword."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return
        for key, value in fields.items():
            setattr(repo, key, value)
        session.commit()


def _head_sha(repo_dir: Path) -> str | None:
    """The cloned commit's sha, or None if git fails."""
    result = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
        capture_output=True, text=True, timeout=10,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()[:40]


def _embed(repo_id: str, chunks: list) -> list:
    """One vector per chunk, with a progress event after each batch."""
    def on_batch(done: int, total: int) -> None:
        progress.emit(repo_id, "embed", "progress", sample={"done": done, "total": total})

    started = time.perf_counter()
    texts = []
    for chunk in chunks:
        texts.append(_embedding_text(chunk))
    embeddings = embedder.embed_texts(texts, on_batch=on_batch)
    logger.info("Embedded %d chunks for repo %s in %.2fs", len(chunks), repo_id, time.perf_counter() - started)
    return embeddings


def _save_index(repo_id: str, chunks: list, embeddings: list, edges: list[dict], file_count: int,
                commit_sha: str | None, repo_map_text: str) -> bool:
    """Replace the old index in one transaction; False if the repo was deleted while indexing."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            logger.warning("run_ingestion: repo %s was deleted while indexing", repo_id)
            return False
        chunk_store.replace_chunks(session, repo_id, chunks, embeddings)
        call_graph.persist_edges(session, repo_id, edges)
        repo.status = "ready"
        repo.file_count = file_count
        repo.chunk_count = len(chunks)
        repo.edge_count = len(edges)
        repo.last_commit_sha = commit_sha
        repo.repo_map = repo_map_text
        repo.error = ""
        # Before the commit: the status stream ends as soon as it sees "ready".
        progress.emit(repo_id, "index", "done", f"{len(edges)} call edges")
        session.commit()
    return True


def run_ingestion(repo_id: str) -> None:
    """Full pipeline for an existing repo row. Safe to run in a background task.

    The old index is replaced only at the end, in one transaction, so a failed
    re-index leaves it as it was.
    """
    settings = get_settings()
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            logger.warning("run_ingestion: repo %s not found", repo_id)
            return
        git_url = repo.git_url
        has_index = session.scalar(select(ChunkRow.id).where(ChunkRow.repo_id == repo_id).limit(1)) is not None

    _set_status(repo_id, status="indexing", error="")
    repo_dir = settings.repos_dir / repo_id

    # Only the cached copy, to free memory: the stored chunks stay.
    chunk_store.forget(repo_id)
    film_service.forget(repo_id)

    try:
        progress.emit(repo_id, "clone", "start")
        cloner.clone_repo(git_url, repo_dir)
        progress.emit(repo_id, "clone", "done")

        progress.emit(repo_id, "parse", "start")
        source_files = walker.discover_source_files(repo_dir)
        film_service.add(repo_id, "files", source_files)
        progress.emit(repo_id, "parse", "done", f"{len(source_files)} files")

        progress.emit(repo_id, "chunk", "start")
        chunks = chunker.chunk_repo(source_files, repo_id)
        film_service.add(repo_id, "pieces", chunks)
        progress.emit(repo_id, "chunk", "done", f"{len(chunks)} chunks")

        if len(chunks) > settings.max_chunks:
            raise UserFacingError(f"Repo is too large for this deployment: {len(chunks)} chunks, "
                                  f"limit {settings.max_chunks}.")

        if not chunks and has_index:
            raise UserFacingError("No supported source files / chunks found")

        if not chunks:
            _set_status(
                repo_id,
                status="ready",
                file_count=len(source_files),
                chunk_count=0,
                error="No supported source files / chunks found",
            )
            return

        repo_map_text = repo_map.build_repo_map(chunks)

        progress.emit(repo_id, "embed", "start")
        embeddings = _embed(repo_id, chunks)
        film_service.add(repo_id, "space", embeddings)
        progress.emit(repo_id, "embed", "done")

        chunks, embeddings = deduplicator.deduplicate(chunks, embeddings)

        progress.emit(repo_id, "index", "start")
        edges = call_graph.extract_edges(source_files, chunks, repo_id)
        film_service.add(repo_id, "calls", edges)
        commit_sha = _head_sha(repo_dir)
        if not _save_index(repo_id, chunks, embeddings, edges, len(source_files), commit_sha, repo_map_text):
            film_service.forget(repo_id)
            return
        chunk_store.forget(repo_id)
        graph_service.forget_main_parts(repo_id)
        logger.info("Ingested repo %s: %d files, %d chunks, %d call edges",
                    repo_id, len(source_files), len(chunks), len(edges))
    except Exception as exc:  # noqa: BLE001
        logger.exception("Ingestion failed for %s", repo_id)
        reason = friendly_error(exc, "indexing")
        progress.emit(repo_id, "error", "error", reason)
        if has_index:
            _set_status(repo_id, status="ready",
                        error=f"Re-indexing failed, so the previous index is still in use. Reason: {reason}")
        else:
            _set_status(repo_id, status="failed", error=reason)
    finally:
        progress.cleanup(repo_id)
        film_service.finish(repo_id)
        if settings.delete_repo_after_index:
            cloner.cleanup_repo(repo_dir)
