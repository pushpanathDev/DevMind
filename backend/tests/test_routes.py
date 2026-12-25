"""The endpoints the frontend uses must exist, and the login redirect keeps the token in the fragment."""

from datetime import datetime
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

import app.db as db
from app.api.routes import router
from app.auth import get_current_user
from app.config import get_settings
from app.main import _cleanup_stale_indexing, app
from app.retrieval import chunk_store

USED_BY_FRONTEND = {
    ("GET", "/auth/github"), ("GET", "/auth/me"), ("POST", "/repos"), ("GET", "/repos"),
    ("GET", "/repos/{repo_id}"), ("DELETE", "/repos/{repo_id}"), ("POST", "/repos/{repo_id}/reindex"),
    ("GET", "/repos/{repo_id}/stream"), ("GET", "/repos/{repo_id}/files"), ("POST", "/repos/{repo_id}/query/stream"),
    ("POST", "/repos/{repo_id}/conversations"),
    ("GET", "/repos/{repo_id}/conversations"), ("GET", "/repos/{repo_id}/conversations/{conv_id}"),
    ("PATCH", "/repos/{repo_id}/conversations/{conv_id}/title"),
    ("DELETE", "/repos/{repo_id}/conversations/{conv_id}"),
    ("POST", "/repos/{repo_id}/conversations/{conv_id}/query/stream"),
}


def _routes():
    return {(m, r.path) for r in router.routes for m in getattr(r, "methods", set())}


def test_frontend_endpoints_still_exist():
    assert USED_BY_FRONTEND <= _routes()


@pytest.fixture
def login(monkeypatch):
    """A browser without a session, and the codes that were sent to GitHub."""
    import app.api.routes as routes

    codes = []

    def exchange(code):
        codes.append(code)
        return "gh"

    monkeypatch.setattr(get_settings(), "github_callback_url", "http://testserver/auth/callback")
    monkeypatch.setattr(get_settings(), "frontend_url", "http://front/")
    monkeypatch.setattr(routes, "exchange_github_code", exchange)
    monkeypatch.setattr(routes, "get_github_user", lambda gh: {})
    monkeypatch.setattr(routes, "create_or_update_user", lambda profile: type("U", (), {"id": "u1"})())
    monkeypatch.setattr(routes, "create_jwt", lambda user_id: "jwt123")
    return TestClient(app, follow_redirects=False), codes


def _start_login(browser):
    """Open /auth/github; return the state in the GitHub link."""
    response = browser.get("/auth/github")
    return parse_qs(urlparse(response.headers["location"]).query)["state"][0]


def test_login_with_the_right_state_puts_the_token_in_the_fragment(login):
    browser, codes = login
    state = _start_login(browser)
    assert browser.cookies["oauth_state"] == state
    response = browser.get("/auth/callback", params={"code": "c1", "state": state})
    assert response.headers["location"] == "http://front/auth/callback#token=jwt123"
    assert codes == ["c1"]
    assert "oauth_state" not in browser.cookies


@pytest.mark.parametrize("params", [
    {"code": "c1", "state": "wrong"}, {"code": "c1", "state": "é"}, {"code": "c1"},
    {"state": "right"}, {"error": "access_denied", "state": "right"},
])
def test_login_with_a_bad_state_or_no_code_never_calls_github(login, params):
    browser, codes = login
    state = _start_login(browser)
    if params.get("state") == "right":
        params = dict(params, state=state)
    response = browser.get("/auth/callback", params=params)
    assert response.headers["location"] == "http://front/login?error=auth_failed"
    assert codes == []
    assert "oauth_state" not in browser.cookies


def test_a_prepared_callback_link_does_not_log_in_a_browser_without_the_cookie(login):
    browser, codes = login
    response = browser.get("/auth/callback", params={"code": "c1", "state": "s1"})
    assert response.headers["location"] == "http://front/login?error=auth_failed"
    assert codes == []


@pytest.mark.parametrize("scheme,secure", [("http", False), ("https", True)])
def test_the_state_cookie_attributes(login, monkeypatch, scheme, secure):
    browser, _ = login
    monkeypatch.setattr(get_settings(), "github_callback_url", scheme + "://testserver/auth/callback")
    cookie = browser.get("/auth/github").headers["set-cookie"].lower()
    for part in ("httponly", "samesite=lax", "path=/", "max-age=600"):
        assert part in cookie
    assert ("; secure" in cookie) == secure


# ─── Repos on the in-memory database ───────────────────────────────────────────

def _repo(session, repo_id, user_id="u1", status="ready", day=1):
    session.add(db.Repo(id=repo_id, user_id=user_id, git_url="https://github.com/a/b", name="b", status=status,
                        created_at=datetime(2026, 1, day)))


def _chunk(session, number, path, symbol, kind, language="python", repo_id="r1"):
    session.add(db.ChunkRow(repo_id=repo_id, id=str(number), file_path=path, start_line=number, end_line=number,
                            language=language, symbol=symbol, kind=kind, chunk_type="code", code="x",
                            embedding=[0.0] * db.EMBEDDING_DIM))


@pytest.fixture
def client(memory_db, monkeypatch):
    """Logged in as u1, who owns r1. r2 belongs to u2."""
    with db.SessionLocal() as session:
        for name in ("u1", "u2"):
            session.add(db.User(id=name, github_id=name, email=name + "@example.com", name=name))
        _repo(session, "r1")
        _repo(session, "r2", user_id="u2")
        session.commit()
        user = session.get(db.User, "u1")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    return TestClient(app)


@pytest.mark.parametrize("git_url,status,runs", [
    ("https://github.com/a/new", 202, 1), ("https://evil.example.com/a/new", 400, 0),
])
def test_only_a_valid_link_uses_up_an_indexing_run(client, monkeypatch, git_url, status, runs):
    from app.services import ingestion_service

    monkeypatch.setattr(ingestion_service, "run_ingestion", lambda repo_id: None)
    assert client.post("/repos", json={"git_url": git_url}).status_code == status
    with db.SessionLocal() as session:
        assert session.query(db.UsageEvent).filter_by(user_id="u1", kind="index").count() == runs


def test_files_endpoint(client):
    with db.SessionLocal() as session:
        _chunk(session, 1, "src/b.py", "<module>:1-5", "block")
        _chunk(session, 2, "src/b.py", "helper", "function")
        _chunk(session, 3, "src/b.py", "long_one:10-60", "block")
        _chunk(session, 4, "src/b.py", "long_one:50-90", "block")
        _chunk(session, 5, "src/b.py", "long_one.inner", "function")
        _chunk(session, 6, "src/b.py", "Box", "class")
        _chunk(session, 7, "src/b.py", "Box.put", "function")
        _chunk(session, 8, "src/b.py", "Box:100-120", "block")
        _chunk(session, 9, "src/b.py", "last", "function")
        _chunk(session, 10, "README.md", "Install", "section", language="markdown")
        _chunk(session, 11, "README.md", "Usage:11-90", "block", language="markdown")
        _chunk(session, 12, "a.txt", "L1-60", "block", language="text")
        _chunk(session, 13, "script.py", "L1-60", "block")
        _chunk(session, 14, "other.py", "secret", "function", repo_id="r2")
        session.commit()
    assert client.get("/repos/r1/files").json() == [
        {"path": "README.md", "symbols": [], "symbol_count": 0},
        {"path": "a.txt", "symbols": [], "symbol_count": 0},
        {"path": "script.py", "symbols": [], "symbol_count": 0},
        {"path": "src/b.py", "symbols": ["Box", "helper", "long_one"], "symbol_count": 4},
    ]
    assert "r1" not in chunk_store._records


def test_files_endpoint_checks_login_and_owner(client):
    assert client.get("/repos/r2/files").status_code == 403
    assert client.get("/repos/nope/files").status_code == 404
    app.dependency_overrides.pop(get_current_user)
    assert client.get("/repos/r1/files").status_code == 401


def _record(symbol, path):
    return {"id": f"{path}:{symbol}", "file_path": path, "start_line": 1, "end_line": 20, "language": "python",
            "symbol": symbol, "kind": "function", "code": f"def {symbol}(): ...", "chunk_type": "code"}


def _fake_graph(monkeypatch, records, calls):
    from app.services import graph_service, symbol_lookup

    graph_service._main_parts.clear()
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: calls)


def test_main_parts_endpoint_lists_the_main_functions_best_first(client, monkeypatch):
    records = [_record("run", "app/run.py"), _record("load", "app/load.py"), _record("clean", "app/clean.py")]
    # load is called by run and calls clean, so it scores 3 * 2 against 1 * 4 for run; clean calls nothing.
    calls = [("app/run.py", "run", "app/load.py", "load", 1), ("app/load.py", "load", "app/clean.py", "clean", 2)]
    _fake_graph(monkeypatch, records, calls)
    assert client.get("/repos/r1/main-parts").json() == [
        {"file": "app/load.py", "symbol": "load"}, {"file": "app/run.py", "symbol": "run"},
    ]


def test_main_parts_endpoint_is_empty_without_call_edges(client, monkeypatch):
    _fake_graph(monkeypatch, [_record("run", "app/run.py")], [])
    response = client.get("/repos/r1/main-parts")
    assert response.status_code == 200 and response.json() == []


def test_main_parts_endpoint_checks_login_and_owner(client, monkeypatch):
    _fake_graph(monkeypatch, [], [])
    assert client.get("/repos/r2/main-parts").status_code == 403
    assert client.get("/repos/nope/main-parts").status_code == 404
    app.dependency_overrides.pop(get_current_user)
    assert client.get("/repos/r1/main-parts").status_code == 401


def test_main_parts_are_kept_per_repo_until_it_is_reindexed_or_deleted(client, monkeypatch):
    from app.services import graph_service, ingestion_service, symbol_lookup

    records = [_record("run", "app/run.py"), _record("load", "app/load.py")]
    calls = [("app/run.py", "run", "app/load.py", "load", 1)]
    _fake_graph(monkeypatch, records, calls)
    assert client.get("/repos/r1/main-parts").json() == [{"file": "app/run.py", "symbol": "run"}]

    # Changed data is not seen while the result is kept.
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: [])
    assert client.get("/repos/r1/main-parts").json() == [{"file": "app/run.py", "symbol": "run"}]
    assert "r1" in graph_service._main_parts

    graph_service.forget_main_parts("r1")      # what a finished re-index does
    assert client.get("/repos/r1/main-parts").json() == []

    graph_service._main_parts["r1"] = [{"file": "x.py", "symbol": "x"}]
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: [])
    assert ingestion_service.delete_repo("r1")
    assert "r1" not in graph_service._main_parts


def test_film_endpoint_returns_what_is_known_so_far(client, monkeypatch):
    from app.services import film_service

    monkeypatch.setattr(film_service, "_films", {})
    assert client.get("/repos/r1/film").json() == {}
    film_service._films["r1"] = {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}
    assert client.get("/repos/r1/film").json() == {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}


def test_film_endpoint_checks_login_and_owner(client, monkeypatch):
    from app.services import film_service

    monkeypatch.setattr(film_service, "_films", {"r2": {"files": []}})
    assert client.get("/repos/r2/film").status_code == 403
    assert client.get("/repos/nope/film").status_code == 404
    app.dependency_overrides.pop(get_current_user)
    assert client.get("/repos/r1/film").status_code == 401


def test_last_chat_title(client):
    with db.SessionLocal() as session:
        _repo(session, "r3", day=2)
        _repo(session, "r4", day=3)
        for repo_id, user_id, title, day in (
            ("r1", "u1", "newest", 5), ("r1", "u1", "older", 4), ("r1", "u2", "other user", 6), ("r3", "u1", "third", 1),
        ):
            session.add(db.Conversation(repo_id=repo_id, user_id=user_id, title=title,
                                        updated_at=datetime(2026, 2, day)))
        session.commit()
    titles = []
    for repo in client.get("/repos").json():
        titles.append((repo["id"], repo["last_chat_title"]))
    assert titles == [("r4", None), ("r3", "third"), ("r1", "newest")]


@pytest.mark.parametrize("status", ["pending", "indexing"])
def test_startup_keeps_a_repo_that_still_has_chunks(client, status):
    with db.SessionLocal() as session:
        _repo(session, "old", status=status)
        _repo(session, "new", status=status)
        _chunk(session, 1, "a.py", "f", "function", repo_id="old")
        session.commit()
    _cleanup_stale_indexing()
    with db.SessionLocal() as session:
        old, new = session.get(db.Repo, "old"), session.get(db.Repo, "new")
    assert old.status == "ready"
    assert old.error == ("Re-indexing failed, so the previous index is still in use. "
                         "Reason: Indexing was interrupted by a server restart.")
    assert new.status == "failed"
    assert new.error.startswith("Indexing was interrupted by a server restart.")


def test_city_endpoint_gives_the_film_or_the_chunks(client, monkeypatch):
    from app.services import film_service

    monkeypatch.setattr(film_service, "_films", {})
    monkeypatch.setattr(film_service, "_cities", {})
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [])
    assert client.get("/repos/r1/city").json() == {"files": []}
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [
        {"file_path": "a.py", "start_line": 1, "end_line": 2, "code": "def f():\n    pass"}])
    assert client.get("/repos/r1/city").json() == {"files": [{"p": "a.py", "n": 2, "L": [[0, 8], [4, 4]]}]}
    film_service._films["r1"] = {"files": [{"p": "b.py", "n": 1, "L": [[0, 5]]}]}
    assert client.get("/repos/r1/city").json() == {"files": [{"p": "b.py", "n": 1, "L": [[0, 5]]}]}


def test_city_endpoint_checks_login_and_owner(client, monkeypatch):
    from app.services import film_service

    monkeypatch.setattr(film_service, "_films", {"r2": {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}})
    assert client.get("/repos/r2/city").status_code == 403
    assert client.get("/repos/nope/city").status_code == 404
    app.dependency_overrides.pop(get_current_user)
    assert client.get("/repos/r1/city").status_code == 401
