"""AST-aware chunking via tree-sitter-language-pack.

Instead of naive fixed-size text windows, we split code along its structure:
functions, classes, and methods become individual chunks so retrieval and
citations land on a meaningful unit. Oversized definitions are recursively
broken into nested definitions, then line-windowed as a last resort. Files we
cannot parse (or that contain no definitions) fall back to line windows so no
source is dropped.
"""

from __future__ import annotations

import hashlib
import logging
import re

from ..config import get_settings
from ..domain import Chunk
from .walker import SourceFile, read_text

logger = logging.getLogger("devmind.chunker")

# Map our internal language label -> tree-sitter grammar name.
_GRAMMAR = {
    "python":     "python",
    "javascript": "javascript",
    "typescript": "typescript",
    "tsx":        "tsx",
    "go":         "go",
    "rust":       "rust",
    "java":       "java",
    "c":          "c",
    "cpp":        "cpp",
    "c_sharp":    "c_sharp",
    "ruby":       "ruby",
    "php":        "php",
    "kotlin":     "kotlin",
    "scala":      "scala",
    "swift":      "swift",
}

_DEF_TYPES: dict[str, set[str]] = {
    "python": {"function_definition", "class_definition", "decorated_definition"},
    "javascript": {
        "function_declaration", "generator_function_declaration",
        "function_expression", "arrow_function",
        "class_declaration", "method_definition",
    },
    "go": {
        "function_declaration",   # func foo()
        "method_declaration",     # func (r Recv) foo()
        "type_declaration",       # type Foo struct { … }
    },
    "rust": {
        "function_item",   # fn foo()
        "impl_item",       # impl Foo { … }
        "struct_item",     # struct Foo { … }
        "enum_item",       # enum Foo { … }
        "trait_item",      # trait Foo { … }
    },
    "java": {
        "method_declaration",
        "constructor_declaration",
        "class_declaration",
        "interface_declaration",
        "enum_declaration",
        "record_declaration",
    },
    "c":   {"function_definition"},
    "cpp": {
        "function_definition",
        "class_specifier",       # class Foo { … };
    },
    "c_sharp": {
        "method_declaration",
        "constructor_declaration",
        "class_declaration",
        "interface_declaration",
        "struct_declaration",
        "record_declaration",
        "enum_declaration",
    },
    "ruby": {
        "method",           # def foo
        "singleton_method", # def self.foo
        "class",            # class Foo
        "module",           # module Foo
    },
    "php": {
        "function_definition",
        "method_declaration",
        "class_declaration",
    },
    "kotlin": {
        "function_declaration",
        "class_declaration",
        "object_declaration",
        "secondary_constructor",
    },
    "scala": {
        "function_definition",
        "class_definition",
        "object_definition",
        "trait_definition",
    },
    "swift": {
        "function_declaration",
        "class_declaration",
        "struct_declaration",
        "protocol_declaration",
        "extension_declaration",
    },
}
# typescript/tsx share the JS definition set (superset is fine).
_DEF_TYPES["typescript"] = _DEF_TYPES["javascript"]
_DEF_TYPES["tsx"] = _DEF_TYPES["javascript"]

_KIND: dict[str, str] = {
    # Python / JS / TS
    "function_definition":          "function",
    "class_definition":             "class",
    "function_declaration":         "function",
    "generator_function_declaration": "function",
    "function_expression":          "function",
    "arrow_function":               "arrow_function",
    "class_declaration":            "class",
    "method_definition":            "method",
    # Go
    "method_declaration":           "method",
    "type_declaration":             "type",
    # Rust
    "function_item":                "function",
    "impl_item":                    "impl",
    "struct_item":                  "struct",
    "enum_item":                    "enum",
    "trait_item":                   "trait",
    # Java / C#
    "constructor_declaration":      "constructor",
    "interface_declaration":        "interface",
    "enum_declaration":             "enum",
    "record_declaration":           "record",
    "struct_declaration":           "struct",
    # C++
    "class_specifier":              "class",
    # Ruby
    "method":                       "method",
    "singleton_method":             "method",
    "module":                       "module",
    # Kotlin / Scala / Swift
    "object_declaration":           "object",
    "object_definition":            "object",
    "trait_definition":             "trait",
    "protocol_declaration":         "protocol",
    "extension_declaration":        "extension",
    "struct_declaration":           "struct",
}

_parser_cache: dict[str, object] = {}


def _get_root(tree):
    """
    Return the root Node from a tree-sitter Tree, handling API version differences.

    tree-sitter older: Tree.root_node is a @property  → access directly
    tree-sitter newer: Tree.root_node is a C method   → must call it: root_node()

    Without this guard, the bound method object is passed into _collect where
    child.type raises "'builtin_function_or_method' object has no attribute 'type'".
    """
    root = tree.root_node
    return root() if callable(root) else root


def _named_children(node) -> list:
    """Return named children list, handling both @property and method API styles."""
    children = node.named_children
    return children() if callable(children) else children


def _node_text(node) -> str | None:
    """
    Decode node.text safely across tree-sitter API versions.

    tree-sitter < 0.24: node.text → bytes  (must decode)
    tree-sitter >= 0.24: node.text → str   (already decoded)
    """
    if node is None or node.text is None:
        return None
    t = node.text
    if isinstance(t, bytes):
        return t.decode("utf-8", errors="replace")
    return str(t)


def _get_parser(language: str):
    grammar = _GRAMMAR.get(language)
    if grammar is None:
        return None
    if grammar not in _parser_cache:
        try:
            from tree_sitter import Parser as TSParser
            from tree_sitter_language_pack import get_language

            lang = get_language(grammar)
            parser = TSParser()
            parser.language = lang
            _parser_cache[grammar] = parser
        except Exception:
            _parser_cache[grammar] = None
    return _parser_cache[grammar]


def _chunk_id(repo_id: str, file_path: str, start: int, end: int, symbol: str) -> str:
    raw = f"{repo_id}:{file_path}:{start}:{end}:{symbol}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _inner_def(node):
    """For a decorated_definition, return the wrapped function/class node."""
    for child in _named_children(node):
        if child.type in {"function_definition", "class_definition"}:
            return child
    return None


def _node_name(node, language: str) -> str | None:
    if node.type == "decorated_definition":
        inner = _inner_def(node)
        return _node_name(inner, language) if inner is not None else None

    name_node = node.child_by_field_name("name")
    if name_node is not None:
        return _node_text(name_node)

    if node.type in {"arrow_function", "function_expression"}:
        parent = node.parent
        if parent is None:
            return None
        if parent.type == "variable_declarator":
            n = parent.child_by_field_name("name")
            return _node_text(n) if n else None
        if parent.type == "pair":
            k = parent.child_by_field_name("key")
            return _node_text(k) if k else None
        if parent.type == "assignment_expression":
            left = parent.child_by_field_name("left")
            return _node_text(left) if left else None
        return None
    return None


def _make_chunk(node, source: bytes, sf: SourceFile, repo_id: str, symbol: str) -> Chunk:
    start_line = node.start_point[0] + 1
    end_line = node.end_point[0] + 1
    code = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    if node.type == "decorated_definition":
        inner = _inner_def(node)
        kind = _KIND.get(inner.type, "block") if inner is not None else "block"
    else:
        kind = _KIND.get(node.type, "block")
    return Chunk(
        id=_chunk_id(repo_id, sf.rel_path, start_line, end_line, symbol),
        repo_id=repo_id,
        file_path=sf.rel_path,
        start_line=start_line,
        end_line=end_line,
        language=sf.language,
        symbol=symbol,
        kind=kind,
        code=code,
    )


def _window_split(
    lines: list[str],
    base_line: int,
    sf: SourceFile,
    repo_id: str,
    symbol_prefix: str,
) -> list[Chunk]:
    settings = get_settings()
    size = settings.window_lines
    overlap = settings.window_overlap
    step = max(1, size - overlap)
    chunks: list[Chunk] = []
    i = 0
    n = len(lines)
    while i < n:
        window = lines[i : i + size]
        if not window:
            break
        start_line = base_line + i
        end_line = base_line + i + len(window) - 1
        code = "\n".join(window)
        symbol = f"{symbol_prefix}:{start_line}-{end_line}" if symbol_prefix else f"L{start_line}-{end_line}"
        chunks.append(
            Chunk(
                id=_chunk_id(repo_id, sf.rel_path, start_line, end_line, symbol),
                repo_id=repo_id,
                file_path=sf.rel_path,
                start_line=start_line,
                end_line=end_line,
                language=sf.language,
                symbol=symbol,
                kind="block",
                code=code,
            )
        )
        if i + size >= n:
            break
        i += step
    return chunks


_HEADER_MAX_LINES = 40      # class signature + docstring + attributes shown in a header chunk
_SIGNATURE_CHARS = 120


def _is_class(node) -> bool:
    if node.type == "decorated_definition":
        inner = _inner_def(node)
        return inner is not None and _KIND.get(inner.type) == "class"
    return _KIND.get(node.type) == "class"


def _direct_defs(node, def_types: set[str]) -> list:
    """Definitions directly inside `node` (not inside a nested definition)."""
    found = []
    for child in _named_children(node):
        if child.type in def_types:
            found.append(child)
        else:
            found.extend(_direct_defs(child, def_types))
    return found


def _class_header_chunk(node, source: bytes, sf: SourceFile, repo_id: str, symbol: str) -> Chunk:
    """A searchable stand-in for a class too big to be one chunk.

    Holds the class's own lines up to its first method (signature, docstring,
    attributes) plus a list of method signatures with line numbers, so the
    class can be found by name and its methods located with read_file.
    """
    def_types = _DEF_TYPES.get(sf.language, set())
    methods = _direct_defs(node, def_types)
    start_line = node.start_point[0] + 1
    end_line = node.end_point[0] + 1
    body_end = (methods[0].start_point[0] if methods else node.end_point[0] + 1)
    header_end = min(body_end, start_line + _HEADER_MAX_LINES - 1)
    lines = source.decode("utf-8", errors="replace").split("\n")
    header = "\n".join(lines[start_line - 1 : header_end])

    method_lines = []
    for m in methods:
        target = _inner_def(m) if m.type == "decorated_definition" else m
        first = lines[(target or m).start_point[0]].strip()[:_SIGNATURE_CHARS]
        method_lines.append(f"#   L{m.start_point[0] + 1}: {first}")
    code = (
        f"{header}\n\n# class {symbol} spans lines {start_line}-{end_line} "
        f"({len(methods)} methods):\n" + "\n".join(method_lines)
    )
    return Chunk(
        id=_chunk_id(repo_id, sf.rel_path, start_line, header_end, symbol),
        repo_id=repo_id,
        file_path=sf.rel_path,
        start_line=start_line,
        end_line=max(start_line, header_end),
        language=sf.language,
        symbol=symbol,
        kind="class",
        code=code,
    )


def _collect(
    node, source: bytes, sf: SourceFile, repo_id: str, parent: str | None = None,
    spans: list[tuple[int, int, str]] | None = None,
) -> list[Chunk]:
    """Chunk definitions under `node`. Nested symbols are named Parent.child.

    Big definitions that are split into nested chunks are recorded in `spans`
    (start, end, symbol), so their own lines can be indexed afterwards.
    """
    settings = get_settings()
    def_types = _DEF_TYPES.get(sf.language, set())
    chunks: list[Chunk] = []

    for child in _named_children(node):
        if child.type in def_types:
            name = _node_name(child, sf.language)
            # Skip anonymous function expressions / arrows (noise).
            if name is None and child.type in {"arrow_function", "function_expression"}:
                continue
            name = name or "<anonymous>"
            symbol = f"{parent}.{name}" if parent else name

            n_lines = child.end_point[0] - child.start_point[0] + 1
            if n_lines <= settings.max_chunk_lines:
                chunks.append(_make_chunk(child, source, sf, repo_id, symbol))
            else:
                if _is_class(child):
                    chunks.append(_class_header_chunk(child, source, sf, repo_id, symbol))
                # Recurse from the wrapped definition, not the decorator wrapper:
                # otherwise the inner def is seen again and named "f.f".
                target = _inner_def(child) if child.type == "decorated_definition" else child
                nested = _collect(target or child, source, sf, repo_id, parent=symbol, spans=spans)
                if nested:
                    chunks.extend(nested)
                    if spans is not None:
                        spans.append((child.start_point[0] + 1, child.end_point[0] + 1, symbol))
                else:
                    code = source[child.start_byte : child.end_byte].decode(
                        "utf-8", errors="replace"
                    )
                    chunks.extend(
                        _window_split(
                            code.split("\n"),
                            child.start_point[0] + 1,
                            sf,
                            repo_id,
                            symbol,
                        )
                    )
        else:
            chunks.extend(_collect(child, source, sf, repo_id, parent=parent, spans=spans))

    return chunks


# ─── Lines outside any definition chunk ───────────────────────────────────────
# Module constants and the bodies of big functions that contain inner functions
# (LangGraph's Pregel.stream run loop) were never indexed.

_IMPORT_NODE_TYPES = {
    "import_statement", "import_from_statement", "future_import_statement", "import_declaration",
}
_CONSTANT_RE = re.compile(r"^[A-Z][A-Z0-9_]*\s*(?::[^=]+)?=")
_MIN_MODULE_RUN_LINES = 3    # shorter module-level runs are kept only if they define a constant


_MIN_DOCSTRING_LINES = 6       # shorter docstrings never fill a window
_DOCSTRING_WINDOW_SHARE = 0.8  # a window this much docstring is documentation
_DEF_LINE_RE = re.compile(r"^[ \t]*(?:async[ \t]+)?(?:def|class)[ \t]+\w", re.MULTILINE)


def _docstring_lines(root) -> set[int]:
    """Lines inside Python docstrings of _MIN_DOCSTRING_LINES or more."""
    lines: set[int] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in {"function_definition", "class_definition"}:
            body = node.child_by_field_name("body")
            first = _named_children(body)[0] if body is not None and _named_children(body) else None
            # Grammar versions differ: the docstring is a string, or a string
            # inside an expression_statement.
            string = first
            if first is not None and first.type == "expression_statement" and _named_children(first):
                string = _named_children(first)[0]
            if string is not None and string.type == "string":
                start, end = string.start_point[0] + 1, string.end_point[0] + 1
                if end - start + 1 >= _MIN_DOCSTRING_LINES:
                    lines.update(range(start, end + 1))
        stack.extend(_named_children(node))
    return lines


def _label_docstring_windows(chunks: list[Chunk], doc_lines: set[int]) -> None:
    """Windows that are mostly docstring become documentation, so code outranks them.

    create_react_agent's ~300-line docstring produced windows of pure usage notes
    that took the top ranks for questions about its code (eval r12, a6).
    """
    if not doc_lines:
        return
    for c in chunks:
        if c.kind != "block" or _DEF_LINE_RE.search(c.code):
            continue   # a window with the signature stays code
        span = range(c.start_line, c.end_line + 1)
        if sum(1 for n in span if n in doc_lines) >= _DOCSTRING_WINDOW_SHARE * len(span):
            c.kind = "docstring"
            c.chunk_type = "documentation"


def _import_lines(root) -> set[int]:
    lines: set[int] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in _IMPORT_NODE_TYPES:
            lines.update(range(node.start_point[0] + 1, node.end_point[0] + 2))
            continue
        stack.extend(_named_children(node))
    return lines


def _gap_chunks(
    chunks: list[Chunk], text: str, sf: SourceFile, repo_id: str,
    spans: list[tuple[int, int, str]], skip: set[int],
) -> list[Chunk]:
    """Chunks for meaningful lines that no definition chunk covers."""
    lines = text.split("\n")
    covered: set[int] = set()
    for c in chunks:
        covered.update(range(c.start_line, c.end_line + 1))

    def meaningful(n: int) -> bool:
        s = lines[n - 1].strip()
        return bool(s) and not s.startswith(("#", "//")) and n not in skip

    def owner(n: int) -> str | None:   # innermost split definition around line n
        best = None
        for s, e, sym in spans:
            if s <= n <= e and (best is None or e - s < best[1] - best[0]):
                best = (s, e, sym)
        return best[2] if best else None

    groups: dict[str | None, list[int]] = {}
    for n in range(1, len(lines) + 1):
        if n not in covered and meaningful(n):
            groups.setdefault(owner(n), []).append(n)

    out: list[Chunk] = []
    for sym, nums in groups.items():
        if sym is None:
            out.extend(_module_chunks(nums, lines, sf, repo_id))
        else:
            out.extend(_body_chunks(sym, set(nums), lines, chunks, sf, repo_id))
    return out


def _module_chunks(nums: list[int], lines: list[str], sf: SourceFile, repo_id: str) -> list[Chunk]:
    runs: list[list[int]] = []
    for n in nums:
        if runs and n - runs[-1][-1] <= 2:
            runs[-1].append(n)
        else:
            runs.append([n])
    out: list[Chunk] = []
    for run in runs:
        if len(run) < _MIN_MODULE_RUN_LINES and not any(_CONSTANT_RE.match(lines[n - 1]) for n in run):
            continue
        out.extend(_window_split(lines[run[0] - 1 : run[-1]], run[0], sf, repo_id, "<module>"))
    return out


def _body_chunks(
    sym: str, own: set[int], lines: list[str], chunks: list[Chunk], sf: SourceFile, repo_id: str,
) -> list[Chunk]:
    """The definition's own lines in order; inner definitions become one-line placeholders."""
    settings = get_settings()
    inner_lines = {i for c in chunks for i in range(c.start_line, c.end_line + 1)}
    entries: list[tuple[int, str]] = []
    first, last = min(own), max(own)
    n = first
    while n <= last:
        text = lines[n - 1].strip()
        is_own_comment = text.startswith(("#", "//")) and n not in inner_lines
        if n in own or not text or is_own_comment:
            entries.append((n, lines[n - 1]))
            n += 1
            continue
        inner = next((c for c in chunks if c.start_line <= n <= c.end_line), None)
        end = inner.end_line if inner else n
        while end + 1 <= last and end + 1 not in own and lines[end].strip():
            if lines[end].strip().startswith(("#", "//")) and end + 1 not in inner_lines:
                break   # the definition's own comment, kept as text
            end += 1
        indent = lines[n - 1][: len(lines[n - 1]) - len(lines[n - 1].lstrip())]
        name = inner.symbol.split(":")[0] if inner else "nested code"
        entries.append((n, f"{indent}... [lines {n}-{end}: {name}, indexed separately]"))
        n = end + 1

    size = settings.window_lines
    step = max(1, size - settings.window_overlap)
    out: list[Chunk] = []
    for i in range(0, len(entries), step):
        window = entries[i : i + size]
        if not any(num in own for num, _ in window):
            continue
        start, end = window[0][0], window[-1][0]
        symbol = f"{sym}:{start}-{end}"
        out.append(Chunk(
            id=_chunk_id(repo_id, sf.rel_path, start, end, symbol),
            repo_id=repo_id, file_path=sf.rel_path, start_line=start, end_line=end,
            language=sf.language, symbol=symbol, kind="block",
            code="\n".join(text for _, text in window),
        ))
        if i + size >= len(entries):
            break
    return out


def _chunk_markdown(sf: SourceFile, text: str, repo_id: str) -> list[Chunk]:
    """
    Split a markdown / RST / plain-text file into one chunk per heading section.
    Sections without a heading land in an "intro" chunk.
    Falls back to window-split if the file has no headings.
    """
    lines = text.split("\n")
    settings = get_settings()

    # Collect (title, start_line_1indexed, end_line_1indexed, lines_list)
    sections: list[tuple[str, int, int, list[str]]] = []
    cur_title = "(intro)"
    cur_lines: list[str] = []
    cur_start = 1
    has_headings = False

    for i, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        is_heading = (
            stripped.startswith("#")                  # Markdown  #/##/###
            or (len(lines) > i and lines[i].startswith("==="))  # RST underline
            or (len(lines) > i and lines[i].startswith("---") and stripped)
        )
        if is_heading and stripped.startswith("#"):
            has_headings = True
            if cur_lines:
                sections.append((cur_title, cur_start, i - 1, cur_lines))
            cur_title = stripped.lstrip("#").strip() or "(section)"
            cur_lines = [line]
            cur_start = i
        else:
            cur_lines.append(line)

    if cur_lines:
        sections.append((cur_title, cur_start, len(lines), cur_lines))

    # No headings → use window split
    if not has_headings:
        return _window_split(lines, 1, sf, repo_id, "")

    chunks: list[Chunk] = []
    for title, start, end, sec_lines in sections:
        # Skip empty sections
        if not any(l.strip() for l in sec_lines):
            continue
        # Large sections get window-split
        if len(sec_lines) > settings.window_lines * 2:
            chunks.extend(_window_split(sec_lines, start, sf, repo_id, title))
        else:
            code = "\n".join(sec_lines).strip()
            chunks.append(
                Chunk(
                    id=_chunk_id(repo_id, sf.rel_path, start, end, title),
                    repo_id=repo_id,
                    file_path=sf.rel_path,
                    start_line=start,
                    end_line=end,
                    language=sf.language,
                    symbol=title,
                    kind="section",
                    code=code,
                )
            )
    return chunks


# Languages that skip AST parsing and use the doc/text chunker instead.
# HTML/templates are included because they often contain embedded JS with real
# application logic — window-split captures this without needing an AST parser.
_DOC_LANGUAGES = {
    "markdown", "rst", "text", "toml", "json",
    "html", "css", "scss", "sass", "less",
    "yaml", "xml", "sql", "vue", "svelte",
}


def _is_minified_content(text: str) -> bool:
    """Detect minified/bundled files by average line length heuristic."""
    lines = text.split("\n")
    if len(lines) < 5:
        return False
    avg_len = sum(len(l) for l in lines) / len(lines)
    return avg_len > 300


def chunk_file(sf: SourceFile, repo_id: str) -> list[Chunk]:
    """Produce chunks for a single source file."""
    text = read_text(sf.abs_path)
    if text is None:
        return []

    # Skip minified/bundled content — avg line length > 300 chars is not real source code
    if _is_minified_content(text):
        logger.debug("Skipping minified/bundled content: %s", sf.rel_path)
        return []

    # Documentation files — use heading-aware plain-text chunker
    if sf.language in _DOC_LANGUAGES:
        return _chunk_markdown(sf, text, repo_id)

    source = text.encode("utf-8")   # kept as bytes for byte-offset slicing in _collect

    parser = _get_parser(sf.language)
    if parser is not None:
        try:
            # tree-sitter >= 0.24 / language-pack >= 1.8 changed parse() to
            # expect a str; older versions expect bytes.  Try str first, then
            # fall back to bytes so the code works across both API generations.
            try:
                tree = parser.parse(text)
            except TypeError:
                tree = parser.parse(source)
            root = _get_root(tree)
            spans: list[tuple[int, int, str]] = []
            chunks = _collect(root, source, sf, repo_id, spans=spans)
            if chunks:
                try:
                    chunks = chunks + _gap_chunks(chunks, text, sf, repo_id, spans, _import_lines(root))
                except Exception as exc:  # noqa: BLE001 — keep the definition chunks
                    logger.warning("Gap chunking failed for %s: %s", sf.rel_path, exc)
                if sf.language == "python":
                    _label_docstring_windows(chunks, _docstring_lines(root))
                return chunks
        except Exception:
            pass  # fall through to window split

    # Fallback: no parser, no definitions, or parse failure.
    lines = text.split("\n")
    if not any(line.strip() for line in lines):
        return []
    return _window_split(lines, 1, sf, repo_id, "")


def chunk_repo(source_files: list[SourceFile], repo_id: str) -> list[Chunk]:
    all_chunks: list[Chunk] = []
    for sf in source_files:
        all_chunks.extend(chunk_file(sf, repo_id))
    return all_chunks
