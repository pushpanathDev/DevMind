"""Generic sub-queries ("project purpose description overview README features")
are only for short, general questions. Detailed or code-specific questions
must be searched with the question itself."""

import asyncio
import json
from pathlib import Path

import pytest

from app.domain import RetrievedChunk
from app.retrieval import chunk_store, pinning, query_rewriter, question_kind
from app.services import graph_service, query_service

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
    data = json.loads((Path(__file__).parent.parent / "scripts" / "eval_set.json").read_text(encoding="utf-8"))
    found = {q["id"] for q in data["questions"] if question_kind.is_overview_question(q["question"], q["repo"])}
    assert found == {"f16", "r23", "h07"}


# ─── Callers in quick mode ─────────────────────────────────────────────────────

@pytest.mark.parametrize("question, name", [
    ("What calls super_len, and what does each caller do with the result?", "super_len"),
    ("Who calls render?", "render"),
    ("Which functions call `prepare_body()`?", "prepare_body"),
    ("Who uses Session.send in the adapters?", "Session.send"),
    ("Where is load called?", "load"),
    ("Where is the Session class used?", "Session"),
    ("List the callers of the load function.", "load"),
    ("What does send call?", ""),
    ("What calls get made to the server?", ""),
    ("What is Session used for?", ""),
    ("Where is the timeout used?", ""),
    ("Who uses this library?", ""),
    ("Which code calls it?", ""),
])
def test_called_name(question, name):
    assert pinning.called_name(question) == name


def test_focus_names_are_the_names_as_written_in_code():
    assert pinning.focus_names("Where is Session.send called, and does `retry_count` matter?") == ["send", "retry_count"]
    assert pinning.focus_names("Who calls render?") == ["render"]
    assert pinning.focus_names("How are errors handled?") == []


def _function(i, path, start, end, calls, chunk_type="code"):
    """A stored function that calls clean on the given lines."""
    lines = []
    for n in range(start, end + 1):
        lines.append(f"    r{n} = clean({n})" if n in calls else f"    x{n} = {n}")
    return {"id": str(i), "file_path": path, "start_line": start, "end_line": end, "symbol": f"f{i}",
            "kind": "function", "language": "python", "chunk_type": chunk_type, "code": "\n".join(lines)}


def _edge(rec, line, edge_type="call"):
    return {"caller_file": rec["file_path"], "caller_sym": rec["symbol"], "callee_sym": "clean",
            "callee_file": "src/util.py", "line": line, "edge_type": edge_type}


@pytest.fixture
def ask(monkeypatch):
    """ask(question, contexts, records, edges) -> (chunks sent in meta, chunks and focus of the answer step)."""

    def start(question, contexts, records, edges):
        seen = {}

        async def fake_answer(question, contexts, **options):
            seen["contexts"] = list(contexts)
            seen["focus"] = options["focus"]
            yield "text"

        monkeypatch.setattr(query_service, "retrieve", lambda *a, **k: list(contexts))
        monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: "demo")
        monkeypatch.setattr(query_service, "_get_repo_map", lambda repo_id: None)
        monkeypatch.setattr(query_service.groq_client, "astream_answer", fake_answer)
        monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
        monkeypatch.setattr(graph_service, "callers", lambda repo_id, name: edges)

        async def collect():
            async for event in query_service.astream_answer_question("r", question):
                if event["type"] == "meta":
                    seen["meta"] = event["contexts"]

        asyncio.run(collect())
        return seen

    return start


def _places(chunks):
    places = []
    for c in chunks:
        places.append(f"{c.file_path}:{c.start_line}-{c.end_line}")
    return places


def test_calling_places_are_added_source_before_tests(ask):
    test = _function(1, "tests/test_a.py", 1, 40, [20], "test")
    helper = _function(2, "tests/helpers.py", 1, 40, [20])
    source = _function(3, "src/z.py", 101, 200, [150, 170, 190])
    shown = _function(4, "src/shown.py", 1, 40, [20])
    first = RetrievedChunk.from_record(shown, score=0.9, source="dense")
    edges = [_edge(test, 20), _edge(helper, 20), _edge(source, 190), _edge(source, 170), _edge(source, 150),
             _edge(shown, 20), _edge(source, 120, "ref"), dict(_edge(source, 5), caller_file="src/gone.py")]
    seen = ask("Who calls clean?", [first], [test, helper, source, shown], edges)
    # Line 170 is inside the piece around line 150, shown.py is there already.
    assert _places(seen["contexts"]) == [
        "src/shown.py:1-40", "src/z.py:140-175", "src/z.py:180-200", "tests/helpers.py:10-40", "tests/test_a.py:10-40"]
    assert seen["contexts"][0] == first
    assert seen["contexts"][1].sources == ["callgraph", "caller"]
    assert seen["contexts"][4].sources == ["callgraph"]
    assert "r150 = clean(150)" in seen["contexts"][1].code
    assert len(seen["meta"]) == 5 and seen["focus"] == ["clean"]


def test_at_most_eight_calling_places_are_added(ask):
    records = []
    edges = []
    for i in range(12):
        records.append(_function(i, f"src/m{i:02}.py", 1, 40, [20]))
        edges.append(_edge(records[i], 20))
    contexts = ask("What calls clean?", [], records, edges)["contexts"]
    assert len(contexts) == 8 and contexts[7].file_path == "src/m07.py"


def test_other_questions_keep_exactly_the_same_contexts(ask):
    """Every question of the eval sets, with a call graph that would add a place to any of them."""
    caller = _function(1, "src/a.py", 1, 40, [20])
    contexts = [RetrievedChunk.from_record(_function(2, "src/b.py", 1, 40, []), score=0.9, source="dense")]
    asked_for_callers = set()
    count = 0
    for name in ("eval_set", "flask_questions", "rag_questions", "multihop_questions", "multihop_fresh_questions"):
        path = Path(__file__).parent.parent / "scripts" / f"{name}.json"
        for q in json.loads(path.read_text(encoding="utf-8"))["questions"]:
            count += 1
            seen = ask(q["question"], contexts, [caller], [_edge(caller, 20)])
            if seen["contexts"] != contexts:
                asked_for_callers.add(q["id"])
    assert count > 90
    assert asked_for_callers == {"m02", "m07", "n06", "n12"}     # all four start with "What calls"
