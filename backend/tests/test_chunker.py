"""AST chunking tests. Skipped if tree-sitter-language-pack is unavailable."""

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("tree_sitter_language_pack")

from app.ingestion import chunker  # noqa: E402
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
