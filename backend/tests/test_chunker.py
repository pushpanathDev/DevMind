"""AST chunking tests. Skipped if tree-sitter-language-pack is unavailable."""

import tempfile
from pathlib import Path

import pytest

tree_sitter_language_pack = pytest.importorskip("tree_sitter_language_pack")

from app.ingestion import call_graph, chunker  # noqa: E402
from app.ingestion.walker import SourceFile  # noqa: E402

PY_SOURCE = '''\
import os


def greet(name):
    return f"hello {name}"


class Service:
    def start(self):
        return True

    def stop(self):
        return False
'''

JS_SOURCE = """\
function add(a, b) {
  return a + b;
}

const mul = (a, b) => {
  return a * b;
};

class Calc {
  square(x) {
    return x * x;
  }
}
"""


def _chunk(source: str, suffix: str, language: str):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"sample{suffix}"
        path.write_text(source, encoding="utf-8")
        sf = SourceFile(abs_path=path, rel_path=f"sample{suffix}", language=language)
        return chunker.chunk_file(sf, repo_id="testrepo")


def test_python_chunking_extracts_symbols():
    chunks = _chunk(PY_SOURCE, ".py", "python")
    symbols = {c.symbol for c in chunks}
    assert "greet" in symbols
    # Service is small, so it is captured whole as one class chunk.
    assert "Service" in symbols
    for c in chunks:
        assert c.start_line >= 1
        assert c.end_line >= c.start_line
        assert c.code.strip()


def test_javascript_chunking_extracts_symbols():
    chunks = _chunk(JS_SOURCE, ".js", "javascript")
    symbols = {c.symbol for c in chunks}
    assert "add" in symbols
    assert "mul" in symbols  # named arrow function
    assert "Calc" in symbols


def test_fallback_for_no_definitions():
    chunks = _chunk("x = 1\ny = 2\n", ".py", "python")
    assert chunks  # nothing dropped: line-window fallback
    assert all(c.kind == "block" for c in chunks)


def test_failed_parser_load_is_tried_again_in_the_next_job(tmp_path, monkeypatch, caplog):
    python_language = tree_sitter_language_pack.get_language("python")
    asked = []

    def load(name):
        asked.append(name)
        if len(asked) == 1:
            raise OSError("no network")
        return python_language     # any working language: the C# one would be a download

    monkeypatch.setattr(tree_sitter_language_pack, "get_language", load)
    monkeypatch.setattr(chunker, "_parser_cache", {})
    files = []
    for name in ("A.cs", "B.cs"):
        path = tmp_path / name
        path.write_text("class A {}\n", encoding="utf-8")
        files.append(SourceFile(abs_path=path, rel_path=name, language="c_sharp"))

    chunks = chunker.chunk_repo(files, "r")
    assert asked == ["csharp"]     # one try for both files
    assert chunks[0].language == "c_sharp"
    assert "c_sharp" in caplog.text and "no network" in caplog.text

    chunker.chunk_repo(files, "r")
    assert asked == ["csharp", "csharp"]
    assert chunker._get_parser("c_sharp") is not None


def test_a_long_symbol_is_cut_and_a_short_one_keeps_its_id():
    source_file = SourceFile(abs_path=Path("a.js"), rel_path="a.js", language="javascript")
    short = chunker._make_chunk(source_file, "r", 1, 2, "s" * 200, "function", "x")
    assert short.symbol == "s" * 200
    assert short.id == chunker._chunk_id("r", "a.js", 1, 2, "s" * 200)

    first = chunker._make_chunk(source_file, "r", 1, 1, "s" * 1500 + "a", "function", "x")
    second = chunker._make_chunk(source_file, "r", 1, 1, "s" * 1500 + "b", "function", "x")
    assert first.symbol == second.symbol == "s" * 200
    assert first.id != second.id


def test_edges_with_a_page_of_code_as_a_name_are_left_out(tmp_path):
    long_name = "n" * 201
    path = tmp_path / "a.js"
    path.write_text(f"function run() {{ {long_name}(); add(); }}\n"
                    f"function {long_name}() {{ add(); }}\nfunction add() {{}}\n", encoding="utf-8")
    source_file = SourceFile(abs_path=path, rel_path="a.js", language="javascript")
    pairs = []
    for edge in call_graph.extract_edges([source_file], chunker.chunk_file(source_file, "r"), "r"):
        pairs.append((edge["caller_sym"], edge["callee_sym"]))
    assert pairs == [("run", "add")]
