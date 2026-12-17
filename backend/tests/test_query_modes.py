"""Generic sub-queries ("project purpose description overview README features")
are only for short, general questions. Detailed or code-specific questions
must be searched with the question itself."""

import pytest

from app.retrieval import chunk_store, query_rewriter, question_kind
from app.services import query_service

BIG_QUESTION = (
    "Starting from the public API used to compile and invoke a graph, trace how execution moves "
    "through graph compilation, the runtime execution loop, node invocation, state updates, and "
    "checkpoint persistence. Identify the exact functions/classes responsible for each transition, "
    "and explain how the output of one stage becomes the input to the next."
)


@pytest.mark.parametrize("question", [
    BIG_QUESTION,
    "How does StateGraph.compile work?",
    "Explain what add_conditional_edges does with the path function",
    "Describe the structure of pregel/_loop.py",
    "What is the logic inside `_put_checkpoint`?",
])
def test_specific_questions_are_not_overview_or_deep(question):
    assert not question_kind.is_overview_question(question)
    assert not question_kind.is_deep_question(question)


@pytest.mark.parametrize("question", [
    "What is this project?",
    "Explain the architecture",
    "Give me an overview of the features",
])
def test_general_questions_are_still_overview(question):
    assert question_kind.is_overview_question(question)


def test_detailed_question_is_searched_with_itself(monkeypatch):
    seen = {}
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(query_service, "_multi_query_retrieve",
                        lambda *a, **k: seen.setdefault("multi", a[1]) and [])
    monkeypatch.setattr(query_service.hybrid, "retrieve",
                        lambda repo_id, q, final_k=None, **k: seen.setdefault("single", q) and [])
    monkeypatch.setattr(query_service, "stitch_context", lambda chunks, repo_id: chunks)
    monkeypatch.setattr(query_rewriter, "decompose", lambda q: [])
    monkeypatch.setattr(chunk_store, "load_records", lambda r: [])

    query_service.retrieve("repo", BIG_QUESTION)
    assert "multi" not in seen, f"generic sub-queries used: {seen.get('multi')}"
    assert seen["single"] == BIG_QUESTION


@pytest.mark.parametrize("question, repo_name, expected", [
    ("What does Flask do?", "flask", True),
    ("Explain Flask briefly", "flask", True),
    ("How does Flask work?", "flask", True),
    ("What does Flask do when a request fails?", "flask", False),
    ("How does the Flask request lifecycle work?", "flask", False),
    ("How does Flask structure its blueprints?", "flask", False),
    ("How does Flask handle routing?", "flask", False),
    ("What does url_for do?", "flask", False),
    ("What is requests-html used for?", "requests-html", True),
    ("What is requests html used for?", "requests-html", True),
    ("What does render do?", "requests-html", False),
    ("How does render work?", "requests-html", False),
    ("Explain LangGraph", "owner/langgraph", True),
    ("LangGraph architecture", "langgraph", True),
    ("How does LangGraph checkpointing work with `thread_id`?", "langgraph", False),
    ("What does this project do?", None, True),
    ("What does Flask do?", None, False),
])
def test_overview_detection_uses_repo_name(question, repo_name, expected):
    assert question_kind.is_overview_question(question, repo_name) is expected


def test_eval_set_overview_questions():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).parent.parent / "scripts" / "eval_set.json").read_text(encoding="utf-8"))
    found = {q["id"] for q in data["questions"] if question_kind.is_overview_question(q["question"], q["repo"])}
    assert found == {"f16", "r23", "h07"}
