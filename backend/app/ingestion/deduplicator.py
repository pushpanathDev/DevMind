"""P2.3 — Semantic deduplication at index time.

Problem
───────
Window-based chunking with overlap creates redundant chunks.  A 60-line window
with 10-line overlap means 10 lines appear in two consecutive chunks.  For large
files chunked into many windows, the vector store ends up with many near-duplicate
embeddings.  This harms retrieval in two ways:

  1. The reranker wastes its budget scoring duplicates that all map to the same code.
  2. Dense search gets noisier as near-identical vectors pull results
     toward the same file region.

Solution
────────
Before storing chunks, compute pairwise cosine similarity between their
embeddings.  Drop any chunk whose cosine similarity to an *already-accepted* chunk
exceeds the threshold (default 0.92).

Cosine similarity with pre-normalised vectors is just the dot product, so this
is O(n²) dot products — fast even for 10,000 chunks with numpy.

Conservative design choices:
  - Threshold 0.92: strict enough to eliminate true duplicates, loose enough to
    preserve intentional re-declarations across files.
  - AST-chunked code (functions, classes) is never deduplicated — only window
    chunks where overlap is structural, not semantic.
  - Deduplication is per-repo and non-destructive: the original chunk list is
    unchanged if numpy is unavailable.
"""

from __future__ import annotations

import logging

from ..domain import Chunk

logger = logging.getLogger("devmind.ingestion.deduplicator")

_DEFAULT_THRESHOLD = 0.92
_WINDOW_KINDS = {"block", "window", "doc_window"}   # only window-split chunks


def deduplicate(
    chunks: list[Chunk],
    embeddings: list[list[float]],
    threshold: float = _DEFAULT_THRESHOLD,
) -> tuple[list[Chunk], list[list[float]]]:
    """Remove near-duplicate window chunks based on embedding cosine similarity.

    Only examines window-split chunks (kind in _WINDOW_KINDS).
    AST-chunked code (functions, classes, methods) is always preserved.

    Returns:
        (deduplicated_chunks, deduplicated_embeddings) — parallel lists,
        safe to pass directly to chunk_store.add_chunks().
    """
    if len(chunks) != len(embeddings):
        logger.warning("Chunk/embedding count mismatch — skipping deduplication")
        return chunks, embeddings

    try:
        import numpy as np
    except ImportError:
        logger.debug("numpy not available — skipping deduplication")
        return chunks, embeddings

    vecs = np.array(embeddings, dtype=np.float32)

    kept_indices: list[int] = []
    kept_vecs: list[np.ndarray] = []

    total_dropped = 0

    for i, (chunk, vec) in enumerate(zip(chunks, vecs)):
        # Always keep non-window chunks
        if chunk.kind not in _WINDOW_KINDS:
            kept_indices.append(i)
            kept_vecs.append(vec)
            continue

        if not kept_vecs:
            kept_indices.append(i)
            kept_vecs.append(vec)
            continue

        # Cosine similarity = dot product (vectors are already L2-normalised)
        kept_matrix = np.stack(kept_vecs)
        sims = kept_matrix @ vec   # shape: (len(kept_vecs),)
        max_sim = float(sims.max())

        if max_sim >= threshold:
            total_dropped += 1
            logger.debug(
                "Dropped duplicate chunk %s (sim=%.3f, file=%s:%d-%d)",
                chunk.id, max_sim, chunk.file_path, chunk.start_line, chunk.end_line,
            )
        else:
            kept_indices.append(i)
            kept_vecs.append(vec)

    if total_dropped:
        logger.info(
            "Deduplication: kept %d / %d chunks (dropped %d duplicates, threshold=%.2f)",
            len(kept_indices), len(chunks), total_dropped, threshold,
        )

    deduped_chunks = [chunks[i] for i in kept_indices]
    deduped_embeddings = [embeddings[i] for i in kept_indices]
    return deduped_chunks, deduped_embeddings
