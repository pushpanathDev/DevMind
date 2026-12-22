"""Agent tools over fake in-memory chunks and a fake call graph."""

import pytest

from app.agent import tools
from app.domain import RetrievedChunk
from app.retrieval import chunk_store, hybrid
from app.services import graph_service, symbol_lookup

APP = "src/app.py"
UTIL = "src/util.py"

RECORDS = [
    {"id": "1", "file_path": APP, "start_line": 1, "end_line": 4, "symbol": "run", "kind": "function",
     "chunk_type": "code", "code": "def run():\n    data = load()\n    return clean(data)\n"},
    # Overlaps the first chunk on line 3 and leaves a gap at lines 5-9.
    {"id": "2", "file_path": APP, "start_line": 3, "end_line": 4, "symbol": "tail", "kind": "function",
     "chunk_type": "code", "code": "    return clean(data)\n"},
    {"id": "3", "file_path": APP, "start_line": 10, "end_line": 11, "symbol": "Box.size", "kind": "method",
     "chunk_type": "code", "code": "def size(self):\n    return 1"},
    {"id": "4", "file_path": UTIL, "start_line": 20, "end_line": 21, "symbol": "clean", "kind": "function",
     "chunk_type": "code", "code": "def clean(x):\n    return x"},
]


def _edge(caller_file, caller_sym, callee_sym, callee_file, line, edge_type="call"):
    return {"caller_file": caller_file, "caller_sym": caller_sym, "callee_sym": callee_sym,
            "callee_file": callee_file, "line": line, "edge_type": edge_type}


EDGES = [
    _edge(APP, "run", "clean", UTIL, 3),
    _edge(APP, "run", "load", None, 2),
    _edge("tests/test_app.py", "test_run", "clean", UTIL, 7),
]


@pytest.fixture
def repo(monkeypatch):
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: RECORDS)
    monkeypatch.setattr(chunk_store, "bm25", lambda *a, **k: [])

    def callers(repo_id, name, files=None):
        out = []
        for e in EDGES:
            if e["callee_sym"] == name:
                out.append(e)
        return out

    def callees(repo_id, name, files=None):
        out = []
        for e in EDGES:
            if e["caller_sym"] == name:
                out.append(e)
        return out

    monkeypatch.setattr(graph_service, "callers", callers)
    monkeypatch.setattr(graph_service, "callees", callees)


def _chunk(i):
    return RetrievedChunk(id=str(i), file_path=f"f{i}.py", start_line=1, end_line=2,
                          language="python", symbol=f"s{i}", kind="function", code=f"code {i}")


# ─── search_code ───────────────────────────────────────────────────────────────

def test_search_code_formats_chunks(monkeypatch):
    seen = {}

    def fake_retrieve(repo_id, query, final_k=None, **kw):
        seen["k"] = final_k
        seen["rerank"] = kw["rerank"]
        return [_chunk(1), _chunk(2)]

    monkeypatch.setattr(hybrid, "retrieve", fake_retrieve)
    out = tools.search_code("r", "how")
    assert seen == {"k": 4, "rerank": False}
    assert out.startswith("f1.py:1-2  s1\ncode 1\n\nf2.py:1-2  s2\ncode 2")


def test_search_code_miss(monkeypatch):
    monkeypatch.setattr(hybrid, "retrieve", lambda *a, **k: [])
    assert tools.search_code("r", "zzz") == "No code found for: zzz"


def test_search_code_is_capped(monkeypatch):
    big = _chunk(1)
    big.code = "x = 1\n" * 3000
    monkeypatch.setattr(hybrid, "retrieve", lambda *a, **k: [big])
    out = tools.search_code("r", "q")
    assert len(out) < tools.MAX_CHARS + 200
    assert out.splitlines()[-1].startswith("[output cut:")


# ─── find_symbol ───────────────────────────────────────────────────────────────

def test_find_symbol_hit_and_member(repo):
    out = tools.find_symbol("r", "clean")
    assert out.startswith("src/util.py:20-21  clean\ndef clean(x):")
    assert "src/app.py:10-11  Box.size" in tools.find_symbol("r", "size")


def test_find_symbol_miss(repo):
    assert tools.find_symbol("r", "nothing_here") == "nothing_here was not found in the index."


def test_find_symbol_is_capped(repo, monkeypatch):
    big = [dict(RECORDS[3], code="y = 1\n" * 3000)]
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: big)
    out = tools.find_symbol("r", "clean")
    assert out.splitlines()[-1].startswith("[output cut:")


# ─── callers_of / callees_of ───────────────────────────────────────────────────

def test_callers_of_lists_path_function_and_line(repo):
    lines = tools.callers_of("r", "clean").split("\n")
    assert lines[0] == "src/app.py:3  run  return clean(data)"
    assert lines[1].startswith("tests/test_app.py:7  test_run")     # tests last
    assert len(lines) == 2


def test_callers_of_miss(repo):
    assert tools.callers_of("r", "nothing_here") == "nothing_here was not found in the index."
    assert tools.callers_of("r", "run") == "No callers of run found in the call graph."


def test_callers_of_is_capped(repo, monkeypatch):
    many = []
    for i in range(500):
        many.append(_edge(APP, f"caller_{i}", "clean", UTIL, 3))
    monkeypatch.setattr(graph_service, "callers", lambda *a, **k: many)
    out = tools.callers_of("r", "clean")
    assert len(out) < tools.MAX_CHARS + 200
    assert out.splitlines()[-1].startswith("[output cut:")


def test_callees_of_shows_definition_line(repo):
    lines = tools.callees_of("r", "run").split("\n")
    assert lines == ["clean  src/util.py:20", "not resolved (external or builtin): load"]


def test_callees_of_miss(repo):
    assert tools.callees_of("r", "nothing_here") == "nothing_here was not found in the index."
    assert tools.callees_of("r", "clean") == "clean calls nothing recorded in the call graph."


def test_callees_of_is_capped(repo, monkeypatch):
    many = []
    for i in range(500):
        many.append(_edge(APP, "run", f"callee_number_{i}", None, 3))
    monkeypatch.setattr(graph_service, "callees", lambda *a, **k: many)
    out = tools.callees_of("r", "run")
    assert out.splitlines()[-1].startswith("[output cut:")


# ─── grep_exact ────────────────────────────────────────────────────────────────

def test_grep_exact_hit_is_case_sensitive_and_skips_repeated_lines(repo):
    out = tools.grep_exact("r", "clean(data)")
    assert out == "src/app.py:3  return clean(data)"       # line 3 is in two chunks
    assert tools.grep_exact("r", "CLEAN(data)").startswith("No match")


def test_grep_exact_miss(repo):
    assert tools.grep_exact("r", "zzz") == "No match for 'zzz' in the indexed code."


def test_grep_exact_more_line(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=12, code="hit\n" * 12)]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    lines = tools.grep_exact("r", "hit").split("\n")
    assert len(lines) == 9
    assert lines[-1] == "4 more matches not shown"


def test_grep_exact_is_capped(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=8, code=("hit " + "z" * 5000 + "\n") * 8)]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    out = tools.grep_exact("r", "hit")
    assert len(out) < tools.MAX_CHARS + 200


def test_line_numbers_follow_placeholders_and_skip_the_method_list(repo, monkeypatch):
    outer = dict(RECORDS[0], end_line=22, symbol="outer:1-22", code=(
        "def outer():\n    ... [lines 2-20: inner, indexed separately]\n    inner()\n    return 2"))
    box = dict(RECORDS[0], id="2", start_line=30, end_line=31, symbol="Box", kind="class", code=(
        "class Box:\n    x = 1\n\n# class Box spans lines 30-90 (1 methods):\n#   L40: def inner(self):"))
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [outer, box])
    assert tools.grep_exact("r", "inner") == "src/app.py:21  inner()"
    assert tools.read_lines("r", APP, 20, 22).split("\n")[1:] == [
        "21:     inner()", "22:     return 2", "[lines not in any chunk: 20]"]


# ─── read_lines ────────────────────────────────────────────────────────────────

def test_read_lines_hit(repo):
    out = tools.read_lines("r", APP, 1, 3)
    assert out == "src/app.py:1-3\n1: def run():\n2:     data = load()\n3:     return clean(data)"


def test_read_lines_gap_message(repo):
    out = tools.read_lines("r", APP, 3, 11)
    assert out.split("\n")[-1] == "[lines not in any chunk: 5-9]"
    assert "10: def size(self):" in out


def test_read_lines_miss(repo):
    assert tools.read_lines("r", "nope.py", 1, 5).startswith("No indexed lines for nope.py:1-5")
    assert tools.read_lines("r", APP, 5, 9).startswith("No indexed lines")


def test_read_lines_is_limited_to_80_lines(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=200, code="\n".join(["x"] * 200))]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    out = tools.read_lines("r", APP, 1, 200).split("\n")
    assert out[0] == "src/app.py:1-80"
    assert out[80] == "80: x"
    assert out[-1] == "[range cut to 80 lines; call again from line 81]"


def test_read_lines_is_capped(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=80, code="\n".join(["y" * 200] * 80))]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    out = tools.read_lines("r", APP, 1, 80)
    assert out.splitlines()[-1] == "[output cut: read fewer lines]"
