"""The film of the repos being indexed, kept in memory only: at most 5 repos, the oldest out first.

run_ingestion adds one part per step. A step that raises is logged and skipped, so the
film never fails an indexing run.
"""

from __future__ import annotations

import logging

from ..ingestion import film, walker
from ..retrieval import chunk_store
from ..retrieval.chunk_cut import chunk_lines

logger = logging.getLogger("devmind.film")

MAX_FILMS = 5

# repo id -> {files, pieces, net, edges, chain, near}, whatever is known so far
_films: dict[str, dict] = {}
# repo id -> {files}: the city built from the stored chunks, for the repos that have no film
_cities: dict[str, dict] = {}
# repo id -> {members, vectors}: what the later steps of one run need, dropped when it ends
_work: dict[str, dict] = {}


def _files(entry: dict, work: dict, source_files) -> None:
    rows = []
    for source_file in source_files:
        rows.append(film.file_row(source_file.rel_path, walker.read_text(source_file.abs_path) or ""))
    entry["files"] = film.limit_lines(rows)


def _pieces(entry: dict, work: dict, chunks) -> None:
    paths = []
    for f in entry["files"]:
        paths.append(f["p"])
    pieces, work["members"] = film.film_pieces(chunks, paths)
    entry["pieces"] = pieces


def _space(entry: dict, work: dict, embeddings) -> None:
    vectors = film.piece_vectors(work["members"], embeddings)
    work["vectors"] = vectors
    if len(vectors) < film.MIN_PIECES:
        return
    v, g, o, net = film.film_space(vectors)
    pieces = []
    for i, piece in enumerate(entry["pieces"]):
        pieces.append(dict(piece, v=v[i], g=g[i], o=o[i]))
    entry["net"] = net
    entry["pieces"] = pieces


def _calls(entry: dict, work: dict, edges) -> None:
    pieces = entry["pieces"]
    found = film.film_edges(edges, pieces, entry["files"])
    entry["edges"] = found
    chain = film.film_chain(pieces, entry["files"], found)
    if chain:
        entry["chain"] = chain
    if "net" in entry and "vectors" in work:
        near = film.film_near(pieces, entry["files"], found, work["vectors"])
        if near:
            entry["near"] = near


_STEPS = {"files": _files, "pieces": _pieces, "space": _space, "calls": _calls}


def add(repo_id: str, step: str, *args) -> None:
    """Run one film step ("files", "pieces", "space" or "calls") and keep what it finds."""
    try:
        entry = _films.get(repo_id)
        if entry is None:
            entry = {}
            _films[repo_id] = entry
            while len(_films) > MAX_FILMS:
                oldest = next(iter(_films))
                _films.pop(oldest)
                _work.pop(oldest, None)
        work = _work.setdefault(repo_id, {})
        run_step = _STEPS[step]
        run_step(entry, work, *args)
    except Exception:  # noqa: BLE001
        logger.exception("Film step %s failed for repo %s", step, repo_id)


def get(repo_id: str) -> dict:
    """What is known so far; {} when there is nothing."""
    return dict(_films.get(repo_id, {}))


def finish(repo_id: str) -> None:
    """The run is over: the film stays, what only its steps needed goes, and so does an old city."""
    _work.pop(repo_id, None)
    _cities.pop(repo_id, None)


def forget(repo_id: str) -> None:
    _films.pop(repo_id, None)
    _work.pop(repo_id, None)
    _cities.pop(repo_id, None)


def _city_files(repo_id: str) -> list[dict]:
    """{p, n, L} of every file with chunks. A line that no chunk has is [0, 0]."""
    chunks_of = {}
    for record in chunk_store.load_records(repo_id):
        chunks_of.setdefault(record["file_path"], []).append(record)
    rows = []
    for path, records in chunks_of.items():
        last = 0
        for record in records:
            last = max(last, record["end_line"])
        text = [""] * last
        for record in records:
            for number, line in chunk_lines(record):
                if number <= last:
                    text[number - 1] = line
        rows.append(film.file_row(path, "\n".join(text) + "\n"))      # the last "\n" keeps a blank last line
    return film.limit_lines(rows)


def city(repo_id: str) -> dict:
    """{files: [{p, n, L}]} of a repo: from its film if it is in memory, else from its chunks."""
    files = _films.get(repo_id, {}).get("files")
    if files:
        return {"files": files}
    if repo_id in _cities:
        return _cities[repo_id]
    files = _city_files(repo_id)
    if files:
        _cities[repo_id] = {"files": files}
        while len(_cities) > MAX_FILMS:
            _cities.pop(next(iter(_cities)))
    return {"files": files}
