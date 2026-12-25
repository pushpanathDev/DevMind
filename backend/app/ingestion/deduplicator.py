"""Drop a window that is almost the same as an earlier chunk.

Files without definitions are cut into windows that overlap, so two windows can
hold nearly the same code. Copies waste places in the search results.
Functions, classes and sections are always kept.
"""

from __future__ import annotations

import logging

import numpy as np

from ..domain import Chunk

logger = logging.getLogger("devmind.ingestion.deduplicator")

_DEFAULT_THRESHOLD = 0.92   # a window at least this similar to a kept chunk is a copy


def deduplicate(
    chunks: list[Chunk],
    embeddings: list[list[float]],
    threshold: float = _DEFAULT_THRESHOLD,
) -> tuple[list[Chunk], list[list[float]]]:
    """The kept chunks and their embeddings, as two lists in the same order."""
    vecs = np.array(embeddings, dtype=np.float32)

    kept_indices: list[int] = []
    kept_vecs: list[np.ndarray] = []

    total_dropped = 0

    for i, (chunk, vec) in enumerate(zip(chunks, vecs)):
        if chunk.kind != "block" or not kept_vecs:
            kept_indices.append(i)
            kept_vecs.append(vec)
            continue

        # The dot product tells how alike two vectors are, if both have length 1.
        # That is up to the embedding API; nothing here makes sure of it.
        kept_matrix = np.stack(kept_vecs)
        sims = kept_matrix @ vec   # one number per kept chunk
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

    deduped_chunks = []
    deduped_embeddings = []
    for i in kept_indices:
        deduped_chunks.append(chunks[i])
        deduped_embeddings.append(embeddings[i])
    return deduped_chunks, deduped_embeddings
