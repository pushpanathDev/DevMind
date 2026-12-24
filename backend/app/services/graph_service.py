"""Lookups over the call_edges table: callers and callees of a symbol, and all calls of a repo."""

from __future__ import annotations

from ..db import CallEdge, SessionLocal


# ─── Symbol names ──────────────────────────────────────────────────────────────
# Chunks use "Class.method" names; call edges store the bare
# scope name ("method") plus file paths. A qualified name is matched on its
# bare part and narrowed to the files where its class is defined.

def split_symbol(symbol: str) -> tuple[str, str | None]:
    """'StateGraph.compile:1177-1236' -> ('compile', 'StateGraph'); 'compile' -> ('compile', None)."""
    base = symbol.strip().split(":", 1)[0]
    if "." in base:
        qualifier, bare = base.rsplit(".", 1)
        return bare, qualifier
    return base, None


def defining_files(repo_id: str, symbol: str) -> set[str]:
    """Files whose chunks define `symbol` or a member of it (from the BM25 records)."""
    from .symbol_lookup import _load_records

    _, qualifier = split_symbol(symbol)
    owner = qualifier or split_symbol(symbol)[0]
    files: set[str] = set()
    for rec in _load_records(repo_id):
        base = (rec.get("symbol") or "").split(":", 1)[0]
        if base == owner or base.startswith(owner + ".") or base == symbol:
            files.add(rec.get("file_path", ""))
    return files


def _edges(repo_id: str, column: str, symbol: str, files: set[str] | None) -> list[dict]:
    """Edges whose `column` ('caller_sym' or 'callee_sym') matches symbol.

    With `files`, keep only edges in those files (caller_file for callees,
    callee_file for callers); if that leaves nothing, return all name matches.
    """
    bare, _ = split_symbol(symbol)
    names = {symbol, bare}
    with SessionLocal() as session:
        rows = (
            session.query(CallEdge)
            .filter(CallEdge.repo_id == repo_id, getattr(CallEdge, column).in_(names))
            .all()
        )
        found = []
        for r in rows:
            found.append(r.to_dict())
    if files:
        file_key = "caller_file" if column == "caller_sym" else "callee_file"
        narrowed = []
        for e in found:
            if e.get(file_key) in files:
                narrowed.append(e)
        if narrowed:
            return narrowed
    return found


def _files_for(repo_id: str, symbol: str) -> set[str] | None:
    return defining_files(repo_id, symbol) if split_symbol(symbol)[1] else None


# ─── Primitive queries ─────────────────────────────────────────────────────────

def callees(repo_id: str, symbol: str, files: set[str] | None = None) -> list[dict]:
    """Edges called from `symbol` (what does X call). Accepts 'Class.method' or 'method'."""
    return _edges(repo_id, "caller_sym", symbol, files if files is not None else _files_for(repo_id, symbol))


def callers(repo_id: str, symbol: str, files: set[str] | None = None) -> list[dict]:
    """Edges that call `symbol` (who calls X). Accepts 'Class.method' or 'method'."""
    return _edges(repo_id, "callee_sym", symbol, files if files is not None else _files_for(repo_id, symbol))


def all_calls(repo_id: str) -> list[tuple]:
    """(caller_file, caller_sym, callee_file, callee_sym, line) of every call whose target file is known."""
    with SessionLocal() as session:
        return (
            session.query(CallEdge.caller_file, CallEdge.caller_sym, CallEdge.callee_file,
                          CallEdge.callee_sym, CallEdge.line)
            .filter(CallEdge.repo_id == repo_id, CallEdge.edge_type == "call", CallEdge.callee_file.isnot(None))
            .all()
        )


# ─── Main functions ────────────────────────────────────────────────────────────

# repo id -> the result of main_parts; dropped when the repo is re-indexed or deleted.
_main_parts: dict[str, list[dict]] = {}


def main_parts(repo_id: str) -> list[dict]:
    """Up to 8 {file, symbol} of the functions that hold the repo together, best first; [] without call edges."""
    if repo_id not in _main_parts:
        from ..retrieval import pinning

        parts = []
        for record in pinning.main_code(repo_id):
            parts.append({"file": record["file_path"], "symbol": record["symbol"].split(":")[0]})
        _main_parts[repo_id] = parts
    return _main_parts[repo_id]


def forget_main_parts(repo_id: str) -> None:
    _main_parts.pop(repo_id, None)
