"""Chat follow-ups are searched as standalone questions.

Eval 2026-10-28: turn 2 "Which prebuilt agent uses it, and how does that agent
decide to stop calling tools?" was searched with the raw text, found tests and
the README, and the answer was wrong.
"""

import asyncio

from app.domain import RetrievedChunk
from app.llm import groq_client
from app.retrieval import chunk_store, query_rewriter
from app.services import query_service

HISTORY = [
    {"role": "user", "content": "What does tools_condition return, and when?"},
    {"role": "assistant", "content": "tools_condition returns 'tools' when the last AIMessage has tool_calls..."},
]
FOLLOW_UP = "Which prebuilt agent uses it, and how does that agent decide to stop calling tools?"


class _Chat:
    def __init__(self, reply=None, error=None):
        self.prompts = []
        self.reply = reply
        self.error = error

    def __call__(self, messages, max_tokens, **kw):
        self.prompts.append(messages)
        if self.error:
            raise self.error
        return self.reply


def test_follow_up_is_rewritten_with_the_history(monkeypatch):
    chat = _Chat(reply="Which prebuilt agent uses tools_condition, and how does it stop calling tools?")
    monkeypatch.setattr(groq_client, "helper_chat", chat)
    out = query_rewriter.standalone_question(FOLLOW_UP, HISTORY)
    assert "tools_condition" in out
    assert "tools_condition" in chat.prompts[0][-1]["content"], "the history must be in the prompt"


def test_failure_falls_back_to_previous_question_plus_follow_up(monkeypatch):
    monkeypatch.setattr(groq_client, "helper_chat", _Chat(error=RuntimeError("down")))
    out = query_rewriter.standalone_question(FOLLOW_UP, HISTORY)
    assert out.startswith("What does tools_condition return") and FOLLOW_UP in out


def test_no_history_means_no_rewrite(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no LLM call expected")
    monkeypatch.setattr(groq_client, "helper_chat", boom)
    assert query_rewriter.standalone_question("What is X?", None) == "What is X?"


def test_streamed_rag_searches_with_the_standalone_question(monkeypatch):
    searched = []
    chunk = RetrievedChunk(id="1", file_path="a.py", start_line=1, end_line=2, language="python",
                           symbol="s", kind="function", code="def s(): ...", score=1.0, chunk_type="code")
    monkeypatch.setattr(query_service, "retrieve", lambda repo_id, q, *a, **k: searched.append(q) or [chunk])
    monkeypatch.setattr(query_rewriter, "standalone_question", lambda q, h: "STANDALONE " + q)
    monkeypatch.setattr(query_service, "_get_repo_map", lambda r: None)
    monkeypatch.setattr(query_service, "_ensure_ready", lambda r: None)
    monkeypatch.setattr(chunk_store, "load_records", lambda r: [])
    monkeypatch.setattr(groq_client, "_has_sufficient_context", lambda *a: False)   # skip the LLM

    async def collect():
        return [e async for e in query_service.astream_answer_question(
            "r", FOLLOW_UP, conversation_history=HISTORY)]

    asyncio.run(collect())
    assert searched == ["STANDALONE " + FOLLOW_UP]


def test_gate_ignores_confidence_but_needs_a_code_chunk():
    code = RetrievedChunk(id="a", file_path="a.py", start_line=1, end_line=2, language="python",
                          symbol="a", kind="function", code="def a(): ...", score=-7.0, chunk_type="code")
    doc = RetrievedChunk(id="d", file_path="README.md", start_line=1, end_line=2, language="markdown",
                         symbol="", kind="doc", code="text", score=1.0, chunk_type="doc")
    assert groq_client._has_sufficient_context("How does render work?", [code])
    assert not groq_client._has_sufficient_context("How does render work?", [doc])
    assert not groq_client._has_sufficient_context("How does render work?", [])
    assert groq_client._has_sufficient_context("What does it do?", [doc], True)
    assert not groq_client._has_sufficient_context("What does it do?", [], True)
