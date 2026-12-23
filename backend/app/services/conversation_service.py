"""Conversation CRUD service — Phase 2 W4.

Responsibilities
────────────────
  create()         Persist a new Conversation row and return it.
  list_for_repo()  Fetch all conversations for a repo (newest first).
  get()            Fetch one conversation with its full message list.
  delete()         Hard-delete a conversation and all its messages.
  add_message()    Append one turn (user | assistant) and bump metadata.
  prepare_retry()  Remove the old answer of a question that is asked again.
  get_history()    Return the last N messages as plain dicts for LLM injection.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import selectinload

from ..db import Conversation, ConversationMessage, Repo, SessionLocal

logger = logging.getLogger("devmind.conversation")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ─── CRUD ─────────────────────────────────────────────────────────────────────

def create(repo_id: str, user_id: str, title: str = "New Conversation", mode: str = "rag") -> Conversation:
    """Create and persist a new conversation. Returns the detached ORM row."""
    with SessionLocal() as session:
        # Verify repo exists
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise ValueError(f"Repo {repo_id} not found")

        conv = Conversation(repo_id=repo_id, user_id=user_id, title=title[:200], mode=mode)
        session.add(conv)
        session.commit()
        session.refresh(conv)
        logger.debug("Created conversation %s for repo %s", conv.id, repo_id)
        return conv


def list_for_repo(repo_id: str, user_id: str) -> list[Conversation]:
    """Return all conversations for a repo, ordered by updated_at desc."""
    with SessionLocal() as session:
        rows = (
            session.query(Conversation)
            .filter_by(repo_id=repo_id, user_id=user_id)
            .order_by(Conversation.updated_at.desc())
            .all()
        )
        return rows


def get(conv_id: str) -> Conversation | None:
    """Fetch one conversation including its messages (eager-loaded)."""
    with SessionLocal() as session:
        return (
            session.query(Conversation)
            .options(selectinload(Conversation.messages))
            .filter_by(id=conv_id)
            .first()
        )


def delete(conv_id: str) -> bool:
    """
    Delete a conversation and all its messages.
    Returns True if found and deleted, False if not found.
    """
    with SessionLocal() as session:
        conv = session.get(Conversation, conv_id)
        if conv is None:
            return False
        session.delete(conv)
        session.commit()
        logger.debug("Deleted conversation %s", conv_id)
        return True


def add_message(
    conv_id: str,
    role: str,
    content: str,
    citations: list[dict] | None = None,
    step_count: int = 0,
    contexts: list[dict] | None = None,
    confidence: float | None = None,
) -> ConversationMessage:
    """
    Persist one message turn.
    Also bumps conversation.updated_at and conversation.message_count.
    """
    with SessionLocal() as session:
        msg = ConversationMessage(
            conversation_id=conv_id,
            role=role,
            content=content,
            citations=json.dumps(citations) if citations else None,
            contexts=json.dumps(contexts) if contexts else None,
            confidence=confidence,
            step_count=step_count,
        )
        session.add(msg)

        conv = session.get(Conversation, conv_id)
        if conv:
            conv.updated_at = _utcnow()
            conv.message_count += 1
            # Auto-title from first user message (if still the default)
            if role == "user" and conv.title == "New Conversation":
                conv.title = content[:80].strip().replace("\n", " ")

        session.commit()
        return msg


def prepare_retry(conv_id: str, question: str) -> bool:
    """Delete the answer saved after the last user message, if that message is this question."""
    with SessionLocal() as session:
        messages = session.query(ConversationMessage).filter_by(conversation_id=conv_id)
        last = messages.filter_by(role="user").order_by(ConversationMessage.created_at.desc()).first()
        if last is None or last.content != question:
            return False
        answers = messages.filter(
            ConversationMessage.role == "assistant",
            ConversationMessage.created_at > last.created_at,
        ).all()
        for answer in answers:
            session.delete(answer)
        conv = session.get(Conversation, conv_id)
        conv.message_count -= len(answers)
        session.commit()
        return True


def update_title(conv_id: str, title: str) -> None:
    """Allow callers to rename a conversation."""
    with SessionLocal() as session:
        conv = session.get(Conversation, conv_id)
        if conv:
            conv.title = title[:200]
            session.commit()


# ─── History builder ──────────────────────────────────────────────────────────

def get_history(conv_id: str, last_n_pairs: int = 3) -> list[dict]:
    """
    Return the last ``last_n_pairs`` user/assistant exchange pairs as a list
    of {"role": ..., "content": ...} dicts, oldest first.

    Used to inject conversation context into the LLM prompt so follow-up
    questions like "what about the refresh token logic?" refer to earlier turns.
    Content is truncated to 600 chars each to keep the prompt compact.
    """
    with SessionLocal() as session:
        rows = (
            session.query(ConversationMessage)
            .filter_by(conversation_id=conv_id)
            .order_by(ConversationMessage.created_at.desc())
            .limit(last_n_pairs * 2)  # 2 messages per pair
            .all()
        )
        # Reverse so oldest is first (chronological for the LLM)
        history = []
        for m in reversed(rows):
            history.append({"role": m.role, "content": m.content[:600]})
        return history
