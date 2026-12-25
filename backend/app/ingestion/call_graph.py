"""Find the calls between functions by reading the syntax tree (tree-sitter).

Each call inside a function or method becomes one edge:

    caller_sym  ──calls──>  callee_sym

The code is only read, never run, so this is safe for any repo.

callee_file is the file that defines the called name. It is looked up by name
in the chunks; a name that is not found there (a library, a dynamic call) gets
None, and its edge is kept.

Limits:
  - Calls that are only known when the code runs (duck typing, virtual
    methods) are not resolved.
  - A call inside a lambda or closure may count for the function around it.
  - Common names (e.g. `__init__`) may get the wrong file.
"""

from __future__ import annotations

import logging
import re

from ..domain import Chunk, bare_name, symbol_base
from .chunker import MAX_SYMBOL_CHARS, _DEF_TYPES, _get_parser, _node_name, _node_text
from .walker import EXT_LANGUAGE, SourceFile, read_text

logger = logging.getLogger("devmind.call_graph")

EDGE_BATCH = 500

# ─── Call-expression node types per language ──────────────────────────────────

_CALL_TYPES: dict[str, set[str]] = {
    "python":     {"call"},
    "javascript": {"call_expression", "new_expression"},
    "typescript": {"call_expression", "new_expression"},
    "tsx":        {"call_expression", "new_expression"},
    "go":         {"call_expression"},
    "rust":       {"call_expression", "method_call_expression"},
    "java":       {"method_invocation", "object_creation_expression"},
    "c":          {"call_expression"},
    "cpp":        {"call_expression"},
    "c_sharp":    {"invocation_expression", "object_creation_expression"},
    "ruby":       {"call", "method_call"},
    "kotlin":     {"call_expression"},
    "scala":      {"apply"},
    "swift":      {"call_expression"},
    "php":        {"function_call_expression", "member_call_expression"},
}


# ─── Callee name extraction ───────────────────────────────────────────────────

def _callee_name(call_node, language: str) -> str | None:
    """
    Extract the simple (unqualified) name of the function being called.

    We strip the receiver/object prefix so `obj.method()` → `method` and
    `pkg.Function()` → `Function`.  This matches against symbol names in
    the chunk index which are also unqualified.
    """
    # ── Try standard "function" field first ──────────────────────────────────
    func = (
        call_node.child_by_field_name("function")
        or call_node.child_by_field_name("name")   # Java method_invocation, Rust method
        or call_node.child_by_field_name("type")   # Java new_expression
    )

    if func is None:
        # Fallback: first named identifier child of the call node
        for child in call_node.named_children:
            if child.type in {
                "identifier", "type_identifier", "simple_identifier",
                "field_identifier", "property_identifier",
            }:
                return _node_text(child)
        return None

    ftype = func.type

    # ── Direct identifier ─────────────────────────────────────────────────────
    if ftype in {
        "identifier", "type_identifier", "simple_identifier",
        "field_identifier", "property_identifier",
        "constant", "self",
    }:
        return _node_text(func)

    # ── Member/attribute access: take the rightmost name part ─────────────────
    # Python  attribute         → fields: object, attribute
    # JS/TS   member_expression → fields: object, property
    # Go      selector_expression → fields: operand, field
    # Rust    scoped_identifier  → fields: path, name
    # C#      member_access_expression → fields: expression, name
    # Swift   navigation_expression → has property_identifier child
    for field_name in ("name", "attribute", "property", "field", "selector"):
        child = func.child_by_field_name(field_name)
        if child:
            name = _node_text(child).strip()
            if name:
                return name

    # Last-resort: last named child text
    if func.named_children:
        return _node_text(func.named_children[-1]).strip()

    return None


def _class_receiver(call_node) -> str | None:
    """`BranchSpec.from_path(...)` -> "BranchSpec": a capitalised name the method is called on."""
    func = call_node.child_by_field_name("function")
    if func is None or func.type not in {"attribute", "member_expression"}:
        return None
    obj = func.child_by_field_name("object")
    if obj is None or obj.type != "identifier":
        return None
    name = _node_text(obj)
    return name if name[:1].isupper() else None


# ─── AST walker ───────────────────────────────────────────────────────────────

def _walk(
    node,
    source_file: SourceFile,
    language: str,
    current_scope: str | None,
    resolve,
    edges: dict[tuple[str, str, str, str], dict],
) -> None:
    """
    Recursively walk the AST.

    - When entering a definition node, push its name as the current scope.
    - When a call node is found inside a scope, record the edge.
    - Edges are keyed by (caller_file, caller_sym, callee_sym, edge_type): one edge
      per caller, and same-named callers in other files are kept.
    """
    def_types  = _DEF_TYPES.get(language, set())
    call_types = _CALL_TYPES.get(language, set())
    ntype = node.type

    # ── Enter definition → new scope ─────────────────────────────────────────
    if ntype in def_types:
        scope_name = _node_name(node, language) or current_scope
    else:
        scope_name = current_scope

    # ── Record call edge if inside a named scope ──────────────────────────────
    if ntype in call_types and scope_name:
        callee = _callee_name(node, language)
        if callee and callee != scope_name:  # skip trivial self-recursion
            key = (source_file.rel_path, scope_name, callee, "call")
            if key not in edges:
                # BranchSpec.from_path(...): resolve through the class first.
                receiver = _class_receiver(node)
                path = source_file.rel_path
                callee_file = None
                if receiver:
                    callee_file = resolve(f"{receiver}.{callee}", path) or resolve(receiver, path)
                if callee_file is None:
                    callee_file = resolve(callee, path)
                edges[key] = {
                    "caller_file": source_file.rel_path,
                    "caller_sym":  scope_name,
                    "callee_sym":  callee,
                    "callee_file": callee_file,
                    "line":        node.start_point[0] + 1,
                    "edge_type":  "call",
                }

    # ── Recurse ───────────────────────────────────────────────────────────────
    for child in node.named_children:
        _walk(child, source_file, language, scope_name, resolve, edges)


# ─── Callee resolution ────────────────────────────────────────────────────────

_LINE_WINDOW_RE = re.compile(r"^L\d+-\d+$")
_PY_FROM_RE = re.compile(r"^\s*from\s+(\.*[\w.]*)\s+import\s", re.MULTILINE)
_PY_IMPORT_RE = re.compile(r"^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)", re.MULTILINE)
_PY_METHOD_RE = re.compile(r"^[ \t]+(?:async[ \t]+)?def[ \t]+(\w+)[ \t]*\(", re.MULTILINE)
_JS_IMPORT_RE = re.compile(r"(?:\bfrom\s*|\bimport\s*|require\()\s*['\"](\.{1,2}/[^'\"]+)['\"]")
# YAML/JSON/OpenAPI references: $ref: './schemas.yaml#/components/...'
_REF_RE = re.compile(r"\$ref\s*[:\"]\s*['\"]?([^'\"\s,}]+)")
# TypeScript/JavaScript imports, including `import type`.
_IMPORT_FROM_RE = re.compile(r"(?:import\s+(?:type\s+)?[^;\n]*?\sfrom\s*|import\s*)['\"]([^'\"]+)['\"]")
# Express-style routes: router.get("/users", listUsers)
_ROUTE_RE = re.compile(
    r"(?:router|app)\.(get|post|put|patch|delete|use)\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*([A-Za-z_$][\w$]*)"
)


def build_definition_index(chunks: list[Chunk]) -> dict[str, list[str]]:
    """Map a bare name -> every file that defines it.

    Methods are indexed by their own name too ("StateGraph.compile" is found
    as "compile"), because calls are written as `obj.compile()`.
    """
    index: dict[str, list[str]] = {}

    def add(name: str, file_path: str) -> None:
        files = index.setdefault(name, [])
        if file_path not in files:
            files.append(file_path)

    for chunk in chunks:
        base = symbol_base(chunk.symbol)
        if not base or base == "<anonymous>" or chunk.kind == "section":
            continue
        if _LINE_WINDOW_RE.match(base) or base.startswith("<module>"):
            continue
        for name in {base, bare_name(base)}:
            add(name, chunk.file_path)
        # A class small enough to be one chunk has no chunks for its methods.
        # Index them as Class.method only: a bare "get" would match every
        # obj.get() call; Class.method is used for calls made on the class.
        if chunk.kind == "class" and chunk.language == "python":
            for match in _PY_METHOD_RE.finditer(chunk.code):
                add(f"{base}.{match.group(1)}", chunk.file_path)
    return index


def _python_hints(file_dir: str, text: str) -> list[str]:
    modules = _PY_FROM_RE.findall(text)
    for group in _PY_IMPORT_RE.findall(text):      # import a, b
        for module in group.split(","):
            modules.append(module.strip())
    hints: list[str] = []
    for module in modules:
        dots = len(module) - len(module.lstrip("."))
        folders = []
        if dots and file_dir:      # one dot is this folder, each extra dot is one folder up
            folders = file_dir.split("/")
            folders = folders[:len(folders) - (dots - 1)]
        rest = module.lstrip(".").replace(".", "/")
        if rest:
            folders.append(rest)
        if folders:
            hints.append("/".join(folders))
    return hints


def _js_hints(file_dir: str, text: str) -> list[str]:
    hints: list[str] = []
    for raw in _JS_IMPORT_RE.findall(text):
        resolved: list[str] = []
        for folder in f"{file_dir}/{raw}".split("/"):
            if folder == "..":
                if resolved:
                    resolved.pop()
            elif folder not in ("", "."):
                resolved.append(folder)
        hint = "/".join(resolved)
        stem, dot, extension = hint.rpartition(".")
        if dot + extension in EXT_LANGUAGE:     # "user.service" has no extension to remove
            hint = stem
        if hint:
            hints.append(hint)
    return hints


def _import_hints(rel_path: str, text: str, language: str) -> list[str]:
    """Module paths imported by a file, as path fragments without extension."""
    file_dir = rel_path.rpartition("/")[0]     # "" in the root
    if language == "python":
        return _python_hints(file_dir, text)
    return _js_hints(file_dir, text)


def _import_match(file_path: str, hint: str) -> int:
    """2 = the file is the imported module, 1 = it is inside an imported package."""
    stem = file_path.rsplit(".", 1)[0]
    if stem.endswith(hint) or stem.endswith(f"{hint}/__init__") or stem.endswith(f"{hint}/index"):
        return 2
    directory = stem.rsplit("/", 1)[0] if "/" in stem else ""
    return 1 if directory.endswith(hint) else 0


def _shared_dirs(path: str, other: str) -> int:
    """How many folders, from the top, two files have in common."""
    folders = path.split("/")[:-1]
    other_folders = other.split("/")[:-1]
    shared = 0
    for folder, other_folder in zip(folders, other_folders):
        if folder != other_folder:
            break
        shared += 1
    return shared


def make_resolver(definitions: dict[str, list[str]], imports: dict[str, list[str]]):
    """Pick the file that defines `callee` for a call made in `caller_file`.

    Order: only one definition -> it; defined in the caller's own file; the
    definition the caller imports; the single nearest definition by directory.
    Otherwise None: an unresolved edge is better than a wrong one (the old
    "first definition wins" rule stitched e.g. `get` from an unrelated SDK).
    """
    def resolve(callee: str, caller_file: str) -> str | None:
        files = definitions.get(callee) or []
        if len(files) <= 1:
            return files[0] if files else None
        if caller_file in files:
            return caller_file

        imported = None
        best_match = 0
        for file in files:
            for hint in imports.get(caller_file, []):
                match = _import_match(file, hint)
                if match > best_match:
                    imported = file
                    best_match = match
        if imported:
            return imported

        nearest = None
        most_shared = 0
        for file in files:
            shared = _shared_dirs(file, caller_file)
            if shared > most_shared:
                nearest = file
                most_shared = shared
            elif shared == most_shared:
                nearest = None     # a tie: no single nearest file
        return nearest

    return resolve


def _resolve_reference_path(source_file: SourceFile, raw_path: str, source_paths: dict[str, str]) -> str | None:
    target = raw_path.split("#", 1)[0]
    if not target:
        return source_file.rel_path
    candidate = (source_file.abs_path.parent / target).resolve()
    suffixes = ("", ".ts", ".tsx", ".js", ".jsx", ".json", ".yaml", ".yml")
    # Add the suffix first: "./user.service" is user.service.ts, not user.ts.
    for suffix in suffixes:
        match = source_paths.get(str(candidate) + suffix)
        if match:
            return match
    # Then replace it: "./foo.js" can be foo.ts.
    for suffix in suffixes[1:]:
        match = source_paths.get(str(candidate.with_suffix(suffix)))
        if match:
            return match
    return None


def _reference_edges(source_file: SourceFile, text: str, source_paths: dict[str, str]) -> list[dict]:
    """Extract non-AST relationships used by YAML/OpenAPI and JS/TS apps."""
    edges: list[dict] = []
    caller = f"file:{source_file.rel_path}"

    for match in _REF_RE.finditer(text):
        raw_ref = match.group(1)
        target_file = _resolve_reference_path(source_file, raw_ref, source_paths)
        if target_file:
            edges.append({
                "caller_file": source_file.rel_path, "caller_sym": caller,
                "callee_sym": raw_ref, "callee_file": target_file,
                "line": text.count("\n", 0, match.start()) + 1,
                "edge_type": "ref",
            })

    for match in _IMPORT_FROM_RE.finditer(text):
        raw_import = match.group(1)
        if not raw_import.startswith("."):
            continue   # a package, not a file of this repo
        target_file = _resolve_reference_path(source_file, raw_import, source_paths)
        if target_file:
            edges.append({
                "caller_file": source_file.rel_path, "caller_sym": caller,
                "callee_sym": raw_import, "callee_file": target_file,
                "line": text.count("\n", 0, match.start()) + 1,
                "edge_type": "import",
            })

    for match in _ROUTE_RE.finditer(text):
        edges.append({
            "caller_file": source_file.rel_path,
            "caller_sym": f"route:{match.group(1).upper()} {match.group(2)}",
            "callee_sym": match.group(3),
            "callee_file": source_file.rel_path,
            "line": text.count("\n", 0, match.start()) + 1,
            "edge_type": "route",
        })
    return edges


def extract_edges(
    source_files: list[SourceFile],
    chunks: list[Chunk],
    repo_id: str,
) -> list[dict]:
    """
    Walk every source file and extract call edges.

    Returns a list of edge dicts ready to be inserted into the DB:
      {caller_file, caller_sym, callee_sym, callee_file, line}

    Files that cannot be parsed are silently skipped (fallback is
    always window-chunked anyway so there's no AST to walk).
    """
    definitions = build_definition_index(chunks)
    source_paths = {}
    for source_file in source_files:
        source_paths[str(source_file.abs_path.resolve())] = source_file.rel_path
    all_edges: dict[tuple[str, str, str, str], dict] = {}  # same key as _walk

    texts = {}
    for source_file in source_files:
        texts[source_file.rel_path] = read_text(source_file.abs_path)
    imports = {}
    for source_file in source_files:
        path = source_file.rel_path
        imports[path] = _import_hints(path, texts[path] or "", source_file.language)
    resolve = make_resolver(definitions, imports)

    for source_file in source_files:
        text = texts[source_file.rel_path]
        if not text:
            continue

        for edge in _reference_edges(source_file, text, source_paths):
            key = (edge["caller_file"], edge["caller_sym"], edge["callee_sym"], edge["edge_type"])
            all_edges.setdefault(key, edge)

        parser = _get_parser(source_file.language)
        if parser is None:
            continue  # language not supported for AST → skip

        try:
            tree = parser.parse(text.encode("utf-8"))
            _walk(tree.root_node, source_file, source_file.language, None, resolve, all_edges)
        except Exception as exc:
            logger.debug("Call-graph walk failed for %s: %s", source_file.rel_path, exc)

    edges = []
    for edge in all_edges.values():
        # In a minified file the "name" can be a page of code, too long for the database.
        if len(edge["caller_sym"]) <= MAX_SYMBOL_CHARS and len(edge["callee_sym"]) <= MAX_SYMBOL_CHARS:
            edges.append(edge)
    logger.info(
        "Call graph: %d unique edges extracted from %d files (repo %s)",
        len(edges), len(source_files), repo_id,
    )
    return edges


def delete_call_graph(repo_id: str) -> None:
    """Remove all call edges for a repo (called on repo delete)."""
    from ..db import CallEdge, SessionLocal

    with SessionLocal() as session:
        session.query(CallEdge).filter(CallEdge.repo_id == repo_id).delete()
        session.commit()


def persist_edges(session, repo_id: str, edges: list[dict]) -> None:
    """Swap the call edges of a repo, in batches. The caller commits."""
    from ..db import CallEdge, new_id

    session.query(CallEdge).filter(CallEdge.repo_id == repo_id).delete()
    for start in range(0, len(edges), EDGE_BATCH):
        for edge in edges[start:start + EDGE_BATCH]:
            session.add(
                CallEdge(
                    id=new_id(),
                    repo_id=repo_id,
                    caller_file=edge["caller_file"],
                    caller_sym=edge["caller_sym"],
                    callee_sym=edge["callee_sym"],
                    callee_file=edge.get("callee_file"),
                    line=edge.get("line"),
                    edge_type=edge.get("edge_type", "call"),
                )
            )
        session.flush()
