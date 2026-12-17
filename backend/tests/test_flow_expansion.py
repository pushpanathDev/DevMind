"""Flow questions that name a starting symbol must reach the files it flows into.

"Starting from StateGraph.compile() in .../graph/state.py, trace execution" found
state.py but ranked pregel/main.py 7th, and only as its summary chunk: compile's
call edges never point there. compile builds a CompiledStateGraph, whose base
class Pregel lives in pregel/main.py, so expansion follows call edges and that
inheritance hop.
"""

import logging

from app.domain import RetrievedChunk
from app.retrieval import flow, hybrid
from app.services import graph_service, query_service, symbol_lookup

STATE = "libs/langgraph/langgraph/graph/state.py"
MAIN = "libs/langgraph/langgraph/pregel/main.py"
TYPES = "libs/langgraph/langgraph/types.py"
MEMORY = "libs/checkpoint/langgraph/checkpoint/memory/__init__.py"
QUESTION = ("Starting from StateGraph.compile() in libs/langgraph/langgraph/graph/state.py, "
            "what files does execution flow into?")


def _chunk(path, symbol, score=1.0, chunk_type="code", sources=("dense",)):
    return RetrievedChunk(id=f"{path}:{symbol}", file_path=path, start_line=1, end_line=9,
                          language="python", symbol=symbol, kind="function", code="...",
                          score=score, sources=list(sources), chunk_type=chunk_type)


def test_flow_targets_are_extracted():
    symbols, files = flow.flow_start_targets(QUESTION)
    assert symbols == ["StateGraph.compile"] and files == [STATE]
    assert flow.flow_start_targets("Trace the flow from `run_agent` in `graph.py`") == (
        ["run_agent"], ["graph.py"])
    assert flow.flow_start_targets("How does the request flow work?") == ([], [])


RECORDS = [
    {"symbol": "StateGraph.compile:1177-1236", "kind": "block", "file_path": STATE,
     "code": "def compile(self):\n    compiled = CompiledStateGraph[StateT](builder=self)\n"},
    {"symbol": "CompiledStateGraph", "kind": "class", "file_path": STATE,
     "code": "class CompiledStateGraph(\n    Pregel[StateT, ContextT],\n    Generic[StateT],\n):\n"},
    {"symbol": "Pregel", "kind": "class", "file_path": MAIN, "code": "class Pregel(PregelProtocol):"},
]


def _expand(monkeypatch, retrieved):
    edges = [
        {"caller_sym": "compile", "caller_file": STATE, "callee_sym": "list", "callee_file": MEMORY},
        {"caller_sym": "compile", "caller_file": STATE, "callee_sym": "ensure_valid_checkpointer",
         "callee_file": TYPES},
        {"caller_sym": "compile", "caller_file": STATE, "callee_sym": "validate", "callee_file": STATE},
        {"caller_sym": "compile", "caller_file": STATE, "callee_sym": "isinstance", "callee_file": None},
    ]
    monkeypatch.setattr(graph_service, "callees", lambda repo, sym, files=None: edges)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo: RECORDS)
    monkeypatch.setattr(flow.embedder, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(flow.chunk_store, "dense_in_file",
                        lambda repo, vec, path, k=1: [_chunk(path, f"best-in-{path}")])
    return flow.expand_flow_start("r", QUESTION, retrieved)


def test_expansion_follows_calls_and_inheritance(monkeypatch, caplog):
    with caplog.at_level(logging.DEBUG, logger="devmind.query"):
        out = _expand(monkeypatch, [_chunk(STATE, "StateGraph.compile:1177-1236", score=2.0)])
    added = [c.file_path for c in out if "callgraph" in c.sources]
    assert added[0] == MAIN                 # base class of what compile builds
    assert TYPES in added                   # direct callee in another file
    assert MEMORY not in added              # builtin `list` mis-resolved: skipped
    assert STATE not in added               # already retrieved / same file
    assert "Call graph expansion added libs/langgraph/langgraph/pregel/main.py for symbol StateGraph.compile" \
        in caplog.text


def test_expansion_is_limited_and_skips_retrieved_files(monkeypatch):
    out = _expand(monkeypatch, [_chunk(STATE, "x"), _chunk(MAIN, "Pregel.stream")])
    added = [c.file_path for c in out if "callgraph" in c.sources]
    assert MAIN not in added and len(added) <= 5


def test_expanded_files_land_right_after_the_top_chunk(monkeypatch):
    retrieved = [_chunk("libs/x/a.py", "a", score=3.0), _chunk(STATE, "compile", score=2.0),
                 _chunk("libs/x/b.py", "b", score=1.5)]
    out = query_service._prioritize_chunk_types(_expand(monkeypatch, retrieved), 10)
    ranks = [c.file_path for c in out]
    assert ranks.index(MAIN) <= 1


def test_named_start_symbol_ranks_first(monkeypatch):
    """Live run: compile itself was not retrieved; only the StateGraph header, at rank 8."""
    records = RECORDS + [
        {"id": "w1", "symbol": "StateGraph.compile:1177-1236", "kind": "block", "file_path": STATE,
         "start_line": 1177, "end_line": 1236, "code": "def compile(self, checkpointer=None):"},
        {"id": "w5", "symbol": "StateGraph.compile:1377-1401", "kind": "block", "file_path": STATE,
         "start_line": 1377, "end_line": 1401, "code": "    return compiled.validate()"},
        {"id": "w3", "symbol": "StateGraph.compile:1277-1336", "kind": "block", "file_path": STATE,
         "start_line": 1277, "end_line": 1336, "code": "    # middle part"},
    ]
    retrieved = [_chunk("libs/x/message.py", "MessageGraph", score=3.9), _chunk(STATE, "StateGraph", score=2.2)]
    _expand(monkeypatch, retrieved)   # installs the fakes
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo: records)
    out = query_service._prioritize_chunk_types(
        flow.expand_flow_start("r", QUESTION, retrieved), 10)
    top = [(c.file_path, c.start_line) for c in out[:2]]
    assert (STATE, 1177) in top and (STATE, 1377) in top     # first window + the return
    assert (STATE, 1277) not in [(c.file_path, c.start_line) for c in out]
