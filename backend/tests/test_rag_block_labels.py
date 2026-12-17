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
