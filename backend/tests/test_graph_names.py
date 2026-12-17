"""Callee lookup must accept both "Class.method" and the bare name.

Chunks are named StateGraph.compile, but call edges store bare scope names
("compile") plus file paths; a qualified name narrows matches to the files
where the class is defined.
"""


import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db
from app.db import Base, CallEdge
from app.services import graph_service, symbol_lookup

STATE = "libs/langgraph/graph/state.py"
OTHER = "libs/other/thing.py"
RECORDS = [
    {"symbol": "StateGraph", "kind": "class", "file_path": STATE, "chunk_type": "code"},
    {"symbol": "StateGraph.compile", "kind": "function", "file_path": STATE, "chunk_type": "code"},
    {"symbol": "Thing.compile", "kind": "function", "file_path": OTHER, "chunk_type": "code"},
]


@pytest.fixture
def graph(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    edges = [
        (STATE, "compile", "validate", STATE),
        (OTHER, "compile", "unrelated_helper", OTHER),
        ("libs/langgraph/pregel/main.py", "invoke", "compile", STATE),
        ("libs/sdk/client.py", "foo", "compile", OTHER),
        (STATE, "validate", "check_schema", STATE),
    ]
    with Session() as s:
        for i, (cf, cs, ce, cef) in enumerate(edges):
            s.add(CallEdge(id=f"e{i}", repo_id="r", caller_file=cf, caller_sym=cs,
                           callee_sym=ce, callee_file=cef, line=1))
        s.commit()
    monkeypatch.setattr(graph_service, "SessionLocal", Session)
    monkeypatch.setattr(app.db, "SessionLocal", Session)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: RECORDS)
    return Session


def _syms(edges, key):
    return sorted(e[key] for e in edges)


def test_callees_accept_qualified_and_bare(graph):
    assert _syms(graph_service.callees("r", "StateGraph.compile"), "callee_sym") == ["validate"]
    assert _syms(graph_service.callees("r", "compile"), "callee_sym") == ["unrelated_helper", "validate"]
