"""The endpoints the frontend uses must exist, and the login redirect keeps the token in the fragment."""

from app.api.routes import router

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


def test_frontend_endpoints_still_exist():
    assert USED_BY_FRONTEND <= _routes()


def test_login_redirect_puts_the_token_in_the_fragment(monkeypatch):
    import app.api.routes as routes

    monkeypatch.setattr(routes, "exchange_github_code", lambda code: "gh")
    monkeypatch.setattr(routes, "get_github_user", lambda gh: {})
    monkeypatch.setattr(routes, "create_or_update_user", lambda profile: type("U", (), {"id": "u1"})())
    monkeypatch.setattr(routes, "create_jwt", lambda user_id: "jwt123")
    location = routes.github_callback("code").headers["location"]
    assert "/auth/callback#token=jwt123" in location
    assert "?token=" not in location
