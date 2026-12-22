"""Static call-graph extraction via tree-sitter AST walking.

For every source file we visit each function/method definition and record
every call expression found inside it.  The result is a set of directed edges:

    caller_sym  ──calls──>  callee_sym

Cross-file resolution: we build a symbol index from the chunk list
({symbol_name: file_path}) so that when callee_sym matches a known symbol
we can fill in callee_file.  Symbols that don't resolve (external libraries,
dynamic calls) get callee_file=None — they are still stored so all
outbound calls are kept.

Why static analysis instead of runtime tracing?
  - Works with no execution environment.
  - Safe on arbitrary user repos (no sandboxing needed).
  - Instantaneous — no test harness overhead.
  - Covers all code paths, not just the paths executed by a given test run.

Limitations (acceptable for Phase 2):
  - Dynamic dispatch (virtual methods, duck-typed Python) is not resolved.
  - Lambda / closure calls may be attributed to the enclosing scope.
  - Callee resolution is best-effort: common names (e.g. `__init__`) may
    resolve to the wrong file.
"""

from __future__ import annotations

import logging
import re

from ..domain import Chunk
from .walker import SourceFile, read_text

logger = logging.getLogger("devmind.call_graph")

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

# ─── Definition node types (re-import from chunker to avoid duplication) ──────
from .chunker import _DEF_TYPES, _get_parser, _node_name  # noqa: E402


# ─── Callee name extraction ───────────────────────────────────────────────────

def _get_root(tree):
    """
    Return the root Node from a tree-sitter Tree, handling API version differences.

    tree-sitter older: Tree.root_node is a @property  → access directly
    tree-sitter newer: Tree.root_node is a C method   → must call it: root_node()

    Without this guard, the bound method object is passed into _walk where
    node.type raises "'builtin_function_or_method' object has no attribute 'type'".
    """
    root = tree.root_node
    return root() if callable(root) else root


def _named_children(node) -> list:
    """
    Return the named children list, handling property vs method API versions.
    """
    children = node.named_children
    return children() if callable(children) else children


def _text(node) -> str | None:
    """
    Decode node.text safely across tree-sitter API versions.

    tree-sitter < 0.24: node.text → bytes  (must .decode())
    tree-sitter >= 0.24: node.text → str   (already decoded)
    """
    if node is None or node.text is None:
        return None
    t = node.text
    if isinstance(t, bytes):
        return t.decode("utf-8", errors="replace").strip()
    return str(t).strip()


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
        for child in _named_children(call_node):
            if child.type in {
                "identifier", "type_identifier", "simple_identifier",
                "field_identifier", "property_identifier",
            }:
                return _text(child)
        return None

    ftype = func.type

    # ── Direct identifier ─────────────────────────────────────────────────────
    if ftype in {
        "identifier", "type_identifier", "simple_identifier",
        "field_identifier", "property_identifier",
        "constant", "self",
    }:
        return _text(func)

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
            name = _text(child)
            if name:
                return name

    # Last-resort: last named child text
    named = _named_children(func)
    if named:
        return _text(named[-1])

    return None


def _class_receiver(call_node) -> str | None:
    """`BranchSpec.from_path(...)` -> "BranchSpec": a capitalised name the method is called on."""
    func = call_node.child_by_field_name("function")
    if func is None or func.type not in {"attribute", "member_expression"}:
        return None
    obj = func.child_by_field_name("object")
    if obj is None or obj.type != "identifier":
        return None
    name = _text(obj)
    return name if name and name[:1].isupper() else None


# ─── AST walker ───────────────────────────────────────────────────────────────

def _walk(
    node,
    sf: SourceFile,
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
            key = (sf.rel_path, scope_name, callee, "call")
            if key not in edges:
                # BranchSpec.from_path(...): resolve through the class first.
                receiver = _class_receiver(node)
                callee_file = (
                    resolve(f"{receiver}.{callee}", sf.rel_path) or resolve(receiver, sf.rel_path)
                    if receiver else None
                ) or resolve(callee, sf.rel_path)
                edges[key] = {
                    "caller_file": sf.rel_path,
                    "caller_sym":  scope_name,
                    "callee_sym":  callee,
                    "callee_file": callee_file,
                    "line":        node.start_point[0] + 1,
                    "edge_type":  "call",
                }

    # ── Recurse ───────────────────────────────────────────────────────────────
    for child in _named_children(node):
        _walk(child, sf, language, scope_name, resolve, edges)


# ─── Callee resolution ────────────────────────────────────────────────────────

_NON_DEFINITION_KINDS = {"section", "doc_window"}
_LINE_WINDOW_RE = re.compile(r"^L\d+-\d+$")
_PY_FROM_RE = re.compile(r"^\s*from\s+(\.*[\w.]*)\s+import\s", re.MULTILINE)
_PY_IMPORT_RE = re.compile(r"^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)", re.MULTILINE)
_PY_METHOD_RE = re.compile(r"^[ \t]+(?:async[ \t]+)?def[ \t]+(\w+)[ \t]*\(", re.MULTILINE)
_JS_IMPORT_RE = re.compile(r"(?:\bfrom\s*|\bimport\s*|require\()\s*['\"](\.{1,2}/[^'\"]+)['\"]")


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
        base = (chunk.symbol or "").split(":", 1)[0]
        if not base or base == "<anonymous>" or chunk.kind in _NON_DEFINITION_KINDS:
            continue
        if _LINE_WINDOW_RE.match(base) or base.startswith(("file:", "route:", "<module>")):
            continue
        for name in {base, base.rsplit(".", 1)[-1]}:
            add(name, chunk.file_path)
        # A class small enough to be one chunk has no chunks for its methods.
        # Index them as Class.method only: a bare "get" would match every
        # obj.get() call; Class.method is used for calls made on the class.
        if chunk.kind == "class" and chunk.language == "python":
            for m in _PY_METHOD_RE.finditer(chunk.code or ""):
                add(f"{base}.{m.group(1)}", chunk.file_path)
    return index


def _import_hints(rel_path: str, text: str, language: str) -> list[str]:
    """Module paths imported by a file, as path fragments without extension."""
    file_dir = rel_path.replace("\\", "/").rsplit("/", 1)[0] if "/" in rel_path else ""
    hints: list[str] = []
    if language == "python":
        modules = list(_PY_FROM_RE.findall(text))
        for group in _PY_IMPORT_RE.findall(text):
            modules.extend(m.strip() for m in group.split(","))
        for module in modules:
            dots = len(module) - len(module.lstrip("."))
            rest = module.lstrip(".").replace(".", "/")
            if dots:  # relative import: one dot = this package, each extra dot = up one
                parts = file_dir.split("/") if file_dir else []
                base = "/".join(parts[: len(parts) - (dots - 1)]) if dots > 1 else file_dir
                hints.append(f"{base}/{rest}".strip("/") if rest else base)
            elif rest:
                hints.append(rest)
    else:
        for raw in _JS_IMPORT_RE.findall(text):
            parts = (file_dir.split("/") if file_dir else []) + raw.split("/")
            resolved: list[str] = []
            for p in parts:
                if p == "..":
                    if resolved:
                        resolved.pop()
                elif p not in ("", "."):
                    resolved.append(p)
            hints.append("/".join(resolved).rsplit(".", 1)[0])
    kept = []
    for h in hints:
        if h:
            kept.append(h)
    return kept


def _import_match(file_path: str, hint: str) -> int:
    """2 = the file is the imported module, 1 = it is inside an imported package."""
    stem = file_path.rsplit(".", 1)[0]
    if stem.endswith(hint) or stem.endswith(f"{hint}/__init__") or stem.endswith(f"{hint}/index"):
        return 2
    directory = stem.rsplit("/", 1)[0] if "/" in stem else ""
    return 1 if directory.endswith(hint) else 0


def _shared_dirs(a: str, b: str) -> int:
    da, db = a.split("/")[:-1], b.split("/")[:-1]
    n = 0
    for x, y in zip(da, db):
        if x != y:
            break
        n += 1
    return n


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
        hints = imports.get(caller_file, [])
        if hints:
            scored = sorted(
                ((max(_import_match(f, h) for h in hints), f) for f in files),
                key=lambda t: -t[0],
            )
            if scored[0][0] > 0:
                return scored[0][1]
        nearest = sorted(((_shared_dirs(f, caller_file), f) for f in files), key=lambda t: -t[0])
        if nearest[0][0] > 0 and nearest[0][0] > nearest[1][0]:
            return nearest[0][1]
        return None

    return resolve


def _resolve_reference_path(source_file: SourceFile, raw_path: str, source_paths: dict[str, str]) -> str | None:
    target = raw_path.split("#", 1)[0]
    if not target:
        return source_file.rel_path
    candidate = (source_file.abs_path.parent / target).resolve()
    suffixes = ("", ".ts", ".tsx", ".js", ".jsx", ".json", ".yaml", ".yml")
    for suffix in suffixes:
        match = source_paths.get(str(candidate if not suffix else candidate.with_suffix(suffix)))
        if match:
            return match
    return None


def _reference_edges(sf: SourceFile, text: str, source_paths: dict[str, str]) -> list[dict]:
    """Extract non-AST relationships used by YAML/OpenAPI and JS/TS apps."""
    edges: list[dict] = []
    caller = f"file:{sf.rel_path}"

    # YAML/JSON/OpenAPI references: $ref: './schemas.yaml#/components/...'
    ref_matches = re.finditer(r"\$ref\s*[:\"]\s*['\"]?([^'\"\s,}]+)", text)
    for match in ref_matches:
        raw_ref = match.group(1)
        target_file = _resolve_reference_path(sf, raw_ref, source_paths)
        if target_file:
            edges.append({
                "caller_file": sf.rel_path, "caller_sym": caller,
                "callee_sym": raw_ref, "callee_file": target_file,
                "line": text.count("\n", 0, match.start()) + 1,
                "edge_type": "ref",
            })

    # Relative TypeScript/JavaScript imports, including `import type`.
    import_pattern = re.compile(
        r"(?:import\s+(?:type\s+)?[^;\n]*?\sfrom\s*|import\s*)['\"]([^'\"]+)['\"]"
    )
    for match in import_pattern.finditer(text):
        raw_import = match.group(1)
        if not raw_import.startswith("."):
            continue
        target_file = _resolve_reference_path(sf, raw_import, source_paths)
        if target_file:
            edges.append({
                "caller_file": sf.rel_path, "caller_sym": caller,
                "callee_sym": raw_import, "callee_file": target_file,
                "line": text.count("\n", 0, match.start()) + 1,
                "edge_type": "import",
            })

    # Common Express-style route-to-handler bindings.
    route_pattern = re.compile(
        r"(?:router|app)\.(get|post|put|patch|delete|use)\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*([A-Za-z_$][\w$]*)"
    )
    for match in route_pattern.finditer(text):
        edges.append({
            "caller_file": sf.rel_path,
            "caller_sym": f"route:{match.group(1).upper()} {match.group(2)}",
            "callee_sym": match.group(3),
            "callee_file": sf.rel_path,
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
    for sf in source_files:
        source_paths[str(sf.abs_path.resolve())] = sf.rel_path
    all_edges: dict[tuple[str, str, str, str], dict] = {}  # same key as _walk

    texts = {}
    for sf in source_files:
        texts[sf.rel_path] = read_text(sf.abs_path)
    imports = {}
    for sf in source_files:
        imports[sf.rel_path] = _import_hints(sf.rel_path, texts[sf.rel_path] or "", sf.language)
    resolve = make_resolver(definitions, imports)

    for sf in source_files:
        text = texts[sf.rel_path]
        if not text:
            continue

        for edge in _reference_edges(sf, text, source_paths):
            key = (edge["caller_file"], edge["caller_sym"], edge["callee_sym"], edge["edge_type"])
            all_edges.setdefault(key, edge)

        parser = _get_parser(sf.language)
        if parser is None:
            continue  # language not supported for AST → skip

        try:
            tree = parser.parse(text.encode("utf-8"))
            _walk(_get_root(tree), sf, sf.language, None, resolve, all_edges)
        except Exception as exc:
            logger.debug("Call-graph walk failed for %s: %s", sf.rel_path, exc)


    edges = list(all_edges.values())
    logger.info(
        "Call graph: %d unique edges extracted from %d files (repo %s)",
        len(edges), len(source_files), repo_id,
    )
    return edges


def delete_call_graph(repo_id: str) -> None:
    """Remove all call edges for a repo (called on repo delete/reindex)."""
    from ..db import CallEdge, SessionLocal

    with SessionLocal() as session:
        session.query(CallEdge).filter(CallEdge.repo_id == repo_id).delete()
        session.commit()


def persist_edges(repo_id: str, edges: list[dict]) -> int:
    """
    Bulk-insert call edges for a repo into SQLite.

    Deletes any existing edges for the repo first so re-indexing is safe.
    Returns the number of edges persisted.
    """
    from ..db import CallEdge, SessionLocal, new_id

    with SessionLocal() as session:
        # Clear stale edges from a previous ingestion run.
        session.query(CallEdge).filter(CallEdge.repo_id == repo_id).delete()
        session.flush()

        for edge in edges:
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
        session.commit()

    return len(edges)
