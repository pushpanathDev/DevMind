"""Shorter code for prompts: long docstrings collapse to their first line.

Prompts cut each chunk at a fixed size. In libraries
with long docstrings (a quarter of LangGraph's code text), the cut often fell
before the function body, so the model saw only the signature and docs.

compact(code)                 collapse long docstrings / JSDoc blocks
view(code, start, end)        compact, with the line numbers of the file
clip(code, n, start, end)     the same, cut to n chars: the head, the lines around focus names, the tail
"""

from __future__ import annotations

import re

from ..retrieval.chunk_cut import number_lines

_MIN_DOC_LINES = 4   # docstrings shorter than this are kept as they are
_SIGNATURE_LINES = 5 # first lines kept when a chunk is cut around focus names
_LINES_BEFORE = 4    # lines kept before and after a line with a focus name
_LINES_AFTER = 25
_GAP_CHARS = 40      # room for one "[n lines omitted]" line

# A triple-quoted string that starts right after a line ending in ":" (the end of
# a def/class header) is a docstring. Other strings, e.g. SQL passed to a call,
# are left alone.
_PY_DOC_RE = re.compile(
    r"(?P<head>:[ \t]*(?:#[^\n]*)?\n[ \t]*)(?P<prefix>[rRuU]?)(?P<q>\"\"\"|''')(?P<body>.*?)(?P=q)",
    re.DOTALL,
)
_JS_DOC_RE = re.compile(r"/\*\*(?P<body>.*?)\*/", re.DOTALL)


def _first_line(body: str) -> str:
    for line in body.splitlines():
        text = line.strip().lstrip("*").strip()
        if text:
            return text
    return ""


def _compact_lines(lines: list[tuple[int | None, str]]) -> list[tuple[int | None, str]]:
    """Collapse docstrings of 4+ lines to one line; every other line keeps its number."""
    for pattern, label in ((_PY_DOC_RE, "docstring"), (_JS_DOC_RE, "doc")):
        code = "\n".join(text for _, text in lines)
        parts = []
        hidden = set()      # indexes of the lines that disappear
        pos = 0
        for m in pattern.finditer(code):
            body = m.group("body")
            count = body.count("\n") + 1
            if count < _MIN_DOC_LINES:
                continue
            space = " " if label == "doc" else ""
            parts.append(code[pos:m.start("body")])
            parts.append(f"{space}{_first_line(body)} [{count} {label} lines hidden]{space}")
            pos = m.end("body")
            first = code.count("\n", 0, m.start("body"))
            hidden.update(range(first + 1, first + count))
        parts.append(code[pos:])
        numbers = []
        for i, (number, _) in enumerate(lines):
            if i not in hidden:
                numbers.append(number)
        lines = list(zip(numbers, "".join(parts).split("\n")))
    return lines


def compact(code: str) -> str:
    """Collapse docstrings of 4+ lines to their first line and a short marker."""
    # end 0: no line gets a number
    return "\n".join(text for _, text in _compact_lines(number_lines(code, 1, 0)))


def _numbered(lines: list[tuple[int | None, str]]) -> list[str]:
    """Each line of the file after its number and a space; blank lines get none."""
    out = []
    for number, text in lines:
        if number is not None and text.strip():
            text = f"{number} {text}"
        out.append(text)
    return out


def view(code: str, start: int, end: int) -> str:
    """The whole chunk as the prompt shows it when there is room."""
    return "\n".join(_numbered(_compact_lines(number_lines(code, start, end))))


def _focus_lines(lines: list[str], focus: list[str]) -> list[int]:
    """Indexes of the lines that contain a focus name as a whole word."""
    found = []
    for i, line in enumerate(lines):
        for name in focus:
            if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", line):
                found.append(i)
                break
    return found


def _keep_around(lines: list[str], hits: list[int], max_chars: int) -> set[int]:
    """Indexes of the first lines, the lines around each hit and the last lines, within max_chars."""
    # Most important first: the hits, the signature, the lines closest to a hit, the end.
    order = list(hits)
    order.extend(range(_SIGNATURE_LINES))
    for distance in range(1, _LINES_AFTER + 1):
        for hit in hits:
            order.append(hit + distance)
            if distance <= _LINES_BEFORE:
                order.append(hit - distance)
    order.extend(range(len(lines) - 1, -1, -1))

    kept = set()
    size = 0
    for i in order:
        if i in kept or i < 0 or i >= len(lines):
            continue
        cost = len(lines[i]) + 1
        if cost > max_chars:     # such a line can never fit
            continue
        if i - 1 not in kept and i + 1 not in kept:
            cost += _GAP_CHARS
        if size + cost > max_chars:
            break
        kept.add(i)
        size += cost

    return kept


def _keep_ends(lines: list[str], max_chars: int) -> set[int]:
    """Indexes of the first and the last lines, within max_chars.

    The end of a function often holds the logic that matters: the except branch, the return.
    """
    head_budget = int(max_chars * 0.6)
    kept = set()
    size = 0
    for i, line in enumerate(lines):
        if size + len(line) + 1 > head_budget:
            break
        kept.add(i)
        size += len(line) + 1
    size = 0
    for i in range(len(lines) - 1, len(kept) - 1, -1):
        if size + len(lines[i]) + 1 > max_chars - head_budget:
            break
        kept.add(i)
        size += len(lines[i]) + 1
    return kept


def clip(code: str, max_chars: int, start: int = 1, end: int = 0, focus: list[str] | None = None) -> str:
    """Compact `code` and fit it in `max_chars`, with the line numbers of the file.

    start and end are the lines of the chunk; with end 0 no line gets a number. Lines that
    contain a name in `focus`, and the lines around them, are kept before the rest.
    """
    lines = _compact_lines(number_lines(code, start, end))
    shown = _numbered(lines)
    if len("\n".join(shown)) <= max_chars:
        return "\n".join(shown)
    hits = _focus_lines(shown, focus or [])
    room = max_chars - _GAP_CHARS
    if hits:
        kept = _keep_around(shown, hits, room)
    else:
        kept = _keep_ends(shown, room)

    out = []
    omitted = 0
    for i, line in enumerate(shown):
        if i not in kept:
            omitted += 1
            continue
        if omitted:
            out.append(f"    ... [{omitted} lines omitted] ...")
            omitted = 0
        out.append(line)
    if omitted:
        out.append(f"    ... [{omitted} lines omitted] ...")
    return "\n".join(out)
