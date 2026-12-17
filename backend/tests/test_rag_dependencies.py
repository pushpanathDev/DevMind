"""RAG fixes after the re-index eval (2026-10-29).

r15: add_conditional_edges calls BranchSpec.from_path(...). The call edge had no
     file: methods of a class small enough to be one chunk were never indexed by
     name, so the stitcher could not follow it to _branch.py. The stitcher also
     took edges from *every* function in a retrieved file, in DB order, and
     filled its 3 slots with unrelated callees (coerce_timeout_policy).
r20: TOOL_CALL_ERROR_TEMPLATE is used by _handle_tool_error, a same-file helper
     of the retrieved _execute_tool_async; constants were never followed.
r12/a6: create_react_agent's ~300-line docstring became windows of pure
     docstring that outranked code and were all the agent read.
"""

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db
from app.db import Base, CallEdge
from app.domain import RetrievedChunk
from app.ingestion import call_graph, chunker
from app.ingestion.walker import SourceFile
from app.llm.citations import fix_citations
from app.retrieval import pinning, stitcher
from app.services import symbol_lookup

pytest.importorskip("tree_sitter_language_pack")


def _files(tmp_path: Path, files: dict[str, str]):
    sfs = []
    for rel, src in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, encoding="utf-8")
        sfs.append(SourceFile(abs_path=p, rel_path=rel, language="python"))
    return sfs


# ── Call graph: Class.method(...) calls ──────────────────────────────────────

def _edges(tmp_path, files):
    sfs = _files(tmp_path, files)
    chunks = chunker.chunk_repo(sfs, "r")
    return {(e["caller_sym"], e["callee_sym"]): e["callee_file"] for e in call_graph.extract_edges(sfs, chunks, "r")}


BRANCH = (
    "class BranchSpec:\n"
    "    @classmethod\n"
    "    def from_path(cls, path):\n"
    "        return cls()\n\n"
    "    def get(self, key):\n"
    "        return key\n"
)


def test_method_called_on_a_class_resolves_to_the_class_file(tmp_path):
    edges = _edges(tmp_path, {
        "lg/graph/_branch.py": BRANCH,
        "lg/graph/state.py": "from lg.graph._branch import BranchSpec\n\n"
                             "def add_conditional_edges(path):\n    return BranchSpec.from_path(path)\n",
    })
    assert edges[("add_conditional_edges", "from_path")] == "lg/graph/_branch.py"


def test_generic_method_on_an_object_stays_unresolved(tmp_path):
    edges = _edges(tmp_path, {
        "lg/graph/_branch.py": BRANCH,
        "lg/other/cache.py": "class Cache:\n    def get(self, key):\n        return 1\n",
        "lg/app/run.py": "def run(store):\n    return store.get('x')\n",
    })
    assert edges[("run", "get")] is None


# ── Stitcher: callees of the retrieved functions, found by record ────────────

STATE = "lg/graph/state.py"
BRANCH_FILE = "lg/graph/_branch.py"
RECORDS = [
    {"id": "ace", "symbol": "StateGraph.add_conditional_edges", "kind": "function", "file_path": STATE,
     "start_line": 982, "end_line": 1030, "language": "python", "code": "def add_conditional_edges(...): ...",
     "chunk_type": "code"},
    {"id": "bs", "symbol": "BranchSpec", "kind": "class", "file_path": BRANCH_FILE, "start_line": 83,
     "end_line": 225, "language": "python", "code": "class BranchSpec:\n    def from_path(cls): ...\n    def _route(self): ...",
     "chunk_type": "code"},
    {"id": "ct", "symbol": "coerce_timeout_policy", "kind": "function", "file_path": "lg/_internal/_timeout.py",
     "start_line": 14, "end_line": 18, "language": "python", "code": "def coerce_timeout_policy(): ...",
     "chunk_type": "code"},
]


@pytest.fixture
def edges_db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as s:
        # An unrelated function in the same file calls coerce_timeout_policy (listed first).
        s.add(CallEdge(id="e1", repo_id="r", caller_file=STATE, caller_sym="add_node",
                       callee_sym="coerce_timeout_policy", callee_file="lg/_internal/_timeout.py", line=1))
        s.add(CallEdge(id="e2", repo_id="r", caller_file=STATE, caller_sym="add_conditional_edges",
                       callee_sym="from_path", callee_file=BRANCH_FILE, line=2))
        s.commit()
    monkeypatch.setattr(app.db, "SessionLocal", Session)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: RECORDS)


def test_stitcher_follows_the_retrieved_function_into_the_class_chunk(edges_db):
    ace = RetrievedChunk.from_record(RECORDS[0], score=5.0)
    out = stitcher.stitch_context([ace], "r", max_stitched=1)
    assert [c.symbol for c in out[1:]] == ["BranchSpec"]


# ── Constants used by the retrieved code ─────────────────────────────────────

TOOL = "lg/prebuilt/tool_node.py"
TOOL_RECORDS = [
    {"id": "m", "symbol": "<module>:113-129", "kind": "block", "file_path": TOOL, "start_line": 113, "end_line": 129,
     "language": "python", "chunk_type": "code",
     "code": 'INVALID_TOOL_NAME_ERROR_TEMPLATE = "Error: {requested_tool} is not a valid tool"\n'
             'TOOL_CALL_ERROR_TEMPLATE = "Error: {error}\\n Please fix your mistakes."'},
    {"id": "h", "symbol": "_handle_tool_error", "kind": "function", "file_path": TOOL, "start_line": 402,
     "end_line": 449, "language": "python", "chunk_type": "code",
     "code": "def _handle_tool_error(e, flag):\n    content = TOOL_CALL_ERROR_TEMPLATE.format(error=repr(e))\n    return content"},
    {"id": "x", "symbol": "ToolNode._execute_tool_async", "kind": "function", "file_path": TOOL, "start_line": 1090,
     "end_line": 1189, "language": "python", "chunk_type": "code",
     "code": "async def _execute_tool_async(self, call):\n    try:\n        ...\n    except Exception as e:\n"
             "        content = _handle_tool_error(e, flag=self._handle_tool_errors)"},
    {"id": "d", "symbol": "_default_handle_tool_errors", "kind": "function", "file_path": TOOL, "start_line": 391,
     "end_line": 399, "language": "python", "chunk_type": "code",
     "code": "def _default_handle_tool_errors(e):\n    raise e"},
]


def _chunk(rec, score):
    return RetrievedChunk.from_record(rec, score=score)


def test_constant_used_through_a_same_file_helper_is_added(monkeypatch):
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: TOOL_RECORDS)
    chunks = [_chunk(TOOL_RECORDS[2], 5.0), _chunk(TOOL_RECORDS[3], 4.0)]
    out = pinning.add_used_constants("r", chunks)
    ids = [c.id for c in out]
    assert "m" in ids and "h" in ids, "the helper and the constant it uses must be added"
    assert ids[:2] == ["x", "d"], "retrieved chunks keep their order"


def test_constant_used_directly_is_added_once(monkeypatch):
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: TOOL_RECORDS)
    out = pinning.add_used_constants("r", [_chunk(TOOL_RECORDS[1], 5.0), _chunk(TOOL_RECORDS[0], 1.0)])
    assert [c.id for c in out] == ["h", "m"]


def test_a_named_constant_is_pinned(monkeypatch):
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: TOOL_RECORDS)
    out = pinning.pin_named_symbols("r", "Where is TOOL_CALL_ERROR_TEMPLATE defined?", [])
    assert [c.id for c in out] == ["m"]


# ── Chunker: windows that are only docstring ─────────────────────────────────

def test_docstring_only_windows_are_documentation(tmp_path):
    doc = "\n".join(f"        Usage note {i}: pass the model and the tools to build the agent." for i in range(150))
    body = "\n".join(f"    step_{i} = run(step_{i})" for i in range(120))
    src = f'def create_react_agent(model, tools):\n    """Create an agent.\n\n{doc}\n    """\n{body}\n    return graph\n'
    sf = _files(tmp_path, {"lg/prebuilt/agent.py": src})[0]
    chunks = chunker.chunk_file(sf, "r")
    docs = [c for c in chunks if c.chunk_type == "documentation"]
    code = [c for c in chunks if c.chunk_type == "code"]
    assert docs, "windows inside the docstring are labelled documentation"
    assert all("Usage note" in c.code for c in docs)
    assert any("def create_react_agent" in c.code for c in code), "the signature stays code"
    code_text = "\n".join(c.code for c in code)
    assert all(f"step_{i} = run" in code_text for i in range(120)), "every code line is still in a code chunk"
    assert "return graph" in code_text


# ── Citations: markdown links to sources ─────────────────────────────────────

def test_markdown_link_citations_become_file_citations():
    S = [[("libs/a/types.py", 903, 1046)]]
    assert fix_citations("see ([`libs/a/types.py:903-910`](#source-1))", S) == "see ([libs/a/types.py:903-910])"
