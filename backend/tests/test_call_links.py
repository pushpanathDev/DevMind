"""Symbol lookup prefers a main-package member over an exact name in examples."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db
from app.db import Base, CallEdge
from app.services import graph_service, symbol_lookup

MAIN = "libs/langgraph/langgraph/pregel/main.py"
LOOP = "libs/langgraph/langgraph/pregel/_loop.py"
STORE = "libs/checkpoint/langgraph/store/base.py"


def _rec(symbol, path, start, end, code="def f(): ...", kind="function"):
    return {"id": f"{path}:{symbol}:{start}", "file_path": path, "start_line": start, "end_line": end,
            "language": "python", "symbol": symbol, "kind": kind, "code": code, "chunk_type": "code"}


RECORDS = [
    _rec("Pregel.stream", MAIN, 2708, 2726, code="@overload\n    def stream(self): ..."),
    _rec("Pregel.stream:2748-2807", MAIN, 2748, 2807, kind="block"),
    _rec("Pregel.stream:2960-3028", MAIN, 2960, 3028, kind="block"),
    _rec("PregelLoop._put_checkpoint", LOOP, 1237, 1384),
    _rec("PregelLoop.after_tick", LOOP, 740, 800),
    _rec("should_continue", "libs/cli/examples/graphs/agent.py", 30, 38),
    _rec("create_react_agent.should_continue", "libs/prebuilt/langgraph/prebuilt/chat_agent_executor.py", 831, 859),
]


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    edges = [
        (MAIN, "stream", "ensure_config", "libs/langgraph/langgraph/_internal/_config.py", 2770),
        (MAIN, "stream", "SyncPregelLoop", LOOP, 2990),            # in a later window of stream
        (MAIN, "stream", "get", STORE, 2995),                        # bare-name noise
        (MAIN, "stream", "len", None, 2996),                         # external
        (MAIN, "invoke", "stream", MAIN, 3981),
        (LOOP, "after_tick", "_put_checkpoint", LOOP, 766),
        (LOOP, "_first", "_put_checkpoint", LOOP, 1108),
        ("libs/langgraph/tests/test_loop.py", "test_put", "_put_checkpoint", LOOP, 10),
        (LOOP, "_put_checkpoint", "create_checkpoint", "libs/langgraph/langgraph/pregel/_checkpoint.py", 1300),
    ]
    with Session() as s:
        for i, (cf, cs, ce, cef, line) in enumerate(edges):
            s.add(CallEdge(id=f"e{i}", repo_id="r", caller_file=cf, caller_sym=cs,
                           callee_sym=ce, callee_file=cef, line=line))
        s.commit()
    monkeypatch.setattr(graph_service, "SessionLocal", Session)
    monkeypatch.setattr(app.db, "SessionLocal", Session)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: RECORDS)
    return Session


def test_member_in_main_package_beats_exact_name_in_examples(db):
    matches = symbol_lookup.lookup("r", "should_continue", k=2)
    assert matches[0].chunk.symbol == "create_react_agent.should_continue"
