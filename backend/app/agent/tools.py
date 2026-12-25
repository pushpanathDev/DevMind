"""Plain tools over an indexed repo, for the agent.

Each returns one compact text for the planner and a preview for the user: up to
MAX_PREVIEW lines {file, line, text} of what was found, [] when nothing was.
"""

from __future__ import annotations

import logging

from ..domain import bare_name, symbol_base
from ..retrieval import chunk_store, hybrid
from ..retrieval.chunk_cut import chunk_lines, number_lines, smallest_chunk
from ..services import graph_service, symbol_lookup

logger = logging.getLogger("devmind.agent")

MAX_CHARS = 5000
MAX_LINES = 80
MAX_LINE_CHARS = 200
MAX_EXACT = 8         # exact matches listed by search
MAX_SIMILAR = 3       # chunks by meaning listed by search
SIMILAR_LINES = 8     # lines shown of each of them
MAX_PREVIEW = 7
MAX_PREVIEW_CHARS = 120
SCENE_FILES = 40      # files of a search scene, with SCENE_FILE_LINES line numbers each
SCENE_FILE_LINES = 60
SCENE_PIECES = 4      # pieces of code of a scene, besides the function that was asked about
SCENE_LINE_CHARS = 160
SCENE_SIMILAR_LINES = 12
SCENE_DEFINITION_LINES = 14
SCENE_CALLER_LINES = 6
SCENE_CALLEE_LINES = 6
SCENE_READ_LINES = 24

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


def _definition(repo_id: str, name: str):
    """The first chunk that defines the name, or None."""
    for match in symbol_lookup.lookup(repo_id, name, k=3):
        if match.match_type != "bm25":
            return match.chunk
    return None


def _definitions(records: list[dict], files: set[str]) -> dict[tuple[str, str], dict]:
    """(file, function name) -> the first chunk that defines it, for the files given."""
    found = {}
    for record in records:
        if record["file_path"] in files and record.get("kind") != "class":
            found.setdefault((record["file_path"], bare_name(record["symbol"])), record)
    return found


def _file_lines(records: list[dict], path: str) -> dict[int, str]:
    """Line number -> text for one file, from its stored chunks."""
    lines = {}
    for record in records:
        if record["file_path"] != path:
            continue
        for number, text in chunk_lines(record):
            lines[number] = text
    return lines


# ─── Tools ─────────────────────────────────────────────────────────────────────

def _rank(record: dict) -> int:
    if "tests" in record["file_path"].split("/"):
        return KIND_ORDER["test"]
    return KIND_ORDER.get(record["chunk_type"], 0)


def search(repo_id: str, query: str) -> tuple[str, list[dict]]:
    """Lines that contain the query text exactly, then the chunks closest to it in meaning."""
    if not query:
        return "Give the text to search for.", []
    matches = []
    preview = []
    files = set()       # one preview line per file
    seen = set()
    for record in sorted(chunk_store.load_records(repo_id), key=_rank):
        for number, line in chunk_lines(record):
            key = (record["file_path"], number)
            if query in line and key not in seen:   # overlapping chunks repeat lines
                seen.add(key)
                matches.append(f"{record['file_path']}:{number}  {line.strip()[:MAX_LINE_CHARS]}")
                if record["file_path"] not in files:
                    files.add(record["file_path"])
                    _add_preview(preview, record["file_path"], number, line)

    out = [f"EXACT MATCHES: {len(matches)}"]
    out += matches[:MAX_EXACT]
    if len(matches) > MAX_EXACT:
        out.append(f"{len(matches) - MAX_EXACT} more matches not shown")

    out.append("\nCLOSEST BY MEANING:")
    for chunk in hybrid.retrieve(repo_id, query, final_k=MAX_SIMILAR, rerank=False):
        lines = []
        for line in chunk.code.split("\n")[:SIMILAR_LINES]:
            lines.append(line[:MAX_LINE_CHARS])
        out.append(_snippet(chunk.file_path, chunk.start_line, chunk.end_line, "\n".join(lines), chunk.symbol))
        if not matches and chunk.file_path not in files:
            files.add(chunk.file_path)
            _add_preview(preview, chunk.file_path, chunk.start_line, lines[0])
    return _cap("\n".join(out), "use a more specific query"), preview


def find_symbol(repo_id: str, name: str) -> tuple[str, list[dict]]:
    """Definitions of a function, class or method."""
    blocks = []
    preview = []
    for match in symbol_lookup.lookup(repo_id, name, k=4):
        if match.match_type == "bm25":
            continue
        chunk = match.chunk
        if not blocks:       # the first definition
            for number, text in number_lines(chunk.code, chunk.start_line, chunk.end_line):
                if number is not None:
                    _add_preview(preview, chunk.file_path, number, text)
        blocks.append(_snippet(chunk.file_path, chunk.start_line, chunk.end_line, chunk.code, chunk.symbol))
    if not blocks:
        return f"{name} was not found in the index.", []
    return _cap("\n\n".join(blocks), "use a qualified name such as Class.method"), preview


def _call_edges(repo_id: str, name: str) -> list[dict]:
    """The calls of a function, source files first, then tests."""
    edges = []
    for edge in graph_service.callers(repo_id, name):
        if edge.get("edge_type", "call") == "call":
            edges.append(edge)
    edges.sort(key=lambda edge: ("test" in edge["caller_file"].lower(), edge["caller_file"], edge["line"] or 0))
    return edges


def callers_of(repo_id: str, name: str) -> tuple[str, list[dict]]:
    """One line per caller: path:line, enclosing function, the calling line."""
    edges = _call_edges(repo_id, name)
    if not edges:
        if _definition(repo_id, name):
            return f"No callers of {name} found in the call graph.", []
        return f"{name} was not found in the index.", []

    records = chunk_store.load_records(repo_id)
    file_lines = {}
    out = []
    preview = []
    for edge in edges:
        path = edge["caller_file"]
        if path not in file_lines:
            file_lines[path] = _file_lines(records, path)
        code = file_lines[path].get(edge["line"], "").strip()[:MAX_LINE_CHARS]
        out.append(f"{path}:{edge['line']}  {edge['caller_sym']}  {code}")
        _add_preview(preview, path, edge["line"], edge["caller_sym"])
    return _cap("\n".join(out), "use a qualified name such as Class.method"), preview


def callees_of(repo_id: str, name: str) -> tuple[str, list[dict]]:
    """One line per callee, with path:line where it is defined."""
    edges = graph_service.callees(repo_id, name)
    if not edges:
        if _definition(repo_id, name):
            return f"{name} calls nothing recorded in the call graph.", []
        return f"{name} was not found in the index.", []

    wanted = set()
    for edge in edges:
        wanted.add(edge["callee_file"])
    definitions = _definitions(chunk_store.load_records(repo_id), wanted)

    out = []
    preview = []
    unresolved = []
    seen = set()
    for edge in edges:
        key = (edge["callee_sym"], edge["callee_file"])
        if key in seen:
            continue
        seen.add(key)
        if not edge["callee_file"]:
            unresolved.append(edge["callee_sym"])
            continue
        record = definitions.get((edge["callee_file"], edge["callee_sym"]))
        where = edge["callee_file"]
        if record:
            where += f":{record['start_line']}"
        out.append(f"{edge['callee_sym']}  {where}")
        _add_preview(preview, edge["caller_file"], edge["line"], edge["callee_sym"])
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


# ─── Scenes ────────────────────────────────────────────────────────────────────
# What a call looked at, for the user's drawing: files with line numbers and pieces of code.
# Built apart from the tools above and never sent to the planner.

def _code(code: str, start: int, end: int, count: int) -> list[list]:
    """[[number, text], ...] for the first lines of a stored chunk that are in the file."""
    out = []
    for number, text in number_lines(code, start, end):
        if number is not None and len(out) < count:
            out.append([number, text.rstrip()[:SCENE_LINE_CHARS]])
    return out


def _piece(path: str, start: int, end: int, name: str, line: int | None, code: list[list]) -> dict:
    return {"file": path, "start": start, "end": end, "name": name, "line": line, "code": code}


def _chunk_piece(chunk, count: int) -> dict:
    """A piece for a whole definition, at its first lines."""
    code = _code(chunk.code, chunk.start_line, chunk.end_line, count)
    return _piece(chunk.file_path, chunk.start_line, chunk.end_line, symbol_base(chunk.symbol), None, code)


def _scene_search(repo_id: str, query: str, preview: list[dict]) -> dict:
    if not query:
        return {"files": [], "pieces": []}
    records = chunk_store.load_records(repo_id)
    lines = {}      # file -> numbers of its lines with the text, none twice
    seen = set()
    for record in records:
        for number, line in chunk_lines(record):
            key = (record["file_path"], number)
            if query in line and key not in seen:
                seen.add(key)
                lines.setdefault(record["file_path"], []).append(number)
    if not lines:
        # The preview holds file and first line of the similar chunks the search found.
        pieces = []
        for item in preview[:SCENE_PIECES]:
            for record in records:
                if record["file_path"] == item["file"] and record["start_line"] == item["line"]:
                    code = _code(record["code"], record["start_line"], record["end_line"], SCENE_SIMILAR_LINES)
                    pieces.append(_piece(record["file_path"], record["start_line"], record["end_line"],
                                         symbol_base(record["symbol"]), None, code))
                    break
        return {"files": [], "pieces": pieces}
    files = []
    for path in sorted(lines, key=lambda path: (-len(lines[path]), path))[:SCENE_FILES]:
        files.append({"file": path, "lines": sorted(lines[path])[:SCENE_FILE_LINES]})
    return {"files": files, "pieces": []}


def _scene_find_symbol(repo_id: str, name: str) -> dict:
    pieces = []
    for match in symbol_lookup.lookup(repo_id, name, k=SCENE_PIECES):
        if match.match_type != "bm25":
            pieces.append(_chunk_piece(match.chunk, SCENE_DEFINITION_LINES))
    return {"files": [], "pieces": pieces}


def _scene_callers_of(repo_id: str, name: str) -> dict:
    edges = _call_edges(repo_id, name)
    if not edges:
        return {"files": [], "pieces": []}
    pieces = []
    asked = _definition(repo_id, name)
    if asked:
        pieces.append(_chunk_piece(asked, SCENE_DEFINITION_LINES))
    records = chunk_store.load_records(repo_id)
    callers = 0
    for edge in edges:
        if not edge["line"] or callers == SCENE_PIECES:
            continue
        callers += 1
        file_lines = _file_lines(records, edge["caller_file"])
        code = []
        for number in range(edge["line"], edge["line"] + SCENE_CALLER_LINES):
            if number in file_lines:
                code.append([number, file_lines[number].rstrip()[:SCENE_LINE_CHARS]])
        around = smallest_chunk(records, edge["caller_file"], edge["line"])
        if around:
            pieces.append(_piece(edge["caller_file"], around["start_line"], around["end_line"],
                                 symbol_base(around["symbol"]), edge["line"], code))
        else:
            last = code[-1][0] if code else edge["line"]
            pieces.append(_piece(edge["caller_file"], edge["line"], last, edge["caller_sym"], edge["line"], code))
    return {"files": [], "pieces": pieces}


def _scene_callees_of(repo_id: str, name: str) -> dict:
    edges = graph_service.callees(repo_id, name)
    if not edges:
        return {"files": [], "pieces": []}
    pieces = []
    asked = _definition(repo_id, name)
    if asked:
        pieces.append(_chunk_piece(asked, SCENE_DEFINITION_LINES))
    wanted = set()
    for edge in edges:
        wanted.add(edge["callee_file"])
    definitions = _definitions(chunk_store.load_records(repo_id), wanted)
    seen = set()
    called = 0
    for edge in edges:
        key = (edge["callee_file"], edge["callee_sym"])
        if key in seen or key not in definitions or called == SCENE_PIECES:
            continue
        seen.add(key)
        called += 1
        record = definitions[key]
        code = _code(record["code"], record["start_line"], record["end_line"], SCENE_CALLEE_LINES)
        pieces.append(_piece(record["file_path"], record["start_line"], record["end_line"],
                             symbol_base(record["symbol"]), None, code))
    return {"files": [], "pieces": pieces}


def _scene_read_lines(repo_id: str, path: str, line_start: int, line_end: int) -> dict:
    path = path.replace("\\", "/").removeprefix("./")
    line_start = max(line_start, 1)
    line_end = min(line_end, line_start + MAX_LINES - 1)
    records = chunk_store.load_records(repo_id)
    lines = _file_lines(records, path)
    code = []
    first = 0
    last = 0
    for number in range(line_start, line_end + 1):
        if number in lines:
            if first == 0:
                first = number
            last = number
            if len(code) < SCENE_READ_LINES:
                code.append([number, lines[number].rstrip()[:SCENE_LINE_CHARS]])
    if not first:
        return {"files": [], "pieces": []}
    around = smallest_chunk(records, path, first)
    name = symbol_base(around["symbol"]) if around else ""
    return {"files": [], "pieces": [_piece(path, first, last, name, None, code)]}


_SCENES = {
    "search": _scene_search, "find_symbol": _scene_find_symbol, "callers_of": _scene_callers_of,
    "callees_of": _scene_callees_of, "read_lines": _scene_read_lines,
}


def scene(repo_id: str, action: str, arguments: dict, preview: list[dict]) -> dict:
    """The scene of a finished call. If it cannot be built: logged, and both lists empty."""
    try:
        build = _SCENES[action]
        if action == "read_lines":
            return build(repo_id, arguments["path"], arguments["line_start"], arguments["line_end"])
        if action == "search":
            return build(repo_id, arguments["text"], preview)
        return build(repo_id, arguments["text"])
    except Exception:  # noqa: BLE001
        logger.exception("Scene failed for %s", action)
        return {"files": [], "pieces": []}
