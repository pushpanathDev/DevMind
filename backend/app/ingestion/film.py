"""The data for the film of a repo: its code lines, its functions and classes with a place on a globe, and their calls.

Pure functions on plain lists and numpy arrays: the same input gives the same output.
Line numbers are 1-based, as in the chunks. Pieces are numbered by their place in the list.

The keys are short because they go to the browser:
  file:  p path, n number of lines, L [indent, length] of each line
  piece: f file number, s first line, e last line, n name, k "f" function or "c" class,
         v direction, g group, o place on the globe
"""

from __future__ import annotations

import numpy as np

from ..domain import NOT_SOURCE_DIRS, bare_name, classify_chunk_type, symbol_base

MAX_INDENT = 24
MAX_LENGTH = 76
MAX_LINES = 20000          # non-empty lines over all files
MIN_PIECES = 8             # fewer pieces than this: no vectors, groups, globe or near
SMOOTH_ROUNDS = 12
SMOOTH_WEIGHT = 0.6
SMOOTH_NEIGHBOURS = 8
GROUPS = 7
GROUP_ROUNDS = 25
SPREAD_ROUNDS = 260
SPREAD_RADIUS = 0.35
SPREAD_STEP = 0.02
NET_NEAREST = 3
NEAR_ITEMS = 5
NEAR_MIN_LINES = 5
NEAR_SIMILAR = 4
CHAIN_LENGTH = 4
PAIR_ROUNDS = 5            # rounds between two lookups of the close pairs
BLOCK = 256                # rows per block, so no array is n x n x 3

_PIECE_TYPES = {"code", "test"}
_FUNCTION_KINDS = {"function", "method", "arrow_function", "constructor"}
_CLASS_KINDS = {"class", "struct", "interface", "enum", "trait", "impl", "record", "object", "type", "module",
                "protocol", "extension"}


# ─── Files: one pair per line ────────────────────────────────────────────────

def file_row(path: str, text: str) -> dict:
    """{p, n, L}: the path, the number of lines and [indent, length] of every line ([0, 0] when empty)."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    pairs = []
    for line in lines:
        expanded = line.rstrip().expandtabs(4)
        body = expanded.lstrip()
        if not body:
            pairs.append([0, 0])
        else:
            pairs.append([min(len(expanded) - len(body), MAX_INDENT), min(len(body), MAX_LENGTH)])
    return {"p": path, "n": len(pairs), "L": pairs}


def limit_lines(files: list[dict]) -> list[dict]:
    """Over 20,000 non-empty lines: keep every k-th line of each file and send [0, 0] for the others."""
    total = 0
    for f in files:
        for pair in f["L"]:
            if pair[1] > 0:
                total += 1
    if total <= MAX_LINES:
        return files
    every = (total + MAX_LINES - 1) // MAX_LINES
    for f in files:
        for number in range(len(f["L"])):
            if number % every != 0:
                f["L"][number] = [0, 0]
    return files


# ─── Pieces: functions, methods and classes ──────────────────────────────────

def is_source(path: str) -> bool:
    """Not a test, doc, example or generated file."""
    folders = path.lower().split("/")[:-1]
    return classify_chunk_type(path, "") == "code" and not NOT_SOURCE_DIRS & set(folders)


def film_pieces(chunks, paths: list[str]) -> tuple[list[dict], list[list[int]]]:
    """The pieces {f, s, e, n, k} and, for each, the numbers of its chunks.

    One piece per function, method or class. The windows of a long function are one piece.
    A class whose methods are pieces is not a piece itself. f is the index in paths.
    """
    index = {}
    for number, path in enumerate(paths):
        index[path] = number

    definitions: dict[tuple[int, str], list[int]] = {}
    windows: dict[tuple[int, str], list[int]] = {}
    for number, c in enumerate(chunks):
        file_index = index.get(c.file_path)
        if file_index is None or c.chunk_type not in _PIECE_TYPES:
            continue
        base = symbol_base(c.symbol)
        if c.kind in _FUNCTION_KINDS or c.kind in _CLASS_KINDS:
            definitions.setdefault((file_index, base), []).append(number)
        elif c.kind == "block" and ":" in c.symbol and base and not base.startswith("<"):
            windows.setdefault((file_index, base), []).append(number)

    found = []      # (key, chunk numbers)
    for key, numbers in definitions.items():
        if len(numbers) == 1:
            found.append((key, numbers + windows.get(key, [])))
        else:       # the same name twice in a file: each is its own piece
            for number in numbers:
                found.append((key, [number]))
    for key, numbers in windows.items():
        if key not in definitions:
            found.append((key, numbers))

    parents = set()     # "A.B.c" in a file: "A" and "A.B" have members
    for (file_index, base), _ in found:
        names = base.split(".")
        for length in range(1, len(names)):
            parents.add((file_index, ".".join(names[:length])))

    kept = []
    for key, numbers in found:
        is_class = False
        start = chunks[numbers[0]].start_line
        end = chunks[numbers[0]].end_line
        for number in numbers:
            is_class = is_class or chunks[number].kind in _CLASS_KINDS
            start = min(start, chunks[number].start_line)
            end = max(end, chunks[number].end_line)
        if is_class and key in parents:
            continue
        kept.append((key[0], start, end, key[1], is_class, sorted(numbers)))
    kept.sort(key=lambda item: item[:4])

    pieces = []
    members = []
    for file_index, start, end, base, is_class, numbers in kept:
        pieces.append({"f": file_index, "s": start, "e": end, "n": bare_name(base),
                       "k": "c" if is_class else "f"})
        members.append(numbers)
    return pieces, members


# ─── Vectors, groups and the globe ───────────────────────────────────────────

def _unit(a: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(a, axis=1, keepdims=True)
    return a / np.maximum(norms, 1e-12)


def _unit_or_x(a: np.ndarray) -> np.ndarray:
    """Length 1 for each row; a row of zeros becomes [1, 0, 0]."""
    norms = np.linalg.norm(a, axis=1, keepdims=True)
    return np.where(norms < 1e-9, np.array([1.0, 0.0, 0.0]), a / np.maximum(norms, 1e-9))


def piece_vectors(members: list[list[int]], embeddings) -> np.ndarray:
    """One vector of length 1 per piece: the mean of its chunk vectors."""
    if not members:
        return np.zeros((0, 0), dtype=np.float32)
    out = np.zeros((len(members), len(embeddings[0])), dtype=np.float32)
    for i, numbers in enumerate(members):
        rows = []
        for number in numbers:
            rows.append(embeddings[number])
        out[i] = np.mean(np.array(rows, dtype=np.float32), axis=0)
    return _unit(out)


def _nearest(unit: np.ndarray, count: int) -> np.ndarray:
    """For each row the numbers of the `count` rows most like it (not itself), best first. In blocks."""
    n = len(unit)
    out = np.zeros((n, count), dtype=np.int64)
    for start in range(0, n, BLOCK):
        stop = min(start + BLOCK, n)
        sims = unit[start:stop] @ unit.T
        own = np.arange(stop - start)
        sims[own, start + own] = -np.inf
        out[start:stop] = np.argsort(-sims, axis=1, kind="stable")[:, :count]
    return out


def _directions(vectors: np.ndarray) -> np.ndarray:
    """3 numbers per piece: the first 3 principal directions, each divided by its standard deviation, length 1."""
    centred = vectors.astype(np.float64) - vectors.mean(axis=0)
    _, axes = np.linalg.eigh(centred.T @ centred)        # smallest first
    top = axes[:, ::-1][:, :3]
    if top.shape[1] < 3:
        top = np.pad(top, ((0, 0), (0, 3 - top.shape[1])))
    for column in range(3):
        if top[np.argmax(np.abs(top[:, column])), column] < 0:     # the sign of an axis is arbitrary
            top[:, column] = -top[:, column]
    coords = centred @ top
    spread = coords.std(axis=0)
    spread[spread < 1e-9] = 1.0
    return _unit_or_x(coords / spread)


def _smooth(v: np.ndarray, vectors: np.ndarray) -> np.ndarray:
    """12 times: add 0.6 x the mean of the 8 most similar pieces, then back to length 1."""
    near = _nearest(vectors, min(SMOOTH_NEIGHBOURS, len(vectors) - 1))
    for _ in range(SMOOTH_ROUNDS):
        v = _unit_or_x(v + SMOOTH_WEIGHT * v[near].mean(axis=1))
    return v


def _groups(v: np.ndarray) -> np.ndarray:
    """k-means by cosine. The first centre is piece 0, each next one the piece least like all centres so far."""
    centres = [0]
    best = v @ v[0]
    while len(centres) < GROUPS:
        centres.append(int(np.argmin(best)))
        best = np.maximum(best, v @ v[centres[-1]])
    middle = v[centres]
    for _ in range(GROUP_ROUNDS):
        labels = np.argmax(v @ middle.T, axis=1)
        for group in range(GROUPS):
            mine = v[labels == group]
            if len(mine):
                middle[group] = _unit_or_x(mine.sum(axis=0, keepdims=True))[0]
    return np.argmax(v @ middle.T, axis=1)


def _close_pairs(places: np.ndarray, radius: float) -> list[tuple[int, int, np.ndarray, np.ndarray]]:
    """Per block of rows: (first row, rows in the block, rows, cols) of the pairs closer than radius."""
    limit = 1 - radius ** 2 / 2          # dot product of two points `radius` apart
    blocks = []
    for start in range(0, len(places), BLOCK):
        part = places[start:start + BLOCK]
        sims = part @ places.T
        own = np.arange(len(part))
        sims[own, start + own] = -1.0       # not itself
        rows, cols = np.nonzero(sims > limit)
        blocks.append((start, len(part), rows, cols))
    return blocks


def _spread(v: np.ndarray) -> np.ndarray:
    """Pieces closer than the radius push each other apart, at most 0.02 per round, 260 rounds.

    A piece moves at most 0.02 per round, so the pairs that can get closer than the radius within
    PAIR_ROUNDS rounds are looked up once per PAIR_ROUNDS rounds.
    """
    # With few pieces 0.35 is too short to push them around the globe: they all stay on one side.
    # From 118 pieces on this is 0.35.
    radius = max(SPREAD_RADIUS, 3.8 / np.sqrt(len(v)))
    jitter = np.random.default_rng(0).standard_normal(v.shape)       # so equal vectors can part
    o = _unit_or_x(v + 0.001 * jitter)
    for number in range(SPREAD_ROUNDS):
        places = o.astype(np.float32)
        if number % PAIR_ROUNDS == 0:
            pairs = _close_pairs(places, radius + 2 * SPREAD_STEP * PAIR_ROUNDS)
        axes = (np.ascontiguousarray(places[:, 0]), np.ascontiguousarray(places[:, 1]),
                np.ascontiguousarray(places[:, 2]))
        push = np.zeros_like(o)
        for start, count, rows, cols in pairs:
            gaps = []
            for axis in axes:
                gaps.append(axis[start + rows] - axis[cols])
            squares = gaps[0] * gaps[0] + gaps[1] * gaps[1] + gaps[2] * gaps[2]
            close = np.nonzero(squares < radius ** 2)[0]
            dist = np.maximum(np.sqrt(squares[close]), 1e-9)
            weight = (radius - dist) / (2 * dist)
            for column in range(3):     # bincount adds up the pushes of each piece
                push[start:start + count, column] = np.bincount(
                    rows[close], weights=gaps[column][close] * weight, minlength=count)
        lengths = np.linalg.norm(push, axis=1, keepdims=True)
        if lengths.max() == 0:
            break           # nothing is close, so nothing moves
        o = _unit_or_x(o + push * np.minimum(1.0, SPREAD_STEP / np.maximum(lengths, 1e-12)))
    return o


def film_space(vectors: np.ndarray) -> tuple[list, list, list, list]:
    """v (direction), g (group 0 to 6), o (place on the globe) per piece, and the net of nearest pairs.

    Needs at least MIN_PIECES pieces.
    """
    v = _smooth(_directions(vectors), vectors)
    g = _groups(v)
    o = _spread(v)
    pairs = set()
    nearest = _nearest(o, min(NET_NEAREST, len(o) - 1))
    for i in range(len(o)):
        for j in nearest[i]:
            pairs.add((min(i, int(j)), max(i, int(j))))
    net = []
    for i, j in sorted(pairs):
        net.append([i, j])
    return np.round(v, 3).tolist(), g.tolist(), np.round(o, 3).tolist(), net


# ─── Calls ───────────────────────────────────────────────────────────────────

def _source_functions(pieces: list[dict], files: list[dict]) -> list[bool]:
    flags = []
    for p in pieces:
        flags.append(p["k"] == "f" and is_source(files[p["f"]]["p"]) and not p["n"].startswith("__"))
    return flags


def _pick(pieces: list[dict], numbers: list[int], line) -> int:
    """The piece of a name in a file: the one around the line, else the longest."""
    if len(numbers) == 1:
        return numbers[0]
    for number in numbers:
        if line is not None and pieces[number]["s"] <= line <= pieces[number]["e"]:
            return number
    return max(numbers, key=lambda number: (pieces[number]["e"] - pieces[number]["s"], -number))


def film_edges(edges: list[dict], pieces: list[dict], files: list[dict]) -> list[list[int]]:
    """[caller, callee, times] for each pair of pieces with a call between them."""
    places: dict[tuple[str, str], list[int]] = {}
    for number, p in enumerate(pieces):
        places.setdefault((files[p["f"]]["p"], p["n"]), []).append(number)
    times: dict[tuple[int, int], int] = {}
    for e in edges:
        if e.get("edge_type", "call") != "call" or e.get("callee_file") is None:
            continue
        callers = places.get((e["caller_file"], e["caller_sym"]))
        callees = places.get((e["callee_file"], e["callee_sym"]))
        if not callers or not callees:
            continue
        pair = (_pick(pieces, callers, e.get("line")), _pick(pieces, callees, None))
        if pair[0] != pair[1]:
            times[pair] = times.get(pair, 0) + 1
    found = []
    for (caller, callee), count in sorted(times.items()):
        found.append([caller, callee, count])
    return found


def film_chain(pieces: list[dict], files: list[dict], edges: list[list[int]]) -> list[int]:
    """2 to 4 pieces that follow each other's calls, from the one that reaches the most."""
    source = _source_functions(pieces, files)
    callees: dict[int, list[int]] = {}
    for caller, callee, _ in edges:
        if source[caller] and source[callee]:
            callees.setdefault(caller, []).append(callee)
    reach = {}
    for caller, called in callees.items():
        reach[caller] = len(called)
        for callee in called:
            reach[caller] += len(callees.get(callee, []))
    if not reach:
        return []

    ranking = sorted(reach, key=lambda number: (-reach[number], number))
    chain = [ranking[0]]
    while len(chain) < CHAIN_LENGTH:
        options = []
        for callee in callees.get(chain[-1], []):
            if callee not in chain and len(callees.get(callee, [])) >= 2:
                options.append(callee)
        if not options:
            break
        chain.append(max(options, key=lambda number: (reach[number], -number)))
    for number in ranking:
        if len(chain) == CHAIN_LENGTH:
            break
        if number not in chain and len(callees[number]) >= 3:
            chain.append(number)
    if len(chain) < 2:      # one piece is no chain
        return []
    return chain


def film_near(pieces: list[dict], files: list[dict], edges: list[list[int]], vectors: np.ndarray) -> list:
    """Up to 5 [piece, [[piece, likeness], ...]]: the most-called source functions, each from another group,
    with the 4 most similar source functions of other names.
    """
    source = _source_functions(pieces, files)
    called: dict[int, int] = {}
    for _, callee, count in edges:
        called[callee] = called.get(callee, 0) + count
    ranking = []
    for number in called:
        if source[number] and pieces[number]["e"] - pieces[number]["s"] + 1 >= NEAR_MIN_LINES:
            ranking.append(number)
    ranking.sort(key=lambda number: (-called[number], number))

    chosen = []
    used = set()
    for number in ranking:
        if pieces[number]["g"] not in used and len(chosen) < NEAR_ITEMS:
            used.add(pieces[number]["g"])
            chosen.append(number)

    functions = []
    for number in range(len(pieces)):
        if source[number]:
            functions.append(number)
    found = []
    for number in chosen:
        sims = vectors[functions] @ vectors[number]
        names = {pieces[number]["n"]}
        similar = []
        for position in np.argsort(-sims, kind="stable"):
            other = functions[int(position)]
            if pieces[other]["n"] in names or len(similar) == NEAR_SIMILAR:
                continue
            names.add(pieces[other]["n"])
            similar.append([other, round(float(sims[position]), 3)])
        if similar:
            found.append([number, similar])
    return found
