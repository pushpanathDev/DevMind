"""Plain tools over an indexed repo, for the agent.

Each returns one compact text for the planner and a preview for the user: up to
MAX_PREVIEW lines {file, line, text} of what was found, [] when nothing was.
"""

from __future__ import annotations

from ..retrieval import chunk_store, hybrid
from ..retrieval.chunk_cut import chunk_lines, number_lines
from ..services import graph_service, symbol_lookup

MAX_CHARS = 5000
MAX_LINES = 80
MAX_LINE_CHARS = 200
MAX_EXACT = 8         # exact matches listed by search
MAX_SIMILAR = 3       # chunks by meaning listed by search
SIMILAR_LINES = 8     # lines shown of each of them
MAX_PREVIEW = 7
MAX_PREVIEW_CHARS = 120

# Exact matches in source code come first, then the other kinds in this order.
KIND_ORDER = {"config": 1, "documentation": 2, "test": 3}


def _cap(text: str, hint: str) -> str:
    """Cut at a line end under MAX_CHARS and say how to narrow the call."""
    if len(text) <= MAX_CHARS:
        return text
    cut = text.rfind("\n", 0, MAX_CHARS)
    if cut <= 0:
        cut = MAX_CHARS
    return text[:cut] + "\n[output cut: " + hint + "]"


def _add_preview(preview: list[dict], path: str, line: int, text: str) -> None:
    """Add one line to a preview that is not full."""
    if len(preview) < MAX_PREVIEW:
        preview.append({"file": path, "line": line, "text": text.rstrip()[:MAX_PREVIEW_CHARS]})


def _snippet(path: str, start: int, end: int, code: str, label: str) -> str:
    return f"{path}:{start}-{end}  {label}\n{code.rstrip()}"


def _bare(symbol: str) -> str:
    """'StateGraph.compile:1177-1236' -> 'compile'."""
    return symbol.split(":", 1)[0].rsplit(".", 1)[-1]


def _is_defined(repo_id: str, name: str) -> bool:
    for match in symbol_lookup.lookup(repo_id, name, k=3):
        if match.match_type != "bm25":
            return True
    return False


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

def _rank(rec: dict) -> int:
    if "tests" in rec["file_path"].split("/"):
        return KIND_ORDER["test"]
    return KIND_ORDER.get(rec["chunk_type"], 0)


def search(repo_id: str, query: str) -> tuple[str, list[dict]]:
    """Lines that contain the query text exactly, then the chunks closest to it in meaning."""
    if not query:
        return "Give the text to search for.", []
    matches = []
    preview = []
    files = set()       # one preview line per file
    seen = set()
    for rec in sorted(chunk_store.load_records(repo_id), key=_rank):
        for number, line in chunk_lines(rec):
            key = (rec["file_path"], number)
            if query in line and key not in seen:   # overlapping chunks repeat lines
                seen.add(key)
                matches.append(f"{rec['file_path']}:{number}  {line.strip()[:MAX_LINE_CHARS]}")
                if rec["file_path"] not in files:
                    files.add(rec["file_path"])
                    _add_preview(preview, rec["file_path"], number, line)

    out = [f"EXACT MATCHES: {len(matches)}"]
    out += matches[:MAX_EXACT]
    if len(matches) > MAX_EXACT:
        out.append(f"{len(matches) - MAX_EXACT} more matches not shown")

    out.append("\nCLOSEST BY MEANING:")
    for c in hybrid.retrieve(repo_id, query, final_k=MAX_SIMILAR, rerank=False):
        lines = []
        for line in c.code.split("\n")[:SIMILAR_LINES]:
            lines.append(line[:MAX_LINE_CHARS])
        out.append(_snippet(c.file_path, c.start_line, c.end_line, "\n".join(lines), c.symbol))
        if not matches and c.file_path not in files:
            files.add(c.file_path)
            _add_preview(preview, c.file_path, c.start_line, lines[0])
    return _cap("\n".join(out), "use a more specific query"), preview


def find_symbol(repo_id: str, name: str) -> tuple[str, list[dict]]:
    """Definitions of a function, class or method."""
    blocks = []
    preview = []
    for match in symbol_lookup.lookup(repo_id, name, k=4):
        if match.match_type == "bm25":
            continue
        c = match.chunk
        if not blocks:       # the first definition
            for number, text in number_lines(c.code, c.start_line, c.end_line):
                if number is not None:
                    _add_preview(preview, c.file_path, number, text)
        blocks.append(_snippet(c.file_path, c.start_line, c.end_line, c.code, c.symbol))
    if not blocks:
        return f"{name} was not found in the index.", []
    return _cap("\n\n".join(blocks), "use a qualified name such as Class.method"), preview


def callers_of(repo_id: str, name: str) -> tuple[str, list[dict]]:
    """One line per caller: path:line, enclosing function, the calling line."""
    edges = []
    for e in graph_service.callers(repo_id, name):
        if e.get("edge_type", "call") == "call":
            edges.append(e)
    if not edges:
        if _is_defined(repo_id, name):
            return f"No callers of {name} found in the call graph.", []
        return f"{name} was not found in the index.", []
    # Source files first, then tests.
    edges.sort(key=lambda e: ("test" in e["caller_file"].lower(), e["caller_file"], e["line"] or 0))

    records = chunk_store.load_records(repo_id)
    file_lines = {}
    out = []
    preview = []
    for e in edges:
        path = e["caller_file"]
        if path not in file_lines:
            file_lines[path] = _file_lines(records, path)
        code = file_lines[path].get(e["line"], "").strip()[:MAX_LINE_CHARS]
        out.append(f"{path}:{e['line']}  {e['caller_sym']}  {code}")
        _add_preview(preview, path, e["line"], e["caller_sym"])
    return _cap("\n".join(out), "use a qualified name such as Class.method"), preview


def callees_of(repo_id: str, name: str) -> tuple[str, list[dict]]:
    """One line per callee, with path:line where it is defined."""
    edges = graph_service.callees(repo_id, name)
    if not edges:
        if _is_defined(repo_id, name):
            return f"{name} calls nothing recorded in the call graph.", []
        return f"{name} was not found in the index.", []

    # Definition line of each (file, name), first chunk wins.
    wanted = set()
    for e in edges:
        wanted.add(e["callee_file"])
    starts = {}
    for rec in chunk_store.load_records(repo_id):
        if rec["file_path"] in wanted and rec.get("kind") != "class":
            starts.setdefault((rec["file_path"], _bare(rec.get("symbol") or "")), rec["start_line"])

    out = []
    preview = []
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
        _add_preview(preview, e["caller_file"], e["line"], e["callee_sym"])
    if unresolved:
        out.append("not resolved (external or builtin): " + ", ".join(unresolved))
    return _cap("\n".join(out), "use a qualified name such as Class.method"), preview


def read_lines(repo_id: str, path: str, line_start: int, line_end: int) -> tuple[str, list[dict]]:
    """Numbered lines of a file from the stored chunks, at most 80 per call."""
    path = path.replace("\\", "/").removeprefix("./")
    line_start = max(line_start, 1)
    if line_end < line_start:
        return "line_end must not be before line_start.", []
    note = ""
    if line_end - line_start + 1 > MAX_LINES:
        line_end = line_start + MAX_LINES - 1
        note = f"\n[range cut to {MAX_LINES} lines; call again from line {line_end + 1}]"

    lines = _file_lines(chunk_store.load_records(repo_id), path)
    shown = []
    preview = []
    missing = []          # (first, last) ranges of lines not in any chunk
    for n in range(line_start, line_end + 1):
        if n in lines:
            shown.append(f"{n}: {lines[n]}")
            _add_preview(preview, path, n, lines[n])
        elif missing and missing[-1][1] == n - 1:
            missing[-1][1] = n
        else:
            missing.append([n, n])
    if not shown:
        return (f"No indexed lines for {path}:{line_start}-{line_end} "
                "(file not in the index or range outside its chunks)."), []

    out = f"{path}:{line_start}-{line_end}\n" + "\n".join(shown)
    if missing:
        ranges = []
        for first, last in missing:
            ranges.append(str(first) if first == last else f"{first}-{last}")
        out += "\n[lines not in any chunk: " + ", ".join(ranges) + "]"
    return _cap(out + note, "read fewer lines"), preview
