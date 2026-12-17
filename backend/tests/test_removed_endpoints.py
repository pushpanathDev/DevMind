"""Unused parts removed on 2026-10-28: endpoints the frontend never called,
RAGAS evaluation, and feedback re-ranking that never ran (no caller passed a
session id). The endpoints the frontend uses must still exist."""

import importlib

import pytest

from app.api.routes import router

REMOVED = {
    ("POST", "/repos/{repo_id}/query"),
    ("POST", "/repos/{repo_id}/query/diagnostic"),
    ("POST", "/repos/{repo_id}/agent/query"),
    ("POST", "/repos/{repo_id}/evaluate"),
    ("GET", "/repos/{repo_id}/symbol"),
    ("GET", "/repos/{repo_id}/graph/callers"),
    ("GET", "/repos/{repo_id}/graph/callees"),
    ("GET", "/repos/{repo_id}/graph/neighbours"),
    ("GET", "/repos/{repo_id}/graph/trace"),
    ("GET", "/repos/{repo_id}/graph/impact"),
    ("GET", "/repos/{repo_id}/graph/stats"),
    ("POST", "/repos/{repo_id}/review"), ("POST", "/repos/{repo_id}/commit-message"),
    ("GET", "/repos/{repo_id}/test-gaps"), ("POST", "/query/multi"), ("GET", "/repos/{repo_id}/import-graph"),
    ("GET", "/repos/{repo_id}/dependencies"), ("GET", "/analytics"), ("GET", "/repos/{repo_id}/analytics"),
    ("POST", "/repos/{repo_id}/feedback"), ("GET", "/repos/{repo_id}/alerts"),
    ("POST", "/repos/{repo_id}/agent/stream"),
    ("POST", "/repos/{repo_id}/conversations/{conv_id}/agent/stream"),
}
USED_BY_FRONTEND = {
    ("GET", "/auth/github"), ("GET", "/auth/me"), ("POST", "/repos"), ("GET", "/repos"),
    ("GET", "/repos/{repo_id}"), ("DELETE", "/repos/{repo_id}"), ("POST", "/repos/{repo_id}/reindex"),
    ("GET", "/repos/{repo_id}/stream"), ("POST", "/repos/{repo_id}/query/stream"),
    ("POST", "/repos/{repo_id}/conversations"),
    ("GET", "/repos/{repo_id}/conversations"), ("GET", "/repos/{repo_id}/conversations/{conv_id}"),
    ("PATCH", "/repos/{repo_id}/conversations/{conv_id}/title"),
    ("DELETE", "/repos/{repo_id}/conversations/{conv_id}"),
    ("POST", "/repos/{repo_id}/conversations/{conv_id}/query/stream"),
}


def _routes():
    return {(m, r.path) for r in router.routes for m in getattr(r, "methods", set())}


def test_unused_endpoints_are_gone():
    assert not REMOVED & _routes()


def test_frontend_endpoints_still_exist():
    assert USED_BY_FRONTEND <= _routes()


@pytest.mark.parametrize("module, name", [
    ("app.services.query_service", "diagnose_retrieval"),
    ("app.services.graph_service", "stats"),
])
def test_removed_functions(module, name):
    assert not hasattr(importlib.import_module(module), name)


def test_ragas_module_is_gone():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.eval.ragas_eval")


def test_login_redirect_puts_the_token_in_the_fragment(monkeypatch):
    import app.api.routes as routes

    monkeypatch.setattr(routes, "exchange_github_code", lambda code: "gh")
    monkeypatch.setattr(routes, "get_github_user", lambda gh: {})
    monkeypatch.setattr(routes, "create_or_update_user", lambda profile: type("U", (), {"id": "u1"})())
    monkeypatch.setattr(routes, "create_jwt", lambda user_id: "jwt123")
    location = routes.github_callback("code").headers["location"]
    assert "/auth/callback#token=jwt123" in location
    assert "?token=" not in location
