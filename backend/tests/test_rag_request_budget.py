"""A RAG request must fit Groq's per-request limit (8,000 tokens incl. max_tokens).

Eval run 2 (r13): full function bodies filled the 16,000-char deep-mode context;
with the 12,000-char repo map and 3,072 reserved answer tokens, Groq returned 413.
"""

from app.config import get_settings
from app.domain import RetrievedChunk
from app.llm import context

BODY = "\n".join(f"    value_{i} = compute_something(argument_{i}, other_{i})" for i in range(120))


def _chunks(n=13):
    return [RetrievedChunk(id=str(i), file_path=f"libs/pkg/m{i}.py", start_line=1, end_line=120,
                           language="python", symbol=f"f{i}", kind="function",
                           code=f"def f{i}():\n{BODY}", score=1.0, chunk_type="code") for i in range(n)]


def _request_tokens(messages, max_tokens):
    chars = sum(len(m["content"]) for m in messages)
    return chars / context._CHARS_PER_TOKEN + max_tokens


def test_deep_question_with_repo_map_and_history_fits():
    history = [{"role": "user", "content": "q" * 300}, {"role": "assistant", "content": "a" * 6000}] * 3
    messages, max_tokens = context._build_messages(
        "How does it work internally?", _chunks(), False, get_settings(),
        conversation_history=history, deep_mode=True, repo_map="m" * 12_000,
    )
    assert _request_tokens(messages, max_tokens) <= context._REQUEST_TOKEN_LIMIT
    assert "f0()" in messages[-1]["content"], "the best chunk must still be in the prompt"


def test_repo_map_only_for_overview_questions():
    plain, _ = context._build_messages("q", _chunks(2), False, get_settings(), repo_map="REPO_MAP_TEXT")
    overview, _ = context._build_messages("q", _chunks(2), True, get_settings(), repo_map="REPO_MAP_TEXT")
    assert "REPO_MAP_TEXT" not in plain[0]["content"]
    assert "REPO_MAP_TEXT" in overview[0]["content"]
