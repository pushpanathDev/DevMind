"""Big classes must stay findable by name, methods are Class.method, tests are
down-weighted, and same-named callees resolve to the definition the caller imports.
"""

import textwrap
from pathlib import Path

from app.domain import Chunk
from app.ingestion import call_graph, chunker, repo_map
from app.ingestion.walker import SourceFile
from app.retrieval import chunk_store, hybrid
from app.services import symbol_lookup


def _big_class_source() -> str:
    filler = "\n".join(f"        x{i} = {i}" for i in range(120))
    return textwrap.dedent('''\
        import os


        class StateGraph:
            """A graph whose nodes communicate by reading and writing to a shared state."""

            def __init__(self, schema):
                self.schema = schema

            def add_node(self, name, action):
                """Add a node."""
        {filler}
                return self

            def compile(self, checkpointer=None):
                """Compile into a runnable Pregel graph."""
        {filler}
                return checkpointer


        class Small:
            def go(self):
                return 1
        ''').replace("{filler}", filler)


def _chunks(tmp_path: Path):
    f = tmp_path / "state.py"
    f.write_text(_big_class_source(), encoding="utf-8")
    sf = SourceFile(abs_path=f, rel_path="libs/langgraph/graph/state.py", language="python")
    return chunker.chunk_file(sf, "repo")


def test_big_class_gets_a_header_chunk(tmp_path):
    chunks = _chunks(tmp_path)
    headers = [c for c in chunks if c.symbol == "StateGraph" and c.kind == "class"]
    assert len(headers) == 1, [c.symbol for c in chunks]
    code = headers[0].code
    assert "class StateGraph" in code
    assert "shared state" in code                      # docstring
    assert "compile(self, checkpointer=None)" in code  # method list with signatures
    assert "add_node" in code


def test_methods_are_named_class_dot_method(tmp_path):
    symbols = {c.symbol for c in _chunks(tmp_path)}
    assert "StateGraph.compile" in symbols
    assert "StateGraph.add_node" in symbols
    assert "compile" not in symbols
    assert "Small" in symbols          # small classes stay one chunk


def _rec(symbol, path, chunk_type="code", kind="function", code="pass"):
    return {"id": f"{path}:{symbol}", "repo_id": "r", "file_path": path, "start_line": 1, "end_line": 5,
            "language": "python", "symbol": symbol, "kind": kind, "code": code, "chunk_type": chunk_type}


def test_symbol_lookup_finds_class_and_member(monkeypatch):
    records = [
        _rec("test_state_graph", "libs/tests/test_graph.py", "test", code="StateGraph compile"),
        _rec("StateGraph", "libs/graph/state.py", kind="class", code="class StateGraph:"),
        _rec("compile_helper", "libs/util.py", code="def compile_helper():"),   # prefix match
        _rec("StateGraph.compile", "libs/graph/state.py", code="def compile(self):"),
    ]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)

    top = symbol_lookup.lookup("r", "StateGraph", k=3)[0]
    assert top.chunk.symbol == "StateGraph" and top.match_type == "exact"
    member = symbol_lookup.lookup("r", "compile", k=3)[0]
    assert member.chunk.symbol == "StateGraph.compile"


def test_bm25_can_exclude_tests(monkeypatch):
    records = [
        _rec("test_checkpoint_saved", "libs/tests/test_cp.py", "test", code="checkpoint saved put"),
        _rec("_put_checkpoint", "libs/pregel/_loop.py", code="checkpoint put saver"),
        # unrelated docs so BM25's IDF is positive (with 2 docs it is exactly 0)
        *[_rec(f"other{i}", f"libs/x{i}.py", code="unrelated words here") for i in range(4)],
    ]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    hits = chunk_store.bm25("r", "checkpoint put", 5, exclude_tests=True)
    assert [h.symbol for h in hits] == ["_put_checkpoint"]


def test_hybrid_down_weights_tests_unless_asked(monkeypatch):
    calls = []

    def fake_dense(repo_id, vec, k, exclude_tests=False):
        calls.append(("dense", exclude_tests))
        return []

    def fake_sparse(repo_id, text, k, exclude_tests=False):
        calls.append(("sparse", exclude_tests))
        return []

    monkeypatch.setattr(hybrid.embedder, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(hybrid.chunk_store, "dense", fake_dense)
    monkeypatch.setattr(hybrid.chunk_store, "bm25", fake_sparse)

    hybrid.retrieve("r", "Which function saves the checkpoint?")
    assert ("dense", True) in calls and ("sparse", True) in calls
    calls.clear()
    hybrid.retrieve("r", "Which tests cover checkpoint saving?")
    assert ("dense", True) not in calls and ("sparse", True) not in calls


# ─── Callee resolution: prefer the definition the caller imports ─────────────

def _repo(tmp_path, runner_src):
    files = {  # pkg_b first: the old "first definition wins" index picks pkg_b everywhere
        "pkg_b/store.py": "def get():\n    return 'b'\n",
        "pkg_a/client.py": "def get():\n    return 'a'\n",
        "pkg_b/runner.py": runner_src,
        "pkg_c/other.py": "def call_it():\n    return get()\n",
    }
    sfs = []
    for rel, src in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, encoding="utf-8")
        sfs.append(SourceFile(abs_path=p, rel_path=rel, language="python"))
    chunks = chunker.chunk_repo(sfs, "r")
    edges = call_graph.extract_edges(sfs, chunks, "r")
    return {(e["caller_file"], e["caller_sym"], e["callee_sym"]): e["callee_file"] for e in edges}


def test_callee_resolves_to_imported_definition(tmp_path):
    edges = _repo(tmp_path, "from pkg_a.client import get\n\ndef run():\n    return get()\n")
    assert edges[("pkg_b/runner.py", "run", "get")] == "pkg_a/client.py"


def test_same_named_callers_in_two_files_give_two_edges(tmp_path):
    sfs = []
    for rel in ("app.py", "blueprints.py"):
        p = tmp_path / rel
        p.write_text("def send():\n    return max_age()\n", encoding="utf-8")
        sfs.append(SourceFile(abs_path=p, rel_path=rel, language="python"))
    callers = []
    for e in call_graph.extract_edges(sfs, chunker.chunk_repo(sfs, "r"), "r"):
        callers.append((e["caller_file"], e["caller_sym"], e["callee_sym"], e["line"]))
    assert callers == [("app.py", "send", "max_age", 2), ("blueprints.py", "send", "max_age", 2)]


def test_callee_without_import_prefers_same_package_and_skips_ambiguous(tmp_path):
    edges = _repo(tmp_path, "def run():\n    return get()\n")
    assert edges[("pkg_b/runner.py", "run", "get")] == "pkg_b/store.py"
    assert edges[("pkg_c/other.py", "call_it", "get")] is None   # no import, no nearby definition


def test_dotted_import_finds_the_file_with_the_whole_name(tmp_path):
    files = {
        "user.ts": "export function load() { return 1; }\n",
        "user.service.ts": "export function load() { return 2; }\n",
        "foo.ts": "export function run() { return 3; }\n",
        "main.ts": "import { load } from './user.service';\nimport { run } from './foo.js';\n"
                   "function start() { return load() + run(); }\n",
    }
    sfs = []
    for rel, src in files.items():
        p = tmp_path / rel
        p.write_text(src, encoding="utf-8")
        sfs.append(SourceFile(abs_path=p, rel_path=rel, language="typescript"))
    targets = {}
    for e in call_graph.extract_edges(sfs, chunker.chunk_repo(sfs, "r"), "r"):
        targets[e["callee_sym"]] = e["callee_file"]
    assert targets["./user.service"] == "user.service.ts"
    assert targets["./foo.js"] == "foo.ts"
    assert targets["load"] == "user.service.ts"     # the call follows the import
    assert call_graph._js_hints("src", "import x from './foo.js'") == ["src/foo"]


def test_repo_map_keeps_names_that_start_with_l():
    chunks = []
    for symbol, kind in (("Logger", "class"), ("Link", "function"), ("L1-60", "window")):
        chunks.append(Chunk(id=symbol, repo_id="r", file_path="a.py", start_line=1, end_line=2,
                            language="python", symbol=symbol, kind=kind, code="x"))
    assert repo_map.build_repo_map(chunks) == "a.py\n  class Logger\n  def Link"
