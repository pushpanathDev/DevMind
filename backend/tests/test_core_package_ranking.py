"""Questions about the library itself should see the main package first, not
SDK, client, CLI, integration or benchmark code (the big-question run picked
langgraph_sdk's _ServerRuntimeBase as "the runtime")."""

import pytest

from app.domain import RetrievedChunk
from app.retrieval import hybrid
from app.services import query_service

SDK = "libs/sdk-py/langgraph_sdk/runtime.py"
INTEGRATION = "libs/sdk-py/integration/graph/factory_graph.py"
BENCH = "libs/langgraph/bench/__main__.py"
CORE = "libs/langgraph/langgraph/pregel/_loop.py"


def _chunk(path, score, symbol):
    return RetrievedChunk(id=path + symbol, file_path=path, start_line=1, end_line=9, language="python",
                          symbol=symbol, kind="function", code="def x(): ...", score=score,
                          sources=["dense"], chunk_type="code")


@pytest.mark.parametrize("path, peripheral", [
    (SDK, True), (INTEGRATION, True), (BENCH, True), ("libs/cli/langgraph_cli/cli.py", True),
    (CORE, False), ("libs/prebuilt/langgraph/prebuilt/tool_node.py", False),
])
def test_peripheral_paths(path, peripheral):
    assert hybrid.is_peripheral(path) is peripheral


def _retrieve(monkeypatch, question):
    hits = [_chunk(SDK, 0.9, "_ServerRuntimeBase"), _chunk(INTEGRATION, 0.8, "make_graph"),
            _chunk(CORE, 0.3, "SyncPregelLoop")]
    monkeypatch.setattr(hybrid.embedder, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(hybrid.chunk_store, "dense", lambda *a, **k: list(hits))
    monkeypatch.setattr(hybrid.chunk_store, "bm25", lambda *a, **k: [])
    monkeypatch.setattr(hybrid, "_rerank_scores", lambda q, c: None)   # no reranking, whatever the provider
    return [c.file_path for c in hybrid.retrieve("r", question, final_k=3)]


def test_core_code_ranks_above_sdk_for_library_questions(monkeypatch):
    assert _retrieve(monkeypatch, "How does the runtime execution loop run nodes?")[0] == CORE


def test_sdk_ranks_normally_when_asked_about_the_sdk(monkeypatch):
    assert _retrieve(monkeypatch, "How does the SDK runtime work?")[0] == SDK


def test_final_prioritisation_keeps_core_first():
    chunks = [_chunk(SDK, 0.9, "a"), _chunk(CORE, 0.3, "b")]
    ranked = query_service._prioritize_chunk_types(chunks, 2, demote_peripheral=True)
    assert ranked[0].file_path == CORE
