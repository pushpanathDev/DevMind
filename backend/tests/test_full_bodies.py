"""The model must see function bodies, not just signatures and docstrings.

Eval 2026-10-28 (a4): the agent read add_conditional_edges four times and said
"only the signature is shown": read_file showed 700 chars per chunk, and the
docstring filled them. RAG cut every chunk at 1,200 chars (r03: the backoff
code of run_with_retry was cut, and the model invented it).
"""


from app.domain import RetrievedChunk
from app.llm import context
from app.llm.code_view import clip, compact, view
from app.retrieval.chunk_cut import cut_around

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


# ── Focus names: a cut chunk keeps the lines around them ──────────────────────

def _long_function(calls):
    """300 lines; these lines call measure, each followed by the line that uses the result."""
    lines = ["def prepare(self, body):"]
    for n in range(1, 300):
        lines.append(f"    step_{n} = remeasure(step_{n - 1})")
    for n in calls:
        lines[n] = f"    size_{n} = measure(body)"
        lines[n + 1] = f"    self.headers['Length-{n}'] = size_{n}"
    return "\n".join(lines)


def test_clip_keeps_the_lines_around_a_focus_name():
    out = clip(_long_function([150]), 2500, focus=["measure"])
    lines = out.split("\n")
    assert len(out) <= 2500
    assert lines[0] == "def prepare(self, body):"
    hit = lines.index("    size_150 = measure(body)")
    assert lines[hit - 4] == "    step_146 = remeasure(step_145)"
    assert lines[hit - 5] == "    ... [141 lines omitted] ..."            # after the 5 first lines
    assert lines[hit + 1] == "    self.headers['Length-150'] = size_150"
    assert lines[hit + 25] == "    step_175 = remeasure(step_174)"
    assert lines[-1] == "    step_299 = remeasure(step_298)"
    assert out.count("lines omitted") == 2


def test_clip_counts_every_omitted_line():
    out = clip(_long_function([60, 200]), 2000, focus=["measure"])
    shown = omitted = 0
    for line in out.split("\n"):
        if "lines omitted" in line:
            omitted += int(line.split("[")[1].split(" ")[0])
        else:
            shown += 1
    assert shown + omitted == 300


def test_a_small_budget_shows_every_call_and_what_follows_it():
    out = clip(_long_function([80, 150, 220]), 900, focus=["measure"])
    assert len(out) <= 900
    for n in (80, 150, 220):
        assert f"size_{n} = measure(body)" in out and f"'Length-{n}'" in out


def test_clip_is_unchanged_without_a_match():
    code = _long_function([])      # only "remeasure": not a whole word
    plain = clip(code, 2500)
    assert clip(code, 2500, focus=["measure"]) == plain
    assert clip(code, 2500, focus=[]) == plain
    assert clip(_long_function([150]), 2500) != clip(_long_function([150]), 2500, focus=["measure"])
    short = "def f():\n    return measure(1)"
    assert clip(short, 2500, focus=["measure"]) == short


def test_a_line_longer_than_the_budget_is_skipped():
    code = "\n".join(["first"] + ["measure " * 200] + ["other"] * 200 + ["last"])
    assert clip(code, 400, focus=["measure"]).startswith("first\n    ... [1 lines omitted] ...\nother")


def test_the_prompt_shows_the_lines_after_a_call_in_the_middle():
    chunks = [_chunk("prepare", code=_long_function([150]), start=1, end=300)]
    for i in range(9):
        chunks.append(_chunk(f"other_{i}", code=_long_function([]), start=1, end=300, path=f"pkg/o{i}.py"))
    without = context.build_context_block(chunks, max_chunk_chars=1200, max_total_chars=14000)
    block = context.build_context_block(chunks, max_chunk_chars=1200, max_total_chars=14000, focus=["measure"])
    assert "'Length-150'" not in without
    assert "'Length-150'" in block and len(block) <= 14000


def test_agent_chunks_are_sized_like_supporting_chunks():
    chunks = []
    for i in range(8):
        chunks.append(_chunk(f"hit_{i}", code=_long_function([]), start=1, end=300, path=f"pkg/h{i}.py"))
    picked = _chunk("picked", code=_long_function([]), start=1, end=300, path="pkg/picked.py")
    picked.sources = ["agent"]
    chunks.append(picked)
    views = context.clipped_views(chunks, [""] * 9, 1200, 14000)
    assert len(views[8]) > 5000 and len(views[7]) < 1300


def test_every_agent_chunk_stays_visible():
    """Ten long picks: the first ones must not take the space of the others."""
    chunks = []
    for i in range(10):
        picked = _chunk(f"pick_{i}", code=_long_function([]), start=1, end=300, path=f"pkg/p{i}.py")
        picked.sources = ["agent"]
        chunks.append(picked)
    for view in context.clipped_views(chunks, [""] * 10, 1200, 11000):
        assert len(view) > 900


# ── Line numbers of the file ──────────────────────────────────────────────────

def _labels(text):
    """number -> code, for the lines that carry a number."""
    found = {}
    for line in text.split("\n"):
        number, _, code = line.partition(" ")
        if number.isdigit():
            found[int(number)] = code.strip()
    return found


def test_the_view_numbers_every_line_but_the_blank_ones():
    assert view("def f():\n\n    x = 1\n    return x", 98, 101) == "98 def f():\n\n100     x = 1\n101     return x"


def test_numbers_stay_right_in_a_clipped_function():
    code = "\n".join(f"x{n} = {n}" for n in range(501, 801))
    for focus in (None, ["x650"]):
        out = clip(code, 900, 501, 800, focus)
        assert "lines omitted" in out and len(out) <= 900
        labels = _labels(out)
        assert len(labels) + out.count("lines omitted") == len(out.split("\n"))
        for number, text in labels.items():
            assert text == f"x{number} = {number}"


def test_numbers_stay_right_after_a_hidden_docstring():
    code = 'def f():\n    """First.\n\n    More.\n    Even more.\n    """\n    return 1'
    assert view(code, 41, 47) == '41 def f():\n42     """First. [5 docstring lines hidden]"""\n47     return 1'


def test_numbers_stay_right_after_a_placeholder():
    code = "def outer():\n    ... [lines 12-18: inner, indexed separately]\n    inner()\n    return 2\nMethods: a, b"
    # The last line was added by the chunker: it is not in the file.
    assert view(code, 11, 20) == (
        "11 def outer():\n    ... [lines 12-18: inner, indexed separately]\n19     inner()\n20     return 2\nMethods: a, b")
    record = {"id": "1", "file_path": "a.py", "start_line": 11, "end_line": 20, "code": code}
    piece, _ = cut_around(record, 19, "agent")
    assert _labels(view(piece.code, piece.start_line, piece.end_line)) == {11: "def outer():", 19: "inner()", 20: "return 2"}
