"""The model must see function bodies, not just signatures and docstrings.

Eval 2026-10-28 (a4): the agent read add_conditional_edges four times and said
"only the signature is shown": read_file showed 700 chars per chunk, and the
docstring filled them. RAG cut every chunk at 1,200 chars (r03: the backoff
code of run_with_retry was cut, and the model invented it).
"""


from app.domain import RetrievedChunk
from app.llm import context
from app.llm.code_view import clip, compact

DOC = "\n".join(f"        Docstring line {i} explaining the arguments in detail." for i in range(30))
BODY = "\n".join(f"        branch_{i} = self.branches[source][name_{i}]" for i in range(30))
CODE = (
    "    def add_conditional_edges(self, source, path, path_map=None):\n"
    '        """Add a conditional edge from the starting node to any number of destination nodes.\n'
    f"{DOC}\n"
    '        """\n'
    f"{BODY}\n"
    '        return "BODY_END_MARKER"\n'
)
FILE = "libs/langgraph/langgraph/graph/state.py"


def _chunk(symbol="StateGraph.add_conditional_edges", code=CODE, start=982, end=1050, path=FILE):
    return RetrievedChunk(id=f"{symbol}-{start}", file_path=path, start_line=start, end_line=end,
                          language="python", symbol=symbol, kind="function", code=code,
                          score=1.0, chunk_type="code")


# ── compact / clip ────────────────────────────────────────────────────────────

def test_long_docstring_collapses_to_its_first_line():
    out = compact(CODE)
    assert "Add a conditional edge" in out
    assert "Docstring line 7" not in out
    assert "docstring lines hidden" in out
    assert 'return "BODY_END_MARKER"' in out


def test_short_docstrings_and_other_strings_are_kept():
    code = (
        "def f():\n"
        '    """One line."""\n'
        "    conn.executescript(\n"
        '        """\n'
        "        CREATE TABLE IF NOT EXISTS checkpoints (\n"
        "            thread_id TEXT NOT NULL,\n"
        "            checkpoint BLOB\n"
        "        );\n"
        '        """\n'
        "    )\n"
    )
    assert compact(code) == code


def test_jsdoc_blocks_collapse_too():
    code = "/**\n * Render the page.\n * @param a first\n * @param b second\n * @returns html\n */\nfunction render(a, b) { return a + b }\n"
    out = compact(code)
    assert "Render the page." in out and "@param b" not in out
    assert "function render(a, b)" in out


def test_clip_keeps_head_and_tail():
    code = "\n".join(f"line_{i} = {i}" for i in range(400))
    out = clip(code, 1000)
    assert len(out) <= 1100
    assert "line_0 = 0" in out and "line_399 = 399" in out
    assert "lines omitted" in out


# ── RAG prompt ────────────────────────────────────────────────────────────────

def test_rag_block_shows_the_body_of_the_top_chunk():
    others = [_chunk(f"helper_{i}", code=f"def helper_{i}():\n    return {i}\n", start=i * 10 + 1, end=i * 10 + 2,
                     path=f"pkg/h{i}.py") for i in range(9)]
    block = context.build_context_block([_chunk(), *others], max_chunk_chars=1200, max_total_chars=14000)
    assert 'return "BODY_END_MARKER"' in block
    assert "helper_8" in block, "lower-ranked chunks must still be shown"


def test_rag_block_stays_within_the_total_budget():
    many = [_chunk(f"f{i}", start=i * 100 + 1, end=i * 100 + 60, path=f"pkg/m{i}.py") for i in range(13)]
    block = context.build_context_block(many, max_chunk_chars=1200, max_total_chars=14000)
    assert len(block) <= 14500



def test_supporting_chunks_get_space_before_ordinary_hits():
    """Run 6 (r15, r20): the stitched BranchSpec chunk and ToolInvocationError sat at the
    end of the prompt and got only an equal share, so the code that answered the question
    (BranchSpec._route, the message template) was cut out of the middle."""
    def chunk(symbol, code, source=None, path=None):
        c = _chunk(symbol, code=code, start=1, end=200, path=path or f"pkg/{symbol}.py")
        if source:
            c.sources = [source]
        return c

    filler = "\n".join(f"    value_{i} = compute(value_{i})" for i in range(90))
    hits = [chunk(f"hit_{i}", f"def hit_{i}():\n{filler}") for i in range(8)]
    half = "\n".join(filler.split("\n")[:70])   # ~4,800 chars in all, like the real BranchSpec (5,037)
    supporting = chunk("BranchSpec", f"class BranchSpec:\n{half}\n    def _route(self):\n        return self.path.invoke(x)\n{half}",
                       source="stitched")
    block = context.build_context_block(hits + [supporting], max_chunk_chars=1200, max_total_chars=14000)
    assert "self.path.invoke(x)" in block
