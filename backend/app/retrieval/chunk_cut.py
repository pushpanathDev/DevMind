"""Parts of stored chunks: their file lines, a cut around one line, and no code twice."""

from __future__ import annotations

import re

from ..domain import RetrievedChunk

HIT_LINES = 10            # lines kept on each side of the line

# The chunker writes this line where an inner definition has its own chunk.
_PLACEHOLDER_RE = re.compile(r"^\s*\.\.\. \[lines \d+-(\d+): .*, indexed separately\]$")


def number_lines(code: str, start: int, end: int) -> list[tuple[int | None, str]]:
    """(line number in the file, text) for every line of a stored chunk; None for a line that is not in the file."""
    out = []
    number = start
    for text in code.split("\n"):
        placeholder = _PLACEHOLDER_RE.match(text)
        if number > end:                # the method list added after a class header
            out.append((None, text))
        elif placeholder:
            out.append((None, text))
            number = int(placeholder.group(1)) + 1
        else:
            out.append((number, text))
            number += 1
    return out


def chunk_lines(rec: dict) -> list[tuple[int, str]]:
    """(line number, text) for the lines of the file that a stored chunk holds."""
    out = []
    for number, text in number_lines(rec["code"], rec["start_line"], rec["end_line"]):
        if number is not None:
            out.append((number, text))
    return out


def smallest_chunk(records: list[dict], path: str, line: int) -> dict | None:
    """The smallest stored chunk that holds a line."""
    best = None
    for rec in records:
        if rec["file_path"] != path or not rec["start_line"] <= line <= rec["end_line"]:
            continue
        if best and rec["end_line"] - rec["start_line"] >= best["end_line"] - best["start_line"]:
            continue
        for number, _ in chunk_lines(rec):
            if number == line:
                best = rec
    return best


def cut_around(rec: dict, line: int, source: str, after: int = HIT_LINES) -> tuple[RetrievedChunk, str]:
    """The chunk cut to HIT_LINES before and `after` lines after a line, and the text of that line."""
    first = last = 0
    hit = ""
    kept = []
    for number, text in chunk_lines(rec):
        if number < line - HIT_LINES or number > line + after:
            continue
        if not kept:
            first = number
        elif number > last + 1:     # an inner definition stored as its own chunk
            kept.append(f"    ... [lines {last + 1}-{number - 1}: inner definition, indexed separately]")
        if number == line:
            hit = text.strip()
        kept.append(text)
        last = number
    cut = dict(rec, start_line=first, end_line=last, code="\n".join(kept))
    return RetrievedChunk.from_record(cut, source=source), hit


def shows_line(chunk: RetrievedChunk, path: str, line: int, text: str) -> bool:
    """True when a chunk holds this line of a file."""
    # An inner definition stored elsewhere is inside the range but not in the code.
    return chunk.file_path == path and chunk.start_line <= line <= chunk.end_line and text in chunk.code


def _is_inside(small: RetrievedChunk, large: RetrievedChunk) -> bool:
    """True when `large` is longer and holds all the code of `small`."""
    if small.file_path != large.file_path:
        return False
    if small.start_line < large.start_line or small.end_line > large.end_line:
        return False
    if small.end_line - small.start_line == large.end_line - large.start_line:
        return False
    return small.id == large.id or small.code in large.code     # a cut keeps the id of its chunk


def keep_larger(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Where a chunk lies inside another one, the larger takes its place in the order."""
    kept = []
    for chunk in chunks:
        for other in chunks:
            if _is_inside(chunk, other):
                chunk = other
        if chunk not in kept:
            kept.append(chunk)
    return kept
