"""RAG evidence blocks are labelled with their [file:start-end] citation, so the
model cites files directly instead of "Context N"."""

from app.config import get_settings
from app.domain import RetrievedChunk
from app.llm import context
from app.llm.citations import fix_citations


def _chunk():
    return RetrievedChunk(id="1", file_path="libs/lg/pregel/_loop.py", start_line=1198, end_line=1345,
                          language="python", symbol="PregelLoop._put_checkpoint", kind="function",
                          code="def _put_checkpoint(self): ...", score=1.0, chunk_type="code")


def test_block_header_is_the_citation():
    block = context.build_context_block([_chunk()])
    first_line = block.splitlines()[0]
    assert "[libs/lg/pregel/_loop.py:1198-1345]" in first_line
    assert "CONTEXT" not in block


def test_prompt_forbids_numbered_citations():
    messages, _ = context._build_messages("q", [_chunk()], False, get_settings())
    assert "Never cite" in messages[0]["content"]


def test_source_n_is_also_converted():
    sources = context.context_sources([_chunk()])
    assert fix_citations("Saved in Source 1.", sources) == "Saved in [libs/lg/pregel/_loop.py:1198-1345]."


def test_prompt_rules_for_line_numbers_and_omitted_lines():
    system = context._build_messages("q", [_chunk()], False, get_settings())[0][0]["content"]
    assert "the smallest range of lines that proves the claim" in system
    assert "Write line numbers only inside a citation" in system
    assert "copy the numbers of the exact lines" in system and "never count lines" in system
    assert "leave them out of code blocks" in system
    assert "Never write HTML tags" in system
    assert "If a step is not in the sources, say so" in system
    assert "say that this part was not shown" in system
    assert "unused, missing or not handled because of an omitted part" in system


def test_overview_prompt_asks_for_a_short_answer_from_the_sources_only():
    messages, _ = context._build_messages("q", [_chunk()], True, get_settings())
    system, user = messages[0]["content"], messages[-1]["content"]
    assert "never general knowledge" in system
    assert "Leave out a feature, reason or example that no block states" in system
    assert "End every bullet with a [file:start-end] citation" in system
    assert "never HTML tags" in system
    for text in (system, user):
        assert "at most about 400 words" in text
        assert "comprehensive" not in text.lower()
