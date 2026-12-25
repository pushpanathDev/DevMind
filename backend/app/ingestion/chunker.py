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
from ..domain import Chunk, symbol_base
from .walker import SourceFile, read_text

logger = logging.getLogger("devmind.chunker")

# The syntax-tree nodes that become chunks, per language. The keys are also the parser names.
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

_parser_cache: dict[str, object] = {}     # None = loading failed in this indexing job

# Languages that have another name in tree_sitter_language_pack.
_PARSER_NAMES = {"c_sharp": "csharp"}


def _node_text(node) -> str:
    return node.text.decode("utf-8", errors="replace")


def _get_parser(language: str):
    """The tree-sitter parser of a language, or None if there is none."""
    if language not in _DEF_TYPES:
        return None
    if language not in _parser_cache:
        try:
            from tree_sitter import Parser as TSParser
            from tree_sitter_language_pack import get_language

            parser = TSParser()
            # Downloads the parser the first time, so it can fail.
            parser.language = get_language(_PARSER_NAMES.get(language, language))
            _parser_cache[language] = parser
        except Exception as exc:
            logger.warning("Loading the %s parser failed: %s", language, exc)
            _parser_cache[language] = None     # do not try again for every file
    return _parser_cache[language]


def _chunk_id(repo_id: str, file_path: str, start: int, end: int, symbol: str) -> str:
    raw = f"{repo_id}:{file_path}:{start}:{end}:{symbol}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _inner_def(node):
    """For a decorated_definition, return the wrapped function/class node."""
    for child in node.named_children:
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
            variable = parent.child_by_field_name("name")
            return _node_text(variable) if variable else None
        if parent.type == "pair":
            key = parent.child_by_field_name("key")
            return _node_text(key) if key else None
        if parent.type == "assignment_expression":
            left = parent.child_by_field_name("left")
            return _node_text(left) if left else None
        return None
    return None


MAX_SYMBOL_CHARS = 200      # longer is code or prose, not a name, and may not fit in the database


def _make_chunk(
    source_file: SourceFile, repo_id: str, start: int, end: int, symbol: str, kind: str, code: str,
) -> Chunk:
    return Chunk(
        # From the whole symbol: two long ones on the same line can start with the same 200 characters.
        id=_chunk_id(repo_id, source_file.rel_path, start, end, symbol),
        repo_id=repo_id,
        file_path=source_file.rel_path,
        start_line=start,
        end_line=end,
        language=source_file.language,
        symbol=symbol[:MAX_SYMBOL_CHARS],
        kind=kind,
        code=code,
    )


def _definition_chunk(node, source: bytes, source_file: SourceFile, repo_id: str, symbol: str) -> Chunk:
    """A whole function or class as one chunk."""
    code = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    definition = node
    if node.type == "decorated_definition":
        definition = _inner_def(node)
    kind = "block"
    if definition is not None:
        kind = _KIND.get(definition.type, "block")
    return _make_chunk(source_file, repo_id, node.start_point[0] + 1, node.end_point[0] + 1, symbol, kind, code)


def _window_split(
    lines: list[str],
    base_line: int,
    source_file: SourceFile,
    repo_id: str,
    symbol_prefix: str,
) -> list[Chunk]:
    """Cut lines into windows that overlap; base_line is the line number of the first one."""
    settings = get_settings()
    size = settings.window_lines
    overlap = settings.window_overlap
    step = max(1, size - overlap)
    chunks: list[Chunk] = []
    for i in range(0, len(lines), step):
        window = lines[i : i + size]
        start_line = base_line + i
        end_line = base_line + i + len(window) - 1
        code = "\n".join(window)
        symbol = f"L{start_line}-{end_line}"
        if symbol_prefix:
            symbol = f"{symbol_prefix}:{start_line}-{end_line}"
        chunks.append(_make_chunk(source_file, repo_id, start_line, end_line, symbol, "block", code))
        if i + size >= len(lines):
            break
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
    for child in node.named_children:
        if child.type in def_types:
            found.append(child)
        else:
            found.extend(_direct_defs(child, def_types))
    return found


def _class_header_chunk(node, source: bytes, source_file: SourceFile, repo_id: str, symbol: str) -> Chunk:
    """A searchable stand-in for a class too big to be one chunk.

    Holds the class's own lines up to its first method (signature, docstring,
    attributes) plus a list of method signatures with line numbers, so the
    class can be found by name and its methods located with read_lines.
    """
    def_types = _DEF_TYPES.get(source_file.language, set())
    methods = _direct_defs(node, def_types)
    start_line = node.start_point[0] + 1
    end_line = node.end_point[0] + 1
    body_end = (methods[0].start_point[0] if methods else node.end_point[0] + 1)
    header_end = min(body_end, start_line + _HEADER_MAX_LINES - 1)
    lines = source.decode("utf-8", errors="replace").split("\n")
    header = "\n".join(lines[start_line - 1 : header_end])

    method_lines = []
    for method in methods:
        definition = method
        if method.type == "decorated_definition":
            definition = _inner_def(method) or method
        signature = lines[definition.start_point[0]].strip()[:_SIGNATURE_CHARS]
        method_lines.append(f"#   L{method.start_point[0] + 1}: {signature}")
    code = (
        f"{header}\n\n# class {symbol} spans lines {start_line}-{end_line} "
        f"({len(methods)} methods):\n" + "\n".join(method_lines)
    )
    chunk = _make_chunk(source_file, repo_id, start_line, header_end, symbol, "class", code)
    # header_end is before start_line when the first method is on the line of the class.
    chunk.end_line = max(start_line, header_end)
    return chunk


def _collect(
    node, source: bytes, source_file: SourceFile, repo_id: str, parent: str | None,
    spans: list[tuple[int, int, str]],
) -> list[Chunk]:
    """Chunk definitions under `node`. Nested symbols are named Parent.child.

    Big definitions that are split into nested chunks are recorded in `spans`
    (start, end, symbol), so their own lines can be indexed afterwards.
    """
    settings = get_settings()
    def_types = _DEF_TYPES.get(source_file.language, set())
    chunks: list[Chunk] = []

    for child in node.named_children:
        if child.type not in def_types:
            chunks.extend(_collect(child, source, source_file, repo_id, parent, spans))
            continue

        name = _node_name(child, source_file.language)
        if name is None and child.type in {"arrow_function", "function_expression"}:
            continue     # a function without a name is noise
        name = name or "<anonymous>"
        symbol = f"{parent}.{name}" if parent else name
        start_line = child.start_point[0] + 1
        end_line = child.end_point[0] + 1

        if end_line - start_line + 1 <= settings.max_chunk_lines:
            chunks.append(_definition_chunk(child, source, source_file, repo_id, symbol))
            continue

        if _is_class(child):
            chunks.append(_class_header_chunk(child, source, source_file, repo_id, symbol))
        # Go on from the wrapped definition, not the decorator wrapper:
        # otherwise the inner def is seen again and named "f.f".
        definition = child
        if child.type == "decorated_definition":
            definition = _inner_def(child) or child
        nested = _collect(definition, source, source_file, repo_id, symbol, spans)
        if nested:
            chunks.extend(nested)
            spans.append((start_line, end_line, symbol))
        else:
            code = source[child.start_byte : child.end_byte].decode("utf-8", errors="replace")
            chunks.extend(_window_split(code.split("\n"), start_line, source_file, repo_id, symbol))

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
        stack.extend(node.named_children)
        if node.type not in {"function_definition", "class_definition"}:
            continue
        body = node.child_by_field_name("body")
        if body is None or not body.named_children:
            continue
        # The docstring is a string, or a string inside an expression_statement.
        string = body.named_children[0]
        if string.type == "expression_statement" and string.named_children:
            string = string.named_children[0]
        if string.type == "string":
            start, end = string.start_point[0] + 1, string.end_point[0] + 1
            if end - start + 1 >= _MIN_DOCSTRING_LINES:
                lines.update(range(start, end + 1))
    return lines


def _label_docstring_windows(chunks: list[Chunk], doc_lines: set[int]) -> None:
    """Windows that are mostly docstring become documentation, so code outranks them.

    create_react_agent's ~300-line docstring produced windows of pure usage notes
    that took the top ranks for questions about its code (eval r12, a6).
    """
    if not doc_lines:
        return
    for chunk in chunks:
        if chunk.kind != "block" or _DEF_LINE_RE.search(chunk.code):
            continue   # a window with the signature stays code
        window_lines = range(chunk.start_line, chunk.end_line + 1)
        if len(doc_lines.intersection(window_lines)) >= _DOCSTRING_WINDOW_SHARE * len(window_lines):
            chunk.kind = "docstring"
            chunk.chunk_type = "documentation"


def _import_lines(root) -> set[int]:
    lines: set[int] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in _IMPORT_NODE_TYPES:
            lines.update(range(node.start_point[0] + 1, node.end_point[0] + 2))
            continue
        stack.extend(node.named_children)
    return lines


def _gap_chunks(
    chunks: list[Chunk], text: str, source_file: SourceFile, repo_id: str,
    spans: list[tuple[int, int, str]], skip: set[int],
) -> list[Chunk]:
    """Chunks for meaningful lines that no definition chunk covers."""
    lines = text.split("\n")
    covered: set[int] = set()
    for chunk in chunks:
        covered.update(range(chunk.start_line, chunk.end_line + 1))

    def meaningful(number: int) -> bool:
        line = lines[number - 1].strip()
        return bool(line) and not line.startswith(("#", "//")) and number not in skip

    def owner(number: int) -> str | None:
        """The smallest split definition around a line."""
        best = None
        for start, end, symbol in spans:
            if start <= number <= end and (best is None or end - start < best[1] - best[0]):
                best = (start, end, symbol)
        return best[2] if best else None

    groups: dict[str | None, list[int]] = {}   # owner -> its line numbers
    for number in range(1, len(lines) + 1):
        if number not in covered and meaningful(number):
            groups.setdefault(owner(number), []).append(number)

    found: list[Chunk] = []
    for symbol, numbers in groups.items():
        if symbol is None:
            found.extend(_module_chunks(numbers, lines, source_file, repo_id))
        else:
            found.extend(_body_chunks(symbol, set(numbers), lines, chunks, source_file, repo_id))
    return found


def _module_chunks(numbers: list[int], lines: list[str], source_file: SourceFile, repo_id: str) -> list[Chunk]:
    """Lines outside any function or class; lines at most 2 apart stay together."""
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number - runs[-1][-1] <= 2:
            runs[-1].append(number)
        else:
            runs.append([number])
    found: list[Chunk] = []
    for run in runs:
        has_constant = False
        for number in run:
            if _CONSTANT_RE.match(lines[number - 1]):
                has_constant = True
        if len(run) < _MIN_MODULE_RUN_LINES and not has_constant:
            continue
        found.extend(_window_split(lines[run[0] - 1 : run[-1]], run[0], source_file, repo_id, "<module>"))
    return found


def _body_lines(own_lines: set[int], lines: list[str], chunks: list[Chunk]) -> list[tuple[int, str]]:
    """(line number, text) for a definition; code with its own chunk becomes one placeholder line."""
    inner_lines = set()
    for chunk in chunks:
        inner_lines.update(range(chunk.start_line, chunk.end_line + 1))

    def is_own_comment(number: int) -> bool:
        return lines[number - 1].strip().startswith(("#", "//")) and number not in inner_lines

    found: list[tuple[int, str]] = []
    number = min(own_lines)
    last = max(own_lines)
    while number <= last:
        line = lines[number - 1]
        if number in own_lines or not line.strip() or is_own_comment(number):
            found.append((number, line))
            number += 1
            continue

        # Not an own line: skip to the end of this inner definition.
        name = "nested code"
        end = number
        for chunk in chunks:
            if chunk.start_line <= number <= chunk.end_line:
                name = symbol_base(chunk.symbol)
                end = chunk.end_line
                break
        for following in range(end + 1, last + 1):
            if following in own_lines or not lines[following - 1].strip() or is_own_comment(following):
                break
            end = following
        indent = line[:len(line) - len(line.lstrip())]
        found.append((number, f"{indent}... [lines {number}-{end}: {name}, indexed separately]"))
        number = end + 1
    return found


def _body_chunks(
    symbol: str, own_lines: set[int], lines: list[str], chunks: list[Chunk],
    source_file: SourceFile, repo_id: str,
) -> list[Chunk]:
    """The definition's own lines in windows; inner definitions are one-line placeholders."""
    settings = get_settings()
    body = _body_lines(own_lines, lines, chunks)
    size = settings.window_lines
    step = max(1, size - settings.window_overlap)
    found: list[Chunk] = []
    for i in range(0, len(body), step):
        window = body[i : i + size]
        has_own_line = False
        texts = []
        for number, text in window:
            texts.append(text)
            if number in own_lines:
                has_own_line = True
        if not has_own_line:
            continue
        start = window[0][0]
        end = window[-1][0]
        found.append(_make_chunk(source_file, repo_id, start, end, f"{symbol}:{start}-{end}", "block", "\n".join(texts)))
        if i + size >= len(body):
            break
    return found


def _chunk_markdown(source_file: SourceFile, text: str, repo_id: str) -> list[Chunk]:
    """
    Split a file without a parser into one chunk per section. Only a line that starts
    with "#" is a heading. Lines before the first heading become the "(intro)" chunk;
    a file without headings is cut into windows.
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
        if stripped.startswith("#"):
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
        return _window_split(lines, 1, source_file, repo_id, "")

    chunks: list[Chunk] = []
    for title, start, end, sec_lines in sections:
        # Skip empty sections
        if not any(l.strip() for l in sec_lines):
            continue
        # Large sections get window-split
        if len(sec_lines) > settings.window_lines * 2:
            chunks.extend(_window_split(sec_lines, start, source_file, repo_id, title))
        else:
            code = "\n".join(sec_lines).strip()
            chunks.append(_make_chunk(source_file, repo_id, start, end, title, "section", code))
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


def chunk_file(source_file: SourceFile, repo_id: str) -> list[Chunk]:
    """Produce chunks for a single source file."""
    text = read_text(source_file.abs_path)
    if text is None:
        return []

    # Skip minified/bundled content — avg line length > 300 chars is not real source code
    if _is_minified_content(text):
        logger.debug("Skipping minified/bundled content: %s", source_file.rel_path)
        return []

    # Documentation files — use heading-aware plain-text chunker
    if source_file.language in _DOC_LANGUAGES:
        return _chunk_markdown(source_file, text, repo_id)

    source = text.encode("utf-8")   # kept as bytes for byte-offset slicing in _collect

    parser = _get_parser(source_file.language)
    if parser is not None:
        try:
            root = parser.parse(source).root_node
            spans: list[tuple[int, int, str]] = []
            chunks = _collect(root, source, source_file, repo_id, None, spans)
            if chunks:
                try:
                    chunks = chunks + _gap_chunks(chunks, text, source_file, repo_id, spans, _import_lines(root))
                except Exception as exc:  # noqa: BLE001 — keep the definition chunks
                    logger.warning("Gap chunking failed for %s: %s", source_file.rel_path, exc)
                if source_file.language == "python":
                    _label_docstring_windows(chunks, _docstring_lines(root))
                return chunks
        except Exception as exc:
            logger.warning("AST chunking failed for %s: %s", source_file.rel_path, exc)  # falls through to window split

    # Fallback: no parser, no definitions, or parse failure.
    lines = text.split("\n")
    if not any(line.strip() for line in lines):
        return []
    return _window_split(lines, 1, source_file, repo_id, "")


def chunk_repo(source_files: list[SourceFile], repo_id: str) -> list[Chunk]:
    # A new indexing job: try the parsers again that failed to load in an earlier one.
    for language in list(_parser_cache):
        if _parser_cache[language] is None:
            del _parser_cache[language]

    all_chunks: list[Chunk] = []
    for source_file in source_files:
        all_chunks.extend(chunk_file(source_file, repo_id))
    return all_chunks
