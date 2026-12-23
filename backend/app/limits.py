"""Usage limits for the shared free APIs. Each check raises HTTPException."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select

from .config import get_settings
from .db import Repo, UsageEvent


def check_repo_limit(session, user_id: str) -> None:
    limit = get_settings().max_repos_per_user
    count = session.execute(select(func.count()).select_from(Repo).where(Repo.user_id == user_id)).scalar()
    if count >= limit:
        raise HTTPException(status_code=409, detail=f"Repo limit reached ({limit}). Delete one to add another.")


def check_indexing_free(session) -> None:
    busy = session.execute(select(Repo.id).where(Repo.status.in_(["pending", "indexing"])).limit(1)).first()
    if busy is not None:
        raise HTTPException(
            status_code=409,
            detail="Another repo is being indexed. Please try again in a few minutes.",
        )


def _count_events(session, kind: str, user_id: str | None = None) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    stmt = select(func.count()).select_from(UsageEvent).where(UsageEvent.kind == kind, UsageEvent.created_at >= since)
    if user_id is not None:
        stmt = stmt.where(UsageEvent.user_id == user_id)
    return session.execute(stmt).scalar()


def check_question_limits(session, user_id: str) -> None:
    settings = get_settings()
    if _count_events(session, "question") >= settings.max_questions_per_day_total:
        raise HTTPException(status_code=429, detail="The demo has reached its daily limit. Please try again tomorrow.")
    if _count_events(session, "question", user_id) >= settings.max_questions_per_user_per_day:
        raise HTTPException(
            status_code=429,
            detail=f"Daily question limit reached ({settings.max_questions_per_user_per_day}). Please try again tomorrow.",
        )


def check_agent_limits(session, user_id: str) -> None:
    settings = get_settings()
    if _count_events(session, "agent") >= settings.max_agent_questions_per_day_total:
        raise HTTPException(
            status_code=429,
            detail="The demo has reached its daily limit for agent mode. Normal mode still works.",
        )
    if _count_events(session, "agent", user_id) >= settings.max_agent_questions_per_user_per_day:
        raise HTTPException(
            status_code=429,
            detail=f"Daily agent limit reached ({settings.max_agent_questions_per_user_per_day}). "
                   "Normal mode still works.",
        )


def check_index_limits(session, user_id: str) -> None:
    settings = get_settings()
    if _count_events(session, "index") >= settings.max_indexes_per_day_total:
        raise HTTPException(
            status_code=429,
            detail="The demo has reached its daily indexing limit. Please try again tomorrow.",
        )
    if _count_events(session, "index", user_id) >= settings.max_indexes_per_user_per_day:
        raise HTTPException(
            status_code=429,
            detail=f"Daily indexing limit reached ({settings.max_indexes_per_user_per_day}). Please try again tomorrow.",
        )


def record_usage(session, user_id: str, kind: str) -> None:
    session.add(UsageEvent(user_id=user_id, kind=kind))
    session.commit()
