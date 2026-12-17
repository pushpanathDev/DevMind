"""Shorter code for prompts: long docstrings collapse to their first line.

Prompts cut each chunk at a fixed size. In libraries
with long docstrings (a quarter of LangGraph's code text), the cut often fell
before the function body, so the model saw only the signature and docs.

compact(code)        collapse long docstrings / JSDoc blocks
clip(code, n)        compact, then keep the head and tail within n chars
"""

from __future__ import annotations

import re

_MIN_DOC_LINES = 4   # docstrings shorter than this are kept as they are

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


def compact(code: str) -> str:
    """Collapse docstrings of 4+ lines to their first line and a short marker."""

    def py(m: re.Match) -> str:
        body = m.group("body")
        n = body.count("\n") + 1
        if n < _MIN_DOC_LINES:
            return m.group(0)
        q = m.group("q")
        return f"{m.group('head')}{m.group('prefix')}{q}{_first_line(body)} [{n} docstring lines hidden]{q}"

    def js(m: re.Match) -> str:
        body = m.group("body")
        n = body.count("\n") + 1
        if n < _MIN_DOC_LINES:
            return m.group(0)
        return f"/** {_first_line(body)} [{n} doc lines hidden] */"

    return _JS_DOC_RE.sub(js, _PY_DOC_RE.sub(py, code))


def clip(code: str, max_chars: int, *, tail: bool = True) -> str:
    """Compact `code` and fit it in about `max_chars`.

    With tail=True the start and the end are kept (the end of a function often
    holds the logic that matters: the except branch, the return). With
    tail=False only the start is kept, for short previews.
    """
    code = compact(code)
    if len(code) <= max_chars:
        return code
    lines = code.split("\n")
    if not tail:
        head, size = [], 0
        for line in lines:
            if size + len(line) + 1 > max_chars:
                break
            head.append(line)
            size += len(line) + 1
        return "\n".join(head) + f"\n... [{len(lines) - len(head)} more lines]"
    head_budget = int(max_chars * 0.6)
    tail_budget = max_chars - head_budget
    head, size = [], 0
    for line in lines:
        if size + len(line) + 1 > head_budget:
            break
        head.append(line)
        size += len(line) + 1
    end, size = [], 0
    for line in reversed(lines[len(head):]):
        if size + len(line) + 1 > tail_budget:
            break
        end.append(line)
        size += len(line) + 1
    end.reverse()
    omitted = len(lines) - len(head) - len(end)
    return "\n".join(head) + f"\n    ... [{omitted} lines omitted] ...\n" + "\n".join(end)
