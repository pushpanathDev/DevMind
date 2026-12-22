"""Plain tools over an indexed repo, for the agent. Each returns one compact text string."""

from __future__ import annotations

import re

from ..retrieval import chunk_store, hybrid
from ..services import graph_service, symbol_lookup

MAX_CHARS = 6000
MAX_LINES = 80
MAX_GREP = 8
MAX_LINE_CHARS = 200

# The chunker writes this line where an inner definition has its own chunk.
_PLACEHOLDER_RE = re.compile(r"^\s*\.\.\. \[lines \d+-(\d+): .*, indexed separately\]$")


def _cap(text: str, hint: str) -> str:
    """Cut at a line end under MAX_CHARS and say how to narrow the call."""
    if len(text) <= MAX_CHARS:
        return text
    cut = text.rfind("\n", 0, MAX_CHARS)
    if cut <= 0:
        cut = MAX_CHARS
    return text[:cut] + "\n[output cut: " + hint + "]"


def _snippet(path: str, start: int, end: int, code: str, label: str = "") -> str:
    head = f"{path}:{start}-{end}"
    if label:
        head += "  " + label
    return head + "\n" + code.rstrip()


def _bare(symbol: str) -> str:
    """'StateGraph.compile:1177-1236' -> 'compile'."""
    return symbol.split(":", 1)[0].rsplit(".", 1)[-1]


def _is_defined(repo_id: str, name: str) -> bool:
    for match in symbol_lookup.lookup(repo_id, name, k=3):
        if match.match_type != "bm25":
            return True
    return False


def chunk_lines(rec: dict) -> list[tuple[int, str]]:
    """(line number, text) for the lines of the file that a stored chunk holds."""
    out = []
    number = rec["start_line"]
    for text in rec["code"].split("\n"):
        if number > rec["end_line"]:    # the method list added after a class header
            break
        placeholder = _PLACEHOLDER_RE.match(text)
        if placeholder:
            number = int(placeholder.group(1)) + 1
            continue
        out.append((number, text))
        number += 1
    return out


def _file_lines(records: list[dict], path: str) -> dict[int, str]:
    """Line number -> text for one file, from its stored chunks."""
    lines = {}
    for rec in records:
        if rec["file_path"] != path:
            continue
        for number, text in chunk_lines(rec):
            lines[number] = text
    return lines


# ─── Tools ─────────────────────────────────────────────────────────────────────

def search_code(repo_id: str, query: str) -> str:
    """Top 4 chunks for a natural-language query, from the normal search without reranking."""
    chunks = hybrid.retrieve(repo_id, query, final_k=4, rerank=False)
    if not chunks:
        return f"No code found for: {query}"
    blocks = []
    for c in chunks:
        blocks.append(_snippet(c.file_path, c.start_line, c.end_line, c.code, c.symbol))
    return _cap("\n\n".join(blocks), "use a more specific query")


def find_symbol(repo_id: str, name: str) -> str:
    """Definitions of a function, class or method."""
    blocks = []
    for match in symbol_lookup.lookup(repo_id, name, k=4):
        if match.match_type == "bm25":
            continue
        c = match.chunk
        blocks.append(_snippet(c.file_path, c.start_line, c.end_line, c.code, c.symbol))
    if not blocks:
        return f"{name} was not found in the index."
    return _cap("\n\n".join(blocks), "use a qualified name such as Class.method")


def callers_of(repo_id: str, name: str) -> str:
    """One line per caller: path:line, enclosing function, the calling line."""
    edges = []
    for e in graph_service.callers(repo_id, name):
        if e.get("edge_type", "call") == "call":
            edges.append(e)
    if not edges:
        if _is_defined(repo_id, name):
            return f"No callers of {name} found in the call graph."
        return f"{name} was not found in the index."
    # Source files first, then tests.
    edges.sort(key=lambda e: ("test" in e["caller_file"].lower(), e["caller_file"], e["line"] or 0))

    records = chunk_store.load_records(repo_id)
    file_lines = {}
    out = []
    for e in edges:
        path = e["caller_file"]
        if path not in file_lines:
            file_lines[path] = _file_lines(records, path)
        code = file_lines[path].get(e["line"], "").strip()[:MAX_LINE_CHARS]
        out.append(f"{path}:{e['line']}  {e['caller_sym']}  {code}")
    return _cap("\n".join(out), "use a qualified name such as Class.method")


def callees_of(repo_id: str, name: str) -> str:
    """One line per callee, with path:line where it is defined."""
    edges = graph_service.callees(repo_id, name)
    if not edges:
        if _is_defined(repo_id, name):
            return f"{name} calls nothing recorded in the call graph."
        return f"{name} was not found in the index."

    # Definition line of each (file, name), first chunk wins.
    wanted = set()
    for e in edges:
        wanted.add(e["callee_file"])
    starts = {}
    for rec in chunk_store.load_records(repo_id):
        if rec["file_path"] in wanted and rec.get("kind") != "class":
            starts.setdefault((rec["file_path"], _bare(rec.get("symbol") or "")), rec["start_line"])

    out = []
    unresolved = []
    seen = set()
    for e in edges:
        key = (e["callee_sym"], e["callee_file"])
        if key in seen:
            continue
        seen.add(key)
        if not e["callee_file"]:
            unresolved.append(e["callee_sym"])
            continue
        start = starts.get((e["callee_file"], e["callee_sym"]))
        where = e["callee_file"] + (f":{start}" if start else "")
        out.append(f"{e['callee_sym']}  {where}")
    if unresolved:
        out.append("not resolved (external or builtin): " + ", ".join(unresolved))
    return _cap("\n".join(out), "use a qualified name such as Class.method")


def grep_exact(repo_id: str, text: str) -> str:
    """Literal, case-sensitive search over every chunk; up to 8 matches."""
    if not text:
        return "Give the text to search for."
    matches = []
    seen = set()
    for rec in chunk_store.load_records(repo_id):
        for number, line in chunk_lines(rec):
            key = (rec["file_path"], number)
            if text in line and key not in seen:   # overlapping chunks repeat lines
                seen.add(key)
                matches.append(f"{rec['file_path']}:{number}  {line.strip()[:MAX_LINE_CHARS]}")
    if not matches:
        return f"No match for {text!r} in the indexed code."
    out = matches[:MAX_GREP]
    if len(matches) > MAX_GREP:
        out.append(f"{len(matches) - MAX_GREP} more matches not shown")
    return _cap("\n".join(out), "search for a longer text")


def read_lines(repo_id: str, path: str, line_start: int, line_end: int) -> str:
    """Numbered lines of a file from the stored chunks, at most 80 per call."""
    path = path.replace("\\", "/").removeprefix("./")
    line_start = max(line_start, 1)
    if line_end < line_start:
        return "line_end must not be before line_start."
    note = ""
    if line_end - line_start + 1 > MAX_LINES:
        line_end = line_start + MAX_LINES - 1
        note = f"\n[range cut to {MAX_LINES} lines; call again from line {line_end + 1}]"

    lines = _file_lines(chunk_store.load_records(repo_id), path)
    shown = []
    missing = []          # (first, last) ranges of lines not in any chunk
    for n in range(line_start, line_end + 1):
        if n in lines:
            shown.append(f"{n}: {lines[n]}")
        elif missing and missing[-1][1] == n - 1:
            missing[-1][1] = n
        else:
            missing.append([n, n])
    if not shown:
        return f"No indexed lines for {path}:{line_start}-{line_end} (file not in the index or range outside its chunks)."

    out = f"{path}:{line_start}-{line_end}\n" + "\n".join(shown)
    if missing:
        ranges = []
        for first, last in missing:
            ranges.append(str(first) if first == last else f"{first}-{last}")
        out += "\n[lines not in any chunk: " + ", ".join(ranges) + "]"
    return _cap(out + note, "read fewer lines")
