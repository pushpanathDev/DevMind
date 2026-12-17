"""Every meaningful line of code must be in some chunk.

Eval 2026-10-28: the chunker kept only definitions, so
- module constants were never indexed (TOOL_CALL_ERROR_TEMPLATE, DEFAULT_RECURSION_LIMIT);
- a big function with inner functions lost its own body (Pregel.stream, the run
  loop; create_react_agent's graph assembly);
- big decorated functions got doubled names (create_react_agent.create_react_agent.call_model).
"""

from pathlib import Path

import pytest

pytest.importorskip("tree_sitter_language_pack")

from app.ingestion import chunker  # noqa: E402
from app.ingestion.walker import SourceFile  # noqa: E402

FILLER = "\n".join(f"        step_{i} = run(step_{i})" for i in range(220))   # makes a function "big"

SOURCE = f'''\
import os
from typing import Any

TOOL_CALL_ERROR_TEMPLATE = "Error: {{error}}\\n Please fix your mistakes."
INVALID_TOOL_NAME_ERROR_TEMPLATE = (
    "Error: {{requested_tool}} is not a valid tool, try one of [{{available_tools}}]."
)


def small():
    return 1


@deprecated("use create_agent")
def create_react_agent(model, tools):
    def call_model(state):
        return model.invoke(state)

    def should_continue(state):
        return "tools"

    workflow = StateGraph(AgentState)
    workflow.add_node("agent", call_model)
    workflow.add_conditional_edges("agent", should_continue)
    if True:
{FILLER}
    return workflow.compile()
'''


def _chunks(tmp_path: Path, source: str = SOURCE):
    path = tmp_path / "tool_node.py"
    path.write_text(source, encoding="utf-8")
    return chunker.chunk_file(SourceFile(abs_path=path, rel_path="pkg/tool_node.py", language="python"), "r")


def test_module_constants_are_indexed(tmp_path):
    chunks = _chunks(tmp_path)
    text = "\n".join(c.code for c in chunks)
    assert "TOOL_CALL_ERROR_TEMPLATE = " in text
    assert "INVALID_TOOL_NAME_ERROR_TEMPLATE = (" in text
    constant = next(c for c in chunks if "TOOL_CALL_ERROR_TEMPLATE = " in c.code)
    assert constant.symbol.startswith("<module>")


def test_big_function_keeps_its_own_body(tmp_path):
    chunks = _chunks(tmp_path)
    body = [c for c in chunks if 'workflow.add_node("agent", call_model)' in c.code]
    assert body, "the graph-building lines of create_react_agent must be indexed"
    assert body[0].symbol.split(":")[0] == "create_react_agent"
    assert any("return workflow.compile()" in c.code for c in chunks)


def test_decorated_function_names_are_not_doubled(tmp_path):
    symbols = {c.symbol.split(":")[0] for c in _chunks(tmp_path)}
    assert "create_react_agent.call_model" in symbols
    assert not any("create_react_agent.create_react_agent" in s for s in symbols)


def test_import_only_lines_are_not_chunked(tmp_path):
    chunks = _chunks(tmp_path, "import os\nimport sys\n\n\ndef f():\n    return os, sys\n")
    assert [c.symbol for c in chunks] == ["f"]


def test_every_meaningful_line_is_covered(tmp_path):
    chunks = _chunks(tmp_path)
    covered = {n for c in chunks for n in range(c.start_line, c.end_line + 1)}
    for n, line in enumerate(SOURCE.splitlines(), start=1):
        s = line.strip()
        if s and not s.startswith(("import ", "from ", "#")):
            assert n in covered, f"line {n} not indexed: {line!r}"


def test_comments_in_a_body_stay_as_text(tmp_path):
    """Re-index check: comment-only lines in create_react_agent's body became
    "... [lines 992-994: nested code, indexed separately]" placeholders."""
    source = SOURCE.replace(
        "    return workflow.compile()",
        "    # Finally, we compile it!\n    # This compiles it into a LangChain Runnable.\n    return workflow.compile()",
    )
    chunks = _chunks(tmp_path, source)
    body = next(c for c in chunks if "return workflow.compile()" in c.code)
    assert "# Finally, we compile it!" in body.code
    assert "nested code" not in body.code
