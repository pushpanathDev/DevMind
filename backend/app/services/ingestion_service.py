"""Orchestrates ingestion: clone -> walk -> chunk -> embed/index -> persist.

Routes stay thin; all the multi-step orchestration lives here. Status and
counts are written back to the database so the API can report progress.
"""

from __future__ import annotations

import logging
import subprocess
import time

from ..config import get_settings
from ..db import Repo, SessionLocal, new_id
from ..ingestion import call_graph, chunker, cloner, deduplicator, progress as prog, repo_map as rmap, walker
from ..retrieval import chunk_store, embedder
from ..security import repo_name_from_url, validate_git_url

logger = logging.getLogger("devmind.ingestion")


def _embedding_text(c) -> str:
    """Path and symbol first: a window of a long method has no hint of its name in the code."""
    return f"{c.file_path} {c.symbol}\n{c.code}"


def delete_repo(repo_id: str) -> bool:
    """Remove a repo from the database (its chunks cascade), memory and disk. False if it was already gone."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return False
        session.delete(repo)
        session.commit()

    chunk_store.forget(repo_id)
    call_graph.delete_call_graph(repo_id)
    cloner.cleanup_repo(get_settings().repos_dir / repo_id)
    logger.info("Deleted repo %s", repo_id)
    return True


def reindex_repo(repo_id: str) -> dict:
    """Reset a repo to pending; the caller then runs run_ingestion (a fresh clone)."""
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise KeyError(repo_id)
        repo.status = "pending"
        repo.error = ""
        repo.chunk_count = 0
        repo.file_count = 0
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
            if hasattr(repo, key):
                setattr(repo, key, value)
        session.commit()


def run_ingestion(repo_id: str) -> None:
    """Full pipeline for an existing repo row. Safe to run in a background task."""
    settings = get_settings()
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            logger.warning("run_ingestion: repo %s not found", repo_id)
            return
        git_url = repo.git_url

    _set_status(repo_id, status="indexing", error="")
    repo_dir = settings.repos_dir / repo_id

    # Chunks from an earlier or interrupted run would collide: start clean.
    chunk_store.delete_chunks(repo_id)

    try:
        prog.emit(repo_id, "clone", "start")
        cloner.clone_repo(git_url, repo_dir)
        prog.emit(repo_id, "clone", "done")

        prog.emit(repo_id, "parse", "start")
        source_files = walker.discover_source_files(repo_dir)
        prog.emit(repo_id, "parse", "done", f"{len(source_files)} files")

        prog.emit(repo_id, "chunk", "start")
        chunks = chunker.chunk_repo(source_files, repo_id)
        prog.emit(repo_id, "chunk", "done", f"{len(chunks)} chunks")

        if len(chunks) > settings.max_chunks:
            error = (f"Repo is too large for this deployment: {len(chunks)} chunks, "
                     f"limit {settings.max_chunks}.")
            prog.emit(repo_id, "error", "error", error)
            _set_status(repo_id, status="failed", error=error)
            return

        if not chunks:
            _set_status(
                repo_id,
                status="ready",
                file_count=len(source_files),
                chunk_count=0,
                error="No supported source files / chunks found",
            )
            prog.cleanup(repo_id)
            return

        repo_map_text = rmap.build_repo_map(chunks)

        prog.emit(repo_id, "embed", "start")
        started = time.perf_counter()
        embeddings = embedder.embed_texts([_embedding_text(c) for c in chunks])
        logger.info("Embedded %d chunks for repo %s in %.2fs", len(chunks), repo_id, time.perf_counter() - started)
        prog.emit(repo_id, "embed", "done")

        # Drop chunks whose embeddings failed (None)
        pairs = [(c, e) for c, e in zip(chunks, embeddings) if e is not None]
        if len(pairs) < len(chunks):
            logger.warning("Dropping %d/%d chunks whose embeddings failed for repo %s",
                           len(chunks) - len(pairs), len(chunks), repo_id)
        chunks = [p[0] for p in pairs]
        embeddings = [p[1] for p in pairs]

        chunks, embeddings = deduplicator.deduplicate(chunks, embeddings)

        prog.emit(repo_id, "index", "start")
        chunk_store.add_chunks(repo_id, chunks, embeddings)
        edges = call_graph.extract_edges(source_files, chunks, repo_id)
        edge_count = call_graph.persist_edges(repo_id, edges)
        prog.emit(repo_id, "index", "done", f"{edge_count} call edges")

        # The commit sha stays None if git fails.
        sha_run = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        last_sha = sha_run.stdout.strip()[:40] if sha_run.returncode == 0 else None

        _set_status(
            repo_id,
            status="ready",
            file_count=len(source_files),
            chunk_count=len(chunks),
            edge_count=edge_count,
            last_commit_sha=last_sha,
            repo_map=repo_map_text,
            error="",
        )
        logger.info("Ingested repo %s: %d files, %d chunks, %d call edges",
                    repo_id, len(source_files), len(chunks), edge_count)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Ingestion failed for %s", repo_id)
        prog.emit(repo_id, "error", "error", str(exc)[:200])
        _set_status(repo_id, status="failed", error=str(exc)[:500])
    finally:
        prog.cleanup(repo_id)
        if settings.delete_repo_after_index:
            cloner.cleanup_repo(repo_dir)
