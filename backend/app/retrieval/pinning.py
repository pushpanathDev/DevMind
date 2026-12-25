"""Pinning: add chunks for named symbols, their callers, used constants and overview docs to the results."""

from __future__ import annotations

import logging
import re

from ..domain import NOT_SOURCE_DIRS, RetrievedChunk, bare_name, classify_chunk_type, symbol_base
from ..services import graph_service, symbol_lookup
from . import hybrid
from .chunk_cut import chunk_lines, cut_around, number_lines, shows_line, smallest_chunk

logger = logging.getLogger("devmind.query")

# ─── Exact names: symbols the question names go first ────────────────────────
# Vector and keyword search can miss a chunk even when the question names it
# exactly (eval r06: "StateGraph.validate"). Names are taken from code-like
# tokens; a bare name that matches more than two definitions is skipped.
_NAMED_SYMBOL_RE = re.compile(
    r"`([^`\s]+)`"                                   # `inline code`
    r"|\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)\b"        # Class.method
    r"|\b([A-Za-z_]\w*)\(\)"                         # name()
    r"|\b([a-z0-9]+_[a-z0-9_]+)\b"                   # snake_case
    r"|\b([A-Z][a-z0-9]+[A-Z]\w*)\b"                 # CamelCase
    r"|\b([A-Z]\w+)\s+(?:class|object|type|enum|exception|error|decorator)\b"  # the Send class
    r"|\b([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b"              # CONSTANT_NAME
)
_FILE_EXT_RE = re.compile(r"\.(?:py|pyi|js|jsx|ts|tsx|go|rs|java|rb|md|json|toml|ya?ml|txt|cfg)$")
_NOT_NAMES = {
    "What", "Which", "When", "Where", "Why", "How", "Who", "The", "This", "That", "These",
    "Those", "There", "Then", "And", "But", "For", "Each", "Every", "Some", "Any", "Its",
}
_MAX_PINNED_NAMES = 3
_MAX_PINNED_CHUNKS = 4
_MAX_WINDOWS_PER_SYMBOL = 2


def named_symbols(question: str) -> list[str]:
    names: list[str] = []
    for match in _NAMED_SYMBOL_RE.finditer(question):
        name = match.group(match.lastindex).strip("().,:;")      # only one group matches
        if _FILE_EXT_RE.search(name) or "/" in name or len(name) < 3 or name in _NOT_NAMES:
            continue
        if name not in names:
            names.append(name)
    return names


# ─── Callers: "what calls X", "who uses X", "where is X called", "callers of X" ──
_CALLED_NAME = r"(?P<the>the\s+)?(?!(?:it|this|that|them)\b)`?(?P<name>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(?:\(\))?`?"
_CALLER_QUESTION_RES = (
    re.compile(r"\b(?:who|what|which)\s+(?:(?:code|functions?|methods?|classes|files|places)\s+)?"
               r"(?:calls?|uses?)\s+" + _CALLED_NAME, re.IGNORECASE),
    re.compile(r"\bcallers\s+of\s+" + _CALLED_NAME, re.IGNORECASE),
    re.compile(r"\bwhere\s+(?:is|are)\s+" + _CALLED_NAME
               + r"(?=(?:\s+(?:function|method|class))?\s+(?:called|used)\b)", re.IGNORECASE),
)
# A plain word ("who calls render?") counts as a name only in front of one of these.
_KIND_WORD_RE = re.compile(r"\s+(?:function|method|class)\b")
_NAME_END_RE = re.compile(r"\s*(?:$|[?.,;:!)]|(?:and|or|in|from|called|used|function|method|class)\b)")
_MAX_CALLER_PLACES = 8
_LINES_AFTER_CALL = 25     # the result is often used well after the call


def called_name(question: str) -> str:
    """The function whose callers the question asks for, or ""."""
    for pattern in _CALLER_QUESTION_RES:
        match = pattern.search(question)
        if not match:
            continue
        end = _KIND_WORD_RE if match.group("the") else _NAME_END_RE
        if match.group("name") in named_symbols(question) or end.match(question, match.end()):
            return match.group("name")
    return ""


def focus_names(question: str) -> list[str]:
    """The code names in the question as they appear in code: Class.method -> method."""
    names = []
    for name in named_symbols(question) + [called_name(question)]:
        bare = name.rsplit(".", 1)[-1]
        if len(bare) >= 3 and bare not in names:
            names.append(bare)
    return names


def add_callers(repo_id: str, question: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Questions about the callers of a function: append the calls that no chunk shows yet."""
    name = called_name(question)
    if not name:
        return chunks
    records = symbol_lookup._load_records(repo_id)
    in_source = []
    in_tests = []
    for edge in graph_service.callers(repo_id, name):
        if edge["edge_type"] != "call":
            continue
        record = smallest_chunk(records, edge["caller_file"], edge["line"])
        if record is None:
            continue
        place = (edge["caller_file"], edge["line"], record)
        if record["chunk_type"] == "test" or "tests" in edge["caller_file"].split("/"):
            in_tests.append(place)
        else:
            in_source.append(place)
    in_source.sort(key=lambda place: place[:2])
    in_tests.sort(key=lambda place: place[:2])

    score = min((chunk.score for chunk in chunks), default=0.0) - 0.01
    added = []
    for path, line, record in in_source + in_tests:
        piece, text = cut_around(record, line, "callgraph", _LINES_AFTER_CALL)
        shown = False
        for chunk in chunks + added:
            if shows_line(chunk, path, line, text):
                shown = True
        if not shown and len(added) < _MAX_CALLER_PLACES:
            piece.score = score
            if (path, line, record) in in_source:
                piece.sources.append("caller")      # shown in full, before the tests
            added.append(piece)
    return chunks + added


def _definition_keys(records: list[dict]) -> list[tuple[str, str]]:
    """The (file, symbol) pairs of these records, without repeats."""
    keys: list[tuple[str, str]] = []
    for record in records:
        key = (record["file_path"], symbol_base(record["symbol"]))
        if key not in keys:
            keys.append(key)
    return keys


def _definitions_for(name: str, others: list[str], usable: list[dict], include_peripheral: bool) -> list[dict]:
    """Records for `name`, or [] when it is unknown or too ambiguous."""
    # Find by name: "compile" also matches "StateGraph.compile".
    found = []
    for record in usable:
        base = symbol_base(record["symbol"])
        if base == name or base.endswith("." + name):
            found.append(record)
    # Nothing found: try the part before the last dot (Command.PARENT -> Command).
    if not found and "." in name:
        return _definitions_for(name.rsplit(".", 1)[0], others, usable, include_peripheral)
    # Drop SDK, example and CLI files, unless that would leave nothing.
    if not include_peripheral:
        core = []
        for record in found:
            if not hybrid.is_peripheral(record["file_path"]):
                core.append(record)
        if core:
            found = core
    # Prefer records whose symbol is exactly the name.
    exact = []
    for record in found:
        if symbol_base(record["symbol"]) == name:
            exact.append(record)
    if exact:
        found = exact
    # More than two definitions: keep those inside the other named symbols,
    # e.g. "In create_react_agent, how does should_continue ..." -> the one inside it.
    if len(_definition_keys(found)) > 2:
        inside = []
        for record in found:
            for other in others:
                if other in symbol_base(record["symbol"]):
                    inside.append(record)
                    break
        found = inside
    if len(_definition_keys(found)) > 2:
        return []
    return found


def _symbol_records(name: str, others: list[str], usable: list[dict], include_peripheral: bool) -> list[dict]:
    """The records to pin for one name: up to two per definition, in pin order."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for record in _definitions_for(name, others, usable, include_peripheral):
        groups.setdefault((record["file_path"], symbol_base(record["symbol"])), []).append(record)
    def length(record: dict) -> int:
        return record["end_line"] - record["start_line"]

    result = []
    for group in groups.values():
        windowed = False
        for record in group:
            if ":" in record["symbol"]:
                windowed = True
        if windowed:     # windows of one long definition: in line order
            group.sort(key=lambda record: record["start_line"])
        else:            # overloads, several whole definitions: the longest is the real one
            group.sort(key=length, reverse=True)
        result.extend(group[:_MAX_WINDOWS_PER_SYMBOL])
    return result


def pin_named_symbols(repo_id: str, question: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    names = named_symbols(question)
    if not names:
        return chunks
    records = symbol_lookup._load_records(repo_id)
    include_tests = hybrid.mentions_tests(question)
    include_peripheral = hybrid.mentions_peripheral(question)
    # Records with a line number; test files only when the question asks about tests.
    usable = []
    for record in records:
        if record.get("start_line", 0) <= 0:
            continue
        chunk_type = record.get("chunk_type") or classify_chunk_type(record["file_path"], "")
        if include_tests or chunk_type != "test":
            usable.append(record)

    pinned: list[RetrievedChunk] = []
    top = max((chunk.score for chunk in chunks), default=1.0)
    constants = _constant_definitions(records)
    for name in names[:_MAX_PINNED_NAMES]:
        if name in constants:   # a module constant: the chunk that assigns it
            if len(pinned) < _MAX_PINNED_CHUNKS:
                pinned.append(RetrievedChunk.from_record(constants[name][0], score=top + 0.01, source="symbol"))
            continue
        others = []
        for n in names:
            if n != name:
                others.append(n)
        for record in _symbol_records(name, others, usable, include_peripheral):
            if len(pinned) < _MAX_PINNED_CHUNKS:
                pinned.append(RetrievedChunk.from_record(record, score=top + 0.01, source="symbol"))
    if not pinned:
        return chunks
    pinned_ids = set()
    pinned_symbols = []
    for chunk in pinned:
        pinned_ids.add(chunk.id)
        pinned_symbols.append(chunk.symbol)
    logger.debug("Exact-name lookup pinned %s", pinned_symbols)
    rest = []
    for chunk in chunks:
        if chunk.id not in pinned_ids:
            rest.append(chunk)
    return pinned + rest


# ─── Constants used by the retrieved code ────────────────────────────────────
# Error messages, defaults and keys are often module constants used by a helper
# of the retrieved function (eval r20: _execute_tool_async -> _handle_tool_error
# -> TOOL_CALL_ERROR_TEMPLATE). The call graph records calls, not constants.
_CONSTANT_DEF_RE = re.compile(r"^([A-Z][A-Z0-9]*_[A-Z0-9_]+)\s*(?::[^=\n]+)?=", re.MULTILINE)
_CONSTANT_USE_RE = re.compile(r"\b([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b")
_CALL_NAME_RE = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_CONSTANT_SCAN_TOP = 5        # retrieved code chunks whose constants are followed
_MAX_CONSTANT_CHUNKS = 2      # constant definitions added
_MAX_HELPER_CHUNKS = 2        # same-file helpers added because they use a constant


def _constant_definitions(records: list[dict]) -> dict[str, list[dict]]:
    """CONSTANT_NAME -> module-level chunks that assign it."""
    defs: dict[str, list[dict]] = {}
    for record in records:
        if (record.get("symbol") or "").startswith("<module>"):
            for match in _CONSTANT_DEF_RE.finditer(record.get("code") or ""):
                defs.setdefault(match.group(1), []).append(record)
    return defs


def _used_constants(code: str) -> list[str]:
    """The constants that the code uses but does not assign itself, in the order of use."""
    assigned = set()
    for match in _CONSTANT_DEF_RE.finditer(code):
        assigned.add(match.group(1))
    names = []
    for name in _CONSTANT_USE_RE.findall(code):
        if name not in assigned and name not in names:
            names.append(name)
    return names


def _constant_record(name: str, file_path: str, defs: dict[str, list[dict]]) -> dict | None:
    """The chunk that assigns the constant: the one in this file, or the only one of the repo."""
    records = defs.get(name, [])
    for record in records:
        if record["file_path"] == file_path:
            return record
    if len(records) == 1:
        return records[0]
    return None


def _missing_constants(code: str, file_path: str, defs: dict[str, list[dict]], known_ids: set[str]) -> list[dict]:
    """The chunks that assign the constants used by the code, without those already in the results."""
    missing = []
    for name in _used_constants(code):
        record = _constant_record(name, file_path, defs)
        if record and record["id"] not in known_ids and record not in missing:
            missing.append(record)
    return missing


def add_used_constants(repo_id: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Append the constant definitions the top chunks use, directly or through a same-file helper."""
    records = symbol_lookup._load_records(repo_id)
    defs = _constant_definitions(records)
    if not defs:
        return chunks
    functions_by_file: dict[str, list[dict]] = {}
    for record in records:
        symbol = record.get("symbol") or ""
        is_code = record.get("chunk_type", "code") == "code"
        if is_code and record.get("start_line", 0) > 0 and not symbol.startswith("<module>"):
            functions_by_file.setdefault(record["file_path"], []).append(record)

    known_ids = set()
    code_chunks = []
    for chunk in chunks:
        known_ids.add(chunk.id)
        if chunk.chunk_type == "code":
            code_chunks.append(chunk)
    lowest_score = min((chunk.score for chunk in chunks), default=0.0)
    added: list[RetrievedChunk] = []
    constant_count = 0
    helper_count = 0

    def add(record: dict) -> None:
        added.append(RetrievedChunk.from_record(record, score=lowest_score - 0.01, source="constant"))
        known_ids.add(record["id"])

    for chunk in code_chunks[:_CONSTANT_SCAN_TOP]:
        # 1. The constants that the chunk uses itself.
        for record in _missing_constants(chunk.code, chunk.file_path, defs, known_ids):
            if constant_count < _MAX_CONSTANT_CHUNKS:
                add(record)
                constant_count += 1

        # 2. The functions of the same file that it calls, each with the first constant it uses.
        called = set(_CALL_NAME_RE.findall(chunk.code))
        called.discard(bare_name(chunk.symbol))      # its own name is in the def line
        for helper in functions_by_file.get(chunk.file_path, []):
            if helper_count >= _MAX_HELPER_CHUNKS or constant_count >= _MAX_CONSTANT_CHUNKS:
                break
            if bare_name(helper["symbol"]) not in called or helper["id"] in known_ids:
                continue
            missing = _missing_constants(helper.get("code") or "", chunk.file_path, defs, known_ids)
            if missing:
                add(helper)
                helper_count += 1
                add(missing[0])
                constant_count += 1
    if added:
        added_symbols = []
        for chunk in added:
            added_symbols.append(chunk.symbol)
        logger.debug("Added %d constant/helper chunk(s): %s", len(added), added_symbols)
    return chunks + added


# ─── Overview questions: the README and the main code ────────────────────────
OVERVIEW_CODE_PARTS = 8
_OVERVIEW_README_SECTIONS = 2     # for a repo without call edges; the others get one
_PARTS_PER_FILE = 2
_MIN_SENTENCE_WORDS = 5
# `x.get()` on a plain dict is stored as a call to any method named get.
_BUILTIN_METHODS = set(dir(dict)) | set(dir(list)) | set(dir(set)) | set(dir(str))
_README_MARKUP_RE = re.compile(r"<[^>]+>|!?\[[^\]]*\]\([^)]*\)")     # HTML tags, images and links


def _links(place: tuple[str, str], others: set) -> int:
    """How many functions these are; those in other files count twice."""
    total = 0
    for path, _ in others:
        total += 1 if path == place[0] else 2
    return total


def _main_record(definitions: dict[str, list[dict]]) -> dict:
    """The record to show for one name of a file; a long function is put together from its windows."""
    def lines(records: list[dict]) -> int:
        return sum(record["end_line"] - record["start_line"] + 1 for record in records)

    # Same name twice in a file (BaseAdapter.send, HTTPAdapter.send): the longest is the real one.
    records = max(definitions.values(), key=lines)
    windows = []
    for record in records:
        if ":" in record["symbol"]:      # without it: an @overload stub next to the windows
            windows.append(record)
    if not windows:
        return max(records, key=lambda record: lines([record]))

    windows.sort(key=lambda record: record["start_line"])
    code = []
    last = windows[0]["start_line"] - 1
    for window in windows:
        for number, text in chunk_lines(window):
            if number <= last:      # windows overlap
                continue
            if number > last + 1:
                code.append(f"    ... [lines {last + 1}-{number - 1}: docstring or inner definition, indexed separately]")
            code.append(text)
            last = number
    symbol = symbol_base(windows[0]["symbol"])
    return dict(windows[0], symbol=symbol, kind="function", end_line=last, code="\n".join(code))


def _source_calls(repo_id: str) -> tuple[dict, list[tuple]]:
    """The definitions in the source code by place, and the calls between them as (caller, callee, line).

    A place is (file, bare name), as in the call graph.
    """
    definitions: dict[tuple[str, str], dict[str, list[dict]]] = {}
    for record in symbol_lookup._load_records(repo_id):
        folders = record["file_path"].lower().split("/")[:-1]
        if record["chunk_type"] != "code" or NOT_SOURCE_DIRS & set(folders):
            continue
        base = symbol_base(record["symbol"])
        place = (record["file_path"], bare_name(base))
        definitions.setdefault(place, {}).setdefault(base, []).append(record)

    calls = []
    for caller_file, caller_sym, callee_file, callee_sym, line in graph_service.all_calls(repo_id):
        caller = (caller_file, caller_sym)
        callee = (callee_file, callee_sym)
        if caller == callee or callee_sym in _BUILTIN_METHODS:
            continue
        if caller in definitions and callee in definitions:
            calls.append((caller, callee, line))
    return definitions, calls


def main_code(repo_id: str) -> list[dict]:
    """The records of the functions that hold the repo together, best first; [] without call edges.

    Score: (1 + callers) * functions reached within two calls. Callers alone would pick
    small helpers.
    """
    definitions, calls = _source_calls(repo_id)
    called: dict[tuple[str, str], set] = {}
    callers: dict[tuple[str, str], set] = {}
    for caller, callee, _ in calls:
        called.setdefault(caller, set()).add(callee)
        callers.setdefault(callee, set()).add(caller)

    scores = {}
    for place in called:
        reached = set(called[place])
        for callee in called[place]:
            reached |= called.get(callee, set())
        reached.discard(place)
        scores[place] = (1 + _links(place, callers.get(place, set()))) * _links(place, reached)

    parts = []
    per_file: dict[str, int] = {}
    # SDK, client and CLI code comes after the main package, as in the normal search.
    for place in sorted(scores, key=lambda p: (hybrid.is_peripheral(p[0]), -scores[p], p)):
        path = place[0]
        if len(parts) == OVERVIEW_CODE_PARTS:
            break
        if per_file.get(path, 0) == _PARTS_PER_FILE:
            continue
        per_file[path] = per_file.get(path, 0) + 1
        parts.append(_main_record(definitions[place]))
    return parts


def part_links(repo_id: str, chunks: list[RetrievedChunk]) -> list[dict]:
    """The calls from one main code part to another, direct or through one function in between.

    Best caller first, then by line. A link has the chunks of the caller and the callee, the
    line and the text of the call in the caller, and the function in between ("" when direct).
    """
    parts = {}
    for chunk in chunks:
        if "overview" in chunk.sources and chunk.chunk_type == "code":
            parts[(chunk.file_path, bare_name(chunk.symbol))] = chunk
    if len(parts) < 2:
        return []
    definitions, calls = _source_calls(repo_id)
    calls_of: dict[tuple[str, str], list] = {}
    for caller, callee, line in sorted(calls, key=lambda call: call[2]):
        calls_of.setdefault(caller, []).append((line, callee))

    links = []
    for place, part in parts.items():
        texts = dict(number_lines(part.code, part.start_line, part.end_line))
        direct = set()
        for line, callee in calls_of.get(place, []):
            if callee in parts and line in texts:
                direct.add(callee)
        linked = set()
        for line, callee in calls_of.get(place, []):
            if line not in texts:       # in another function with the same name
                continue
            targets = [(callee, "")]
            if callee not in parts:
                targets = []
                between = symbol_base(_main_record(definitions[callee])["symbol"])
                for _, target in calls_of.get(callee, []):
                    if target in parts and target != place and target not in direct:
                        targets.append((target, between))
            for target, between in targets:
                if target not in linked:
                    linked.add(target)
                    links.append({"caller": part, "callee": parts[target], "between": between,
                                  "line": line, "text": texts[line].strip()})
    return links


def call_flow(links: list[dict]) -> list[dict]:
    """The links from the part that reaches the most others, in the order the calls run.

    Links come best caller first, so the better score wins a tie. [] for fewer than three links.
    """
    links_of: dict[str, list[dict]] = {}
    for link in links:
        links_of.setdefault(link["caller"].id, []).append(link)
    best = []
    most = 0
    for start in links_of:
        flow = []
        reached = {start}
        waiting = links_of[start][::-1]
        while waiting:
            link = waiting.pop()
            flow.append(link)
            callee = link["callee"].id
            if callee not in reached:       # its own calls run before the next line of the caller
                reached.add(callee)
                waiting.extend(links_of.get(callee, [])[::-1])
        if len(reached) > most:
            most = len(reached)
            best = flow
    return best if len(best) >= 3 else []


def _readme_start(readme: list[dict]) -> list[dict]:
    """One README section, from its first sentence on: a logo or badges say nothing about the project."""
    for record in readme:
        lines = record["code"].split("\n")
        for i, line in enumerate(lines):
            if len(_README_MARKUP_RE.sub("", line).split()) >= _MIN_SENTENCE_WORDS:
                return [dict(record, start_line=record["start_line"] + i, code="\n".join(lines[i:]))]
    return readme[:1]


def pin_overview(repo_id: str, chunks: list[RetrievedChunk], code: list[dict]) -> list[RetrievedChunk]:
    """Overview questions: the start of the root README goes first, then the main code.

    The reranker is trained on passages, not on "what is this repo" vs. code, and
    eval r21 got unrelated code instead of the README.
    """
    readme = []
    for record in symbol_lookup._load_records(repo_id):
        if record["file_path"].lower() in ("readme.md", "readme.rst", "readme.txt", "readme"):
            readme.append(record)
    readme.sort(key=lambda record: record.get("start_line", 0))
    sections = _readme_start(readme) if code else readme[:_OVERVIEW_README_SECTIONS]
    top = max((chunk.score for chunk in chunks), default=1.0)
    pinned = []
    pinned_ids = set()
    for record in sections + code:
        pinned.append(RetrievedChunk.from_record(record, score=top + 0.01, source="overview"))
        pinned_ids.add(record["id"])
    code_keys = _definition_keys(code)
    rest = []
    for chunk in chunks:
        # A hit can be one window of a function that is already there as a whole.
        if chunk.id not in pinned_ids and (chunk.file_path, symbol_base(chunk.symbol)) not in code_keys:
            rest.append(chunk)
    return pinned + rest
