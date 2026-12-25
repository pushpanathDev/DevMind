"""The stitcher's callee lookup must skip @overload stubs."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db
from app.db import Base, CallEdge
from app.domain import RetrievedChunk
from app.retrieval import stitcher
from app.services import graph_service, symbol_lookup

LOOP = "libs/langgraph/langgraph/pregel/_loop.py"
EXEC = "libs/langgraph/langgraph/pregel/_executor.py"
MAIN = "libs/langgraph/langgraph/pregel/main.py"


def _rec(symbol, path, start, end, code="def f(): ...", kind="function"):
    return {"id": f"{path}:{symbol}:{start}", "file_path": path, "start_line": start, "end_line": end,
            "language": "python", "symbol": symbol, "kind": kind, "code": code, "chunk_type": "code"}


RECORDS = [
    _rec("SyncPregelLoop.__enter__", LOOP, 1811, 1896, "def __enter__(self):\n    self._first()"),
    _rec("PregelLoop._first:921-980", LOOP, 921, 980, "def _first(self, *, input_keys):", kind="block"),
    _rec("PregelLoop._first:981-1120", LOOP, 981, 1120, "    self._put_checkpoint({'source': 'input'})", kind="block"),
    _rec("PregelLoop._put_checkpoint", LOOP, 1237, 1384, "def _put_checkpoint(self, metadata):\n    self.checkpointer.put(...)"),
    _rec("BackgroundExecutor", EXEC, 10, 60, "class BackgroundExecutor(AbstractContextManager):", kind="class"),
    _rec("Pregel.stream", MAIN, 2708, 2726, "@overload\n    def stream(self): ..."),
    _rec("Pregel.stream:2748-2807", MAIN, 2748, 2807, "    def stream(self, input):", kind="block"),
]


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    edges = [
        (LOOP, "__enter__", "_first", LOOP, 1850),
        (LOOP, "__enter__", "BackgroundExecutor", EXEC, 1860),
        (LOOP, "_first", "_put_checkpoint", LOOP, 1108),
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


def test_callee_lookup_skips_overload_stubs(db):
    assert stitcher._fetch_callee_chunk("stream", MAIN, "r").symbol == "Pregel.stream:2748-2807"


def test_cross_file_callees_come_in_a_fixed_order(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as session:
        for number, (callee, line) in enumerate([("late", 9), ("b", 5), ("a", 5), ("early", 2)]):
            session.add(CallEdge(id=f"e{number}", repo_id="r", caller_file="main.py", caller_sym="run",
                                 callee_sym=callee, callee_file=f"{callee}.py", line=line))
        session.commit()
    monkeypatch.setattr(app.db, "SessionLocal", Session)
    chunk = RetrievedChunk(id="c", file_path="main.py", start_line=1, end_line=9, language="python",
                           symbol="run", kind="function", code="")
    assert stitcher._collect_cross_file_callees([chunk], "r") == [
        ("early", "early.py"), ("a", "a.py"), ("b", "b.py"), ("late", "late.py")]
