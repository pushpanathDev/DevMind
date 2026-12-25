"""Agent mode in the answer stream and the API, with a fake agent and an in-memory database."""

import asyncio
import json
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db as db
from app.agent import graph
from app.api import routes
from app.auth import get_current_user
from app.config import get_settings
from app.domain import RetrievedChunk
from app.llm import groq_client
from app.main import app
from app.retrieval import chunk_store, query_rewriter
from app.schemas import QueryRequest
from app.services import conversation_service, graph_service, query_service

QUESTION = "Who calls clean in util?"
LINE = {"file": "src/util.py", "line": 22, "text": "def clean():"}
SCENE = {"files": [{"file": "src/util.py", "lines": [22]}], "pieces": []}
SEARCH = {"action": "search", "arguments": {"text": "clean"}, "seconds": 0.12, "preview": [LINE], "scene": SCENE,
          "result": "EXACT MATCHES: 20\nsrc/util.py:22  def clean():\n\nCLOSEST BY MEANING:\nsecret code"}
READ = {"action": "read_lines", "arguments": {"path": "src/util.py", "line_start": 20, "line_end": 40},
        "seconds": 0.01, "preview": [], "scene": {"files": [], "pieces": []},
        "result": "src/util.py:20-40\n20: def clean():\n21:     secret code"}


def _chunk(path):
    return RetrievedChunk(id=path, file_path=path, start_line=1, end_line=5, language="python", symbol="f",
                          kind="function", code="def f(): ...", score=0.9, chunk_type="code")


FIRST = _chunk("src/app.py")
ADDED = _chunk("src/util.py")


# ─── The answer stream ─────────────────────────────────────────────────────────

@pytest.fixture
def stream(monkeypatch):
    """stream.ask(run_agent, **options) -> events. stream.answers holds what the answer step got."""
    answers = []

    async def fake_answer(question, contexts, **options):
        answers.append({"contexts": list(contexts), "deep": options["is_deep"]})
        yield "text"

    monkeypatch.setattr(query_service, "retrieve", lambda *a, **k: [FIRST])
    monkeypatch.setattr(query_service, "_get_repo_map", lambda repo_id: None)
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: "demo")
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [])
    monkeypatch.setattr(groq_client, "astream_answer", fake_answer)
    monkeypatch.setattr(graph_service, "callers", lambda repo_id, name: [])

    def ask(run_agent, question=QUESTION, mode="agent", **options):
        monkeypatch.setattr(graph, "run_agent", run_agent)

        async def collect():
            events = []
            async for event in query_service.astream_answer_question("r", question, mode=mode, **options):
                events.append(event)
            return events

        return asyncio.run(collect())

    return SimpleNamespace(ask=ask, answers=answers)


def _types(events):
    types = []
    for event in events:
        types.append(event["type"])
    return types


def _two_steps(repo_id, question, initial, on_step):
    on_step(SEARCH)
    on_step(READ)
    return graph.AgentResult([ADDED, FIRST], [SEARCH, READ], "done")


def _not_called(*args):
    pytest.fail("the agent was called")


def _slot_is_free():
    free = query_service._agent_slot.acquire(blocking=False)
    if free:
        query_service._agent_slot.release()
    return free


def test_agent_events_come_before_meta_and_the_answer(stream):
    events = stream.ask(_two_steps)
    assert _types(events) == ["agent_step", "agent_step", "agent_done", "meta", "token", "done"]
    assert events[0] == {"type": "agent_step", "number": 1, "action": "search", "detail": "clean",
                         "found": "20 exact matches", "seconds": 0.12, "preview": [LINE], "scene": SCENE}
    assert events[1] == {"type": "agent_step", "number": 2, "action": "read_lines", "detail": "src/util.py:20-40",
                         "found": "src/util.py:20-40", "seconds": 0.01, "preview": [], "scene": {"files": [], "pieces": []}}
    assert (events[2]["stopped"], events[2]["steps"], events[2]["fallback"]) == ("done", 2, False)
    assert events[3]["contexts"][0]["file"] == "src/util.py"
    assert stream.answers == [{"contexts": [ADDED, FIRST], "deep": True}]
    assert "secret code" not in json.dumps(events[:3])
    assert _slot_is_free()


@pytest.mark.parametrize("action,result,found", [
    ("search", "EXACT MATCHES: 1\nsrc/a.py:2  x", "1 exact match"),
    ("find_symbol", "src/a.py:2-9  Box.size\ndef size():", "src/a.py:2-9"),
    ("callers_of", "src/a.py:7  run  size()", "src/a.py:7"),
    ("callees_of", "clean  src/util.py:20", "clean  src/util.py:20"),
    ("read_lines", "Not run: this call was already made. Choose a different one.", "Already checked"),
    ("callers_of", "size was not found in the index.", "size was not found in the index."),
])
def test_found_is_one_short_line(action, result, found):
    arguments = {"text": "n" * 300}
    if action == "read_lines":
        arguments = {"path": "n" * 300, "line_start": 1, "line_end": 2}
    step = {"action": action, "arguments": arguments, "result": result, "seconds": 0.1, "preview": [],
            "scene": SCENE}
    event = query_service._step_event(1, step)
    assert event["found"] == found
    assert event["detail"] == "n" * 120


def test_the_agent_gets_the_standalone_question(stream, monkeypatch):
    asked = []
    monkeypatch.setattr(query_rewriter, "standalone_question", lambda question, history: "Who calls clean?")

    def run_agent(repo_id, question, initial, on_step):
        asked.append((repo_id, question, list(initial)))
        return graph.AgentResult(initial, [], "done")

    stream.ask(run_agent, conversation_history=[{"role": "user", "content": "What is clean?"}])
    assert asked == [("r", "Who calls clean?", [FIRST])]


def test_plain_rag_events_are_unchanged(stream):
    events = stream.ask(_not_called, mode="rag")
    assert _types(events) == ["meta", "token", "done"]
    assert stream.answers == [{"contexts": [FIRST], "deep": False}]


def test_overview_questions_skip_the_agent(stream):
    events = stream.ask(_not_called, question="What is this project?")
    assert _types(events) == ["meta", "token", "done"]


def test_status_is_sent_while_the_agent_works(stream, monkeypatch):
    monkeypatch.setattr(query_service, "_KEEPALIVE_INTERVAL", 0.1)

    def slow(repo_id, question, initial, on_step):
        time.sleep(0.35)
        return _two_steps(repo_id, question, initial, on_step)

    types = _types(stream.ask(slow))
    assert types[0] == "status"
    assert types[-6:] == ["agent_step", "agent_step", "agent_done", "meta", "token", "done"]


def test_a_second_agent_question_gets_a_normal_answer(stream):
    assert query_service._agent_slot.acquire(blocking=False)
    try:
        events = stream.ask(_not_called)
        assert not _slot_is_free()      # still held by the first question
    finally:
        query_service._agent_slot.release()
    assert _types(events) == ["agent_done", "meta", "token", "done"]
    assert (events[0]["stopped"], events[0]["steps"], events[0]["fallback"]) == ("busy", 0, True)
    assert stream.answers == [{"contexts": [FIRST], "deep": False}]


def test_an_agent_error_gives_a_normal_answer_and_frees_the_slot(stream, caplog):
    def broken(repo_id, question, initial, on_step):
        on_step(SEARCH)
        raise ValueError("raw detail")

    events = stream.ask(broken)
    assert _types(events) == ["agent_step", "agent_done", "meta", "token", "done"]
    assert (events[1]["stopped"], events[1]["steps"], events[1]["fallback"]) == ("model_error", 1, True)
    assert stream.answers == [{"contexts": [FIRST], "deep": False}]
    assert "ValueError" in caplog.text and "raw detail" not in caplog.text
    assert _slot_is_free()


def test_fallback_is_true_when_the_agent_keeps_the_first_chunks(stream):
    def limited(repo_id, question, initial, on_step):
        on_step(SEARCH)
        return graph.AgentResult(initial, [SEARCH], "rate_limited")

    done = stream.ask(limited)[1]
    assert (done["stopped"], done["steps"], done["fallback"]) == ("rate_limited", 1, True)
    assert stream.answers == [{"contexts": [FIRST], "deep": False}]


def test_a_disconnect_stops_the_agent_and_frees_the_slot(stream, monkeypatch):
    client_left = threading.Event()
    made = []

    def long_run(repo_id, question, initial, on_step):
        on_step(SEARCH)
        client_left.wait(5)
        for step in (READ, SEARCH, READ):
            on_step(step)
            made.append(step)
        return graph.AgentResult(initial, made, "done")

    monkeypatch.setattr(graph, "run_agent", long_run)

    async def leave_after_the_first_step():
        events = query_service.astream_answer_question("r", QUESTION, mode="agent")
        first = await events.__anext__()
        await events.aclose()
        await asyncio.sleep(0.1)
        client_left.set()
        return first

    assert asyncio.run(leave_after_the_first_step())["type"] == "agent_step"
    assert made == []
    assert _slot_is_free()


# ─── The API ───────────────────────────────────────────────────────────────────

@pytest.fixture
def api(monkeypatch):
    """A client, one repo with conversations "rag" and "agent", and the calls the stream got."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    tables = []
    for model in (db.User, db.Repo, db.Conversation, db.ConversationMessage, db.UsageEvent):
        tables.append(model.__table__)
    db.Base.metadata.create_all(engine, tables=tables)
    session_local = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(routes, "SessionLocal", session_local)
    monkeypatch.setattr(conversation_service, "SessionLocal", session_local)

    user = db.User(id="u1", github_id="1", email="u1@example.com", name="u1")
    with session_local() as session:
        session.add(user)
        session.add(db.Repo(id="r1", user_id="u1", git_url="https://github.com/a/b", name="b", status="ready"))
        for mode in ("rag", "agent"):
            session.add(db.Conversation(id=mode, user_id="u1", repo_id="r1", mode=mode))
        session.commit()

    calls = []

    async def fake_stream(repo_id, question, final_k=None, conversation_history=None, mode="rag"):
        calls.append({"question": question, "history": conversation_history, "mode": mode})
        if mode == "agent":
            yield query_service._step_event(1, SEARCH)
            yield query_service._step_event(2, READ)
            yield {"type": "agent_done", "stopped": "done", "steps": 2, "seconds": 0.1, "fallback": False}
        yield {"type": "meta", "citations": [], "contexts": [], "confidence": None}
        yield {"type": "token", "text": f"answer {len(calls)}"}
        yield {"type": "done"}

    monkeypatch.setattr(query_service, "astream_answer_question", fake_stream)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    client = TestClient(app)

    def post(path, **body):
        """The events of one question."""
        response = client.post(f"/repos/r1/{path}", json=body)
        assert response.status_code == 200, response.text
        events = []
        for line in response.text.split("\n\n"):
            if line:
                events.append(json.loads(line.removeprefix("data: ")))
        return events

    def ask(conv_id, question=QUESTION, **body):
        return post(f"conversations/{conv_id}/query/stream", question=question, **body)

    def messages(conv_id):
        saved = []
        for m in conversation_service.get(conv_id).messages:
            saved.append((m.role, m.content))
        return saved

    def used(kind):
        with session_local() as session:
            return session.query(db.UsageEvent).filter_by(kind=kind).count()

    def use_as_other_user(kind):
        with session_local() as session:
            session.add(db.UsageEvent(user_id="u2", kind=kind))
            session.commit()

    return SimpleNamespace(client=client, post=post, ask=ask, messages=messages, used=used,
                           use_as_other_user=use_as_other_user, calls=calls)


def test_mode_null_uses_the_mode_of_the_conversation(api):
    api.ask("agent")
    api.ask("rag")
    api.ask("agent", mode="rag")
    api.ask("rag", mode="agent")
    api.post("query/stream", question=QUESTION)
    api.post("query/stream", question=QUESTION, mode="agent")
    modes = []
    for call in api.calls:
        modes.append(call["mode"])
    assert modes == ["agent", "rag", "rag", "agent", "rag", "agent"]
    assert (api.used("question"), api.used("agent")) == (6, 3)
    assert api.client.post("/repos/r1/query/stream", json={"question": "q", "mode": "x"}).status_code == 422


def test_agent_limit_per_user(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_agent_questions_per_user_per_day", 1)
    api.use_as_other_user("agent")
    assert api.ask("agent")[-1] == {"type": "done"}
    events = api.ask("agent")
    assert events == [{"type": "error", "content": "Daily agent limit reached (1). Normal mode still works."},
                      {"type": "done"}]
    assert (api.used("question"), api.used("agent")) == (1, 2)      # the refused question is not counted
    assert len(api.messages("agent")) == 2
    assert api.ask("agent", mode="rag")[0]["type"] == "meta"


def test_agent_limit_total(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_agent_questions_per_day_total", 1)
    api.use_as_other_user("agent")
    events = api.ask("agent")
    assert _types(events) == ["error", "done"]
    assert "daily limit for agent mode" in events[0]["content"] and "Normal mode still works" in events[0]["content"]
    assert (api.used("question"), api.used("agent")) == (0, 1)


def test_the_question_limit_also_stops_agent_questions(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_user_per_day", 0)
    assert "Daily question limit reached" in api.ask("agent")[0]["content"]
    assert (api.used("question"), api.used("agent")) == (0, 0)


def test_step_count_is_saved_with_the_answer(api):
    api.ask("agent")
    api.ask("rag")
    assert conversation_service.get("agent").messages[1].step_count == 2
    assert conversation_service.get("rag").messages[1].step_count == 0


def test_a_finished_answer_is_not_interrupted(api):
    api.ask("rag")
    assert conversation_service.get("rag").messages[1].interrupted is False


@pytest.mark.parametrize("failure", ["error", "rate_limit", "exception"])
def test_an_answer_that_fails_after_some_text_is_saved_as_interrupted(api, monkeypatch, failure):
    async def failing_stream(*args, **options):
        yield {"type": "token", "text": "half"}
        if failure == "exception":
            raise RuntimeError("boom")
        yield {"type": failure, "content": "failed"}
        yield {"type": "done"}

    monkeypatch.setattr(query_service, "astream_answer_question", failing_stream)
    sent = "error" if failure == "exception" else failure
    assert _types(api.ask("rag")) == ["token", sent, "done"]
    assert api.messages("rag") == [("user", QUESTION), ("assistant", "half")]
    assert conversation_service.get("rag").messages[1].interrupted is True


def test_an_answer_is_saved_as_interrupted_when_the_client_leaves(api, monkeypatch):
    async def slow_stream(*args, **options):
        yield {"type": "token", "text": "half"}
        await asyncio.sleep(60)
        yield {"type": "done"}

    monkeypatch.setattr(query_service, "astream_answer_question", slow_stream)
    user = app.dependency_overrides[get_current_user]()

    async def leave_after_the_first_token():
        response = await routes.stream_conversation_query("r1", "rag", QueryRequest(question=QUESTION), user)
        got_token = asyncio.Event()

        async def read():
            async for _ in response.body_iterator:
                got_token.set()

        reader = asyncio.create_task(read())
        await got_token.wait()
        reader.cancel()
        await asyncio.wait({reader})

    asyncio.run(leave_after_the_first_token())
    assert api.messages("rag") == [("user", QUESTION), ("assistant", "half")]
    assert conversation_service.get("rag").messages[1].interrupted is True


def test_a_retry_replaces_the_old_answer(api):
    api.ask("rag", "first")
    api.ask("rag")
    api.ask("rag", retry=True)
    assert api.messages("rag") == [("user", "first"), ("assistant", "answer 1"),
                                   ("user", QUESTION), ("assistant", "answer 3")]
    assert conversation_service.get("rag").message_count == 4
    assert api.calls[2]["history"] == [{"role": "user", "content": "first"},
                                       {"role": "assistant", "content": "answer 1"}]


def test_a_retry_without_a_saved_answer_keeps_one_question(api):
    conversation_service.add_message("rag", "user", QUESTION)
    api.ask("rag", retry=True)
    assert api.messages("rag") == [("user", QUESTION), ("assistant", "answer 1")]
    assert conversation_service.get("rag").message_count == 2
    assert api.calls[0]["history"] is None


def test_a_retry_with_another_question_is_saved_as_usual(api):
    api.ask("rag", "first", retry=True)
    api.ask("rag", "second", retry=True)
    assert api.messages("rag") == [("user", "first"), ("assistant", "answer 1"),
                                   ("user", "second"), ("assistant", "answer 2")]
    assert conversation_service.get("rag").message_count == 4


def test_a_refused_retry_keeps_the_old_answer(api, monkeypatch):
    api.ask("rag")
    monkeypatch.setattr(get_settings(), "max_questions_per_user_per_day", 1)
    assert api.ask("rag", retry=True)[0]["type"] == "error"
    assert api.messages("rag") == [("user", QUESTION), ("assistant", "answer 1")]


# ─── Startup ───────────────────────────────────────────────────────────────────

def test_the_app_starts_without_loading_the_agent():
    code = "import sys, app.main; print('app.agent.graph' in sys.modules, 'langgraph' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "False False", out.stderr[-500:]
