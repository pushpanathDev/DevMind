"""Usage limits and the startup reset, on a throwaway schema."""

import pytest
from fastapi import HTTPException

import app.db as db
from app import limits
from app.config import get_settings
from app.main import _cleanup_stale_indexing

pytestmark = pytest.mark.db


def _add_user(session, name):
    user = db.User(github_id="gh-" + name, email=name + "@example.com", name=name)
    session.add(user)
    session.flush()
    return user


def _add_repo(session, user, status="ready"):
    repo = db.Repo(user_id=user.id, git_url="https://github.com/a/b", name="b", status=status)
    session.add(repo)
    session.flush()
    return repo


def _add_events(session, user, kind, count):
    for _ in range(count):
        limits.record_usage(session, user.id, kind)


def test_repo_limit(schema, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_repos_per_user", 2)
    with db.SessionLocal() as session:
        user = _add_user(session, "u1")
        _add_repo(session, user)
        limits.check_repo_limit(session, user.id)
        _add_repo(session, user)
        with pytest.raises(HTTPException) as err:
            limits.check_repo_limit(session, user.id)
        assert "Repo limit reached (2)" in err.value.detail


@pytest.mark.parametrize("status,blocked", [("ready", False), ("pending", True), ("indexing", True)])
def test_indexing_busy(schema, status, blocked):
    with db.SessionLocal() as session:
        user = _add_user(session, "u2")
        _add_repo(session, user, status)
        if not blocked:
            limits.check_indexing_free(session)
            return
        with pytest.raises(HTTPException) as err:
            limits.check_indexing_free(session)
        assert "Another repo is being indexed" in err.value.detail


def test_question_limit_per_user(schema, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_user_per_day", 3)
    with db.SessionLocal() as session:
        user = _add_user(session, "u3")
        other = _add_user(session, "u4")
        _add_events(session, other, "question", 5)
        _add_events(session, user, "question", 2)
        limits.check_question_limits(session, user.id)
        _add_events(session, user, "question", 1)
        with pytest.raises(HTTPException) as err:
            limits.check_question_limits(session, user.id)
        assert "Daily question limit reached (3)" in err.value.detail


def test_question_limit_total(schema, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_day_total", 4)
    with db.SessionLocal() as session:
        user = _add_user(session, "u5")
        other = _add_user(session, "u6")
        _add_events(session, user, "question", 2)
        _add_events(session, other, "question", 1)
        limits.check_question_limits(session, user.id)
        _add_events(session, other, "question", 1)
        with pytest.raises(HTTPException) as err:
            limits.check_question_limits(session, user.id)
        assert "daily limit" in err.value.detail


def test_deleting_chats_keeps_the_count(schema, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_user_per_day", 2)
    with db.SessionLocal() as session:
        user = _add_user(session, "u8")
        repo = _add_repo(session, user)
        conv = db.Conversation(user_id=user.id, repo_id=repo.id)
        session.add(conv)
        session.flush()
        session.add(db.ConversationMessage(conversation_id=conv.id, role="user", content="q"))
        _add_events(session, user, "question", 2)
        session.delete(conv)
        session.delete(repo)
        session.commit()
        with pytest.raises(HTTPException):
            limits.check_question_limits(session, user.id)


def test_index_limit_per_user(schema, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_indexes_per_user_per_day", 2)
    with db.SessionLocal() as session:
        user = _add_user(session, "u9")
        other = _add_user(session, "u10")
        _add_events(session, other, "index", 2)
        _add_events(session, user, "index", 1)
        limits.check_index_limits(session, user.id)
        _add_events(session, user, "index", 1)
        with pytest.raises(HTTPException) as err:
            limits.check_index_limits(session, user.id)
        assert "Daily indexing limit reached (2)" in err.value.detail


def test_index_limit_total(schema, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_indexes_per_day_total", 3)
    with db.SessionLocal() as session:
        user = _add_user(session, "u11")
        other = _add_user(session, "u12")
        _add_events(session, user, "index", 1)
        _add_events(session, other, "index", 1)
        limits.check_index_limits(session, user.id)
        _add_events(session, other, "index", 1)
        with pytest.raises(HTTPException) as err:
            limits.check_index_limits(session, user.id)
        assert "daily indexing limit" in err.value.detail


def test_startup_reset(schema):
    with db.SessionLocal() as session:
        user = _add_user(session, "u7")
        ids = {s: _add_repo(session, user, s).id for s in ("indexing", "pending", "ready")}
        session.commit()
    _cleanup_stale_indexing()
    with db.SessionLocal() as session:
        status = {s: session.get(db.Repo, i).status for s, i in ids.items()}
    assert status == {"indexing": "failed", "pending": "failed", "ready": "ready"}
