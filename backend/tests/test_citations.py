"""gpt-oss cites with its own markers (【5†L1177-L1185】) or the RAG block labels
("Context 7"). Convert them to [file:start-end] so citations are clickable."""

import asyncio
from types import SimpleNamespace


from app.domain import RetrievedChunk
from app.llm import context, groq_client
import pytest

from app.llm.citations import fit_citations, fix_citations, remove_br, widen_part_citations
from app.retrieval import chunk_store
from app.services import query_service

SOURCES = [[("libs/a/state.py", 1177, 1236)], [("libs/b/_loop.py", 1198, 1345)]]


def test_context_labels_become_file_citations():
    out = fix_citations("Compiled here (Context 1) and saved in Context 2.", SOURCES)
    assert out == "Compiled here [libs/a/state.py:1177-1236] and saved in [libs/b/_loop.py:1198-1345]."


def test_gpt_oss_markers_absolute_relative_and_bare():
    assert fix_citations("x 【2†L1200-L1205】", SOURCES) == "x [libs/b/_loop.py:1200-1205]"
    assert fix_citations("x 【1†L1-L5】", SOURCES) == "x [libs/a/state.py:1177-1181]"   # offsets in the block
    assert fix_citations("x 【2†source】", SOURCES) == "x [libs/b/_loop.py:1198-1345]"


def test_unknown_markers_are_removed():
    assert fix_citations("text 【9†L1-L2】 more (Context 7)", SOURCES) == "text more"


def _chunk(path, start, end):
    return RetrievedChunk(id=path, file_path=path, start_line=start, end_line=end, language="python",
                          symbol="s", kind="function", code="def s(): ...", score=1.0, chunk_type="code")


class _Stream:
    def __init__(self, chunks):
        self.c = list(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.c:
            raise StopAsyncIteration
        return self.c.pop(0)


def _tok(text, finish=None):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text), finish_reason=finish)])


class _Pool:
    def __init__(self, chunks):
        async def create(**kw):
            return _Stream(chunks)
        self.entry = SimpleNamespace(api_key="k", is_available=lambda model: True, _async=SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))))

    def __len__(self):
        return 1

    def best_entry(self, model):
        return self.entry

    def mark_limited(self, *a):
        pass


def test_streamed_rag_answer_gets_a_corrected_replace_event(monkeypatch):
    monkeypatch.setattr(query_service, "retrieve", lambda *a, **k: [_chunk("libs/a/state.py", 1177, 1236)])
    monkeypatch.setattr(query_service, "_get_repo_map", lambda r: None)
    monkeypatch.setattr(query_service, "_ensure_ready", lambda r: None)
    monkeypatch.setattr(chunk_store, "load_records", lambda r: [])
    monkeypatch.setattr(groq_client, "_has_sufficient_context", lambda *a: True)
    monkeypatch.setattr(groq_client, "get_pool", lambda: _Pool([_tok("It is in (Con"), _tok("text 1)."), _tok("", "stop")]))

    async def collect():
        return [e async for e in query_service.astream_answer_question("r", "q")]

    events = asyncio.run(collect())
    replace = [e for e in events if e["type"] == "replace"]
    assert replace and replace[0]["text"] == "It is in [libs/a/state.py:1177-1236]."
    assert events[-1]["type"] == "done"


def _stream_events(monkeypatch, answer):
    chunk = _chunk("libs/a/state.py", 1177, 1236)
    chunk.reranker_score = 0.5
    monkeypatch.setattr(query_service, "retrieve", lambda *a, **k: [chunk])
    monkeypatch.setattr(query_service, "_get_repo_map", lambda r: None)
    monkeypatch.setattr(query_service, "_ensure_ready", lambda r: None)
    monkeypatch.setattr(chunk_store, "load_records", lambda r: [])
    monkeypatch.setattr(groq_client, "_has_sufficient_context", lambda *a: True)
    monkeypatch.setattr(groq_client, "get_pool", lambda: _Pool([_tok(answer), _tok("", "stop")]))

    async def collect():
        return [e async for e in query_service.astream_answer_question("r", "q")]

    return asyncio.run(collect())


def test_meta_update_hides_the_badge_on_not_in_sources_answers(monkeypatch):
    events = _stream_events(monkeypatch, "The provided sources do not include X.")
    updates = [e for e in events if e["type"] == "meta_update"]
    assert updates == [{"type": "meta_update", "confidence": None, "confidence_label": None}]
    assert events[-1]["type"] == "done"


def test_no_meta_update_for_a_normal_answer(monkeypatch):
    events = _stream_events(monkeypatch, "It compiles the graph.")
    assert not [e for e in events if e["type"] == "meta_update"]


def test_symbol_style_citations_become_file_citations():
    """Run 7: window chunks are named StateGraph.compile:1177-1236, and the model
    cited that name ([StateGraph.compile:1177-1236]) instead of the file."""
    out = fix_citations("Returns a CompiledStateGraph [StateGraph.compile:1177-1236].", SOURCES)
    assert out == "Returns a CompiledStateGraph [libs/a/state.py:1177-1236]."
    assert fix_citations("see [libs/a/state.py:1177-1236]", SOURCES) == "see [libs/a/state.py:1177-1236]"


def test_bracketed_source_markers_are_converted():
    assert fix_citations("Shown here 【Source 2】.", SOURCES) == "Shown here [libs/b/_loop.py:1198-1345]."


def test_eval_citation_forms_become_links():
    """Eval 2026-10-28: 5 of 22 RAG answers kept citations the UI can't link."""
    S = [[("libs/a/state.py", 1177, 1236)], [("libs/b/_retry.py", 1, 29)], [("libs/c/types.py", 427, 446)]]
    assert fix_citations("defaults 【3:427-446】.", S) == "defaults [libs/c/types.py:427-446]."
    assert fix_citations("not retried 【2:1-22】", S) == "not retried [libs/b/_retry.py:1-22]"
    assert fix_citations("see 【1:~1200-1210】", S) == "see [libs/a/state.py:1200-1210]"
    assert fix_citations("x 【[libs/c/types.py:430-440]】 y", S) == "x [libs/c/types.py:430-440] y"
    assert fix_citations("x 【libs/c/types.py:430-440】", S) == "x [libs/c/types.py:430-440]"
    assert fix_citations("x [source 1: libs/a/state.py:1177-1236]", S) == "x [libs/a/state.py:1177-1236]"
    assert fix_citations("x [[libs/c/types.py:427-446]†430-432].", S) == "x [libs/c/types.py:430-432]."


def test_streamed_rag_answer_flags_files_not_in_the_repo(monkeypatch):
    """Eval r13/a1: answers named files from memory (pregel.py) that the repo doesn't have."""
    from app.services import symbol_lookup
    monkeypatch.setattr(query_service, "retrieve", lambda *a, **k: [_chunk("libs/a/state.py", 1177, 1236)])
    monkeypatch.setattr(query_service, "_get_repo_map", lambda r: None)
    monkeypatch.setattr(query_service, "_ensure_ready", lambda r: None)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda r: [{"file_path": "libs/a/state.py"}])
    monkeypatch.setattr(groq_client, "_has_sufficient_context", lambda *a: True)
    monkeypatch.setattr(groq_client, "get_pool", lambda: _Pool([
        _tok("Loop in `libs/a/pregel.py`, built in libs/a/state.py."), _tok("", "stop")]))

    async def collect():
        return [e async for e in query_service.astream_answer_question("r", "q")]

    replace = [e for e in asyncio.run(collect()) if e["type"] == "replace"]
    assert replace and "`libs/a/pregel.py` (not found in this repo)" in replace[0]["text"]
    assert "libs/a/state.py." in replace[0]["text"]


def test_rag_prompt_forbids_filling_gaps_from_memory():
    assert "general knowledge" in context._SYSTEM_PROMPT


def test_more_eval_forms_including_invisible_characters():
    """Eval run 3: forms with zero-width spaces, narrow no-break spaces and no-break hyphens."""
    S = [[("libs/a/state.py", 1129, 1175)], [("libs/b/tool_node.py", 391, 399)], [("libs/c/types.py", 832, 882)],
         [("libs/d/tool_node.py", 630, 669)]]
    assert fix_citations("raise 【1:1175】", S) == "raise [libs/a/state.py:1175-1175]"
    assert fix_citations("default [\u200bsource\u202f4\u200b].", S) == "default [libs/d/tool_node.py:630-669]."
    assert fix_citations("x [source\u202f3:862\u2011864]", S) == "x [libs/c/types.py:862-864]"
    assert fix_citations("x 【[libs/c/types.py:832-882]:840-845】", S) == "x [libs/c/types.py:840-845]"
    assert fix_citations("x [[libs/c/types.py:832-882]:850\u2011860]", S) == "x [libs/c/types.py:850-860]"
    assert fix_citations("x [[libs/c/types.py:832-882]\u20114]", S) == "x [libs/c/types.py:832-882]"
    assert fix_citations("lone [source] marker", S) == "lone marker"
    assert fix_citations("see the [source code](http://x) here", S) == "see the [source code](http://x) here"


def test_citation_alone_in_inline_code_loses_its_backticks():
    assert fix_citations("see `[src/app.py:10-20]`.", SOURCES) == "see [src/app.py:10-20]."
    assert fix_citations("see `[src/app.py:10]`.", SOURCES) == "see [src/app.py:10]."
    assert fix_citations("- `run` `[a/b.py:1-2]` and `[a/c.py:3-4]`", SOURCES) == \
        "- `run` [a/b.py:1-2] and [a/c.py:3-4]"


@pytest.mark.parametrize("text", [
    "`src/app.py` and `run()`",
    "`see [src/app.py:10-20]`",
    "`a` [src/app.py:10-20] `b`",
    "```\n`[src/app.py:10-20]`\n```",
])
def test_other_code_keeps_its_backticks(text):
    assert fix_citations(text, SOURCES) == text


def test_lowercase_source_labels_become_citations():
    a, b = "[libs/a/state.py:1177-1236]", "[libs/b/_loop.py:1198-1345]"
    assert fix_citations("Built in source 1.", SOURCES) == f"Built in {a}."
    assert fix_citations("Saved (source 2), then (see source 1).", SOURCES) == f"Saved {b}, then (see {a})."
    assert fix_citations("Both in source 1/2.", SOURCES) == f"Both in {a} {b}."
    assert fix_citations("Both (Source 1/2).", SOURCES) == f"Both {a} {b}."


@pytest.mark.parametrize("text", [
    "in source 9",
    "in source 1/9",
    "in source 0",
    "resource 1, open-source 2, source 1.5",
    "the name `source 1` is code",
    "```\nsource 1\n```",
])
def test_lowercase_source_that_is_no_label_stays(text):
    assert fix_citations(text, SOURCES) == text


@pytest.mark.parametrize("text", [
    "use `x[1:2]` and `m[0:3]` here",
    "```python\ny = x[1:2]\nz = a[[1, 2]]\n# Source 1\n```",
])
def test_code_is_not_read_as_a_citation(text):
    assert fix_citations(text, SOURCES) == text


def test_bracketed_slash_source_becomes_both_citations():
    out = fix_citations("Both [source 1/2].", SOURCES)
    assert out == "Both [libs/a/state.py:1177-1236] [libs/b/_loop.py:1198-1345]."


def test_marker_right_after_a_code_block_is_converted():
    out = fix_citations("```\nx[1:2]\n```\n【2†source】", SOURCES)
    assert out == "```\nx[1:2]\n```\n[libs/b/_loop.py:1198-1345]"


@pytest.mark.parametrize("text", [
    "【`libs/a/state.py:1180-1190`】",
    "[source 1: `libs/a/state.py:1180-1190`]",
    "[`libs/a/state.py:1180-1190`]",
    "`libs/a/state.py:1180-1190`",
])
def test_backticked_location_becomes_a_citation(text):
    assert fix_citations(f"See {text}.", SOURCES) == "See [libs/a/state.py:1180-1190]."


@pytest.mark.parametrize("text", [
    "`x[1:2]` and `localhost:8000`",
    "```\n【`libs/a/state.py:1180-1190`】\n[source 1: `libs/a/state.py:1180-1190`]\n`libs/a/state.py:1180-1190`\n```",
])
def test_backticked_code_stays(text):
    assert fix_citations(text, SOURCES) == text


def test_triple_brackets():
    assert fix_citations("x [[[libs/a/state.py:1079-1090]]] y", SOURCES) == "x [libs/a/state.py:1079-1090] y"


def test_shortened_path_is_repaired_when_file_name_is_unique():
    from app.llm.citations import flag_unknown_files
    known = {"libs/lg/_internal/_config.py", "libs/lg/a/util.py", "libs/lg/b/util.py"}
    text = "See `libs/lg/_config.py` and [libs/lg/_config.py:12-30]."
    assert flag_unknown_files(text, known) == "See `libs/lg/_internal/_config.py` and [libs/lg/_internal/_config.py:12-30]."


def test_shortened_path_is_flagged_when_no_or_many_files_match():
    from app.llm.citations import flag_unknown_files
    known = {"libs/lg/a/util.py", "libs/lg/b/util.py", "libs/lg/x.py"}
    assert "(not found in this repo)" in flag_unknown_files("see libs/lg/missing.py", known)
    assert "(not found in this repo)" in flag_unknown_files("see libs/other/util.py", known)


# ─── Final text ────────────────────────────────────────────────────────────────

SHOWN = [[("src/a.py", 100, 150)], [("src/a.py", 300, 340)], [("src/b/util.py", 10, 20)], [("lib/util.py", 1, 5)],
         [("docs/x.rst", 1, 60)], [("docs/x.rst", 51, 110)]]


@pytest.mark.parametrize("cited, fitted", [
    ("[src/a.py:110-115]", "[src/a.py:110-115]"),        # inside
    ("[src/a.py:140-170]", "[src/a.py:140-150]"),        # sticks out
    ("[src/a.py:90-400]", "[src/a.py:100-150]"),         # the larger overlap
    ("[src/a.py:200-210]", "[src/a.py:100-150]"),        # nearest
    ("[src/a.py:290-295]", "[src/a.py:300-340]"),
    ("[a.py:900-910]", "[a.py:300-340]"),                # short name of one shown file
    ("[src/docs/x.rst:5-9]", "[docs/x.rst:5-9]"),        # a folder that does not exist
    ("[util.py:900-910]", "[util.py:900-910]"),          # fits two files
    ("[src/other.py:1-9]", "[src/other.py:1-9]"),        # not shown
    ("[docs/x.rst:40-80]", "[docs/x.rst:40-80]"),        # two chunks that overlap
    ("[src/a.py:105]", "[src/a.py:105-105]"),
    ("`src/a.py:200-210`", "`src/a.py:100-150`"),
])
def test_citations_are_fitted_to_the_shown_lines(cited, fitted):
    assert fit_citations(f"See {cited}.", SHOWN) == f"See {fitted}."


def test_citations_in_code_blocks_are_left_alone():
    text = "```\nsrc/a.py:200-210\n```\n[src/a.py:200-210]"
    assert fit_citations(text, SHOWN) == "```\nsrc/a.py:200-210\n```\n[src/a.py:100-150]"


def test_br_is_removed_outside_code():
    assert remove_br("| a | one<br>two <br/> three |") == "| a | one two three |"
    assert remove_br("one<BR />two") == "one\ntwo"
    assert remove_br("use `<br>` here<br>now") == "use `<br>` here\nnow"
    block = "```html\n<p>a<br>b</p>\n| a<br>b |\n```"
    assert remove_br(block + "\nx<br>y") == block + "\nx\ny"


# ── Overview: a citation inside the signature or docstring becomes the whole function ──

PART_CODE = ('def run(a,\n'
             '        b):\n'
             '    """Run it.\n'
             '\n'
             '    More text.\n'
             '    """\n'
             '    step()\n'
             '    return a')
PART = RetrievedChunk(id="p", file_path="src/run.py", start_line=10, end_line=17, language="python",
                      symbol="run", kind="function", code=PART_CODE, sources=["overview"], chunk_type="code")


@pytest.mark.parametrize("cited, widened", [
    ("src/run.py:10-11", "src/run.py:10-17"),     # signature
    ("src/run.py:12-15", "src/run.py:10-17"),     # docstring
    ("src/run.py:10-15", "src/run.py:10-17"),     # both
    ("src/run.py:16-16", "src/run.py:16-16"),     # body
    ("src/run.py:15-16", "src/run.py:15-16"),     # docstring end and body
    ("src/other.py:10-11", "src/other.py:10-11"),  # not a main part
])
def test_overview_citation_in_the_head_of_a_main_part(cited, widened):
    assert widen_part_citations(f"See [{cited}].", [PART]) == f"See [{widened}]."
