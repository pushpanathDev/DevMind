"""Relational metadata store (SQLAlchemy 2.0).

Holds users, repos with their indexing status, call-graph edges,
conversations with their messages, and chunks (code plus pgvector embedding).
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Index, Integer,
    String, Text, create_engine, event, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import get_settings
from .retrieval.confidence import confidence_label

logger = logging.getLogger("devmind.db")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    github_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id":         self.id,
            "github_id":  self.github_id,
            "email":      self.email,
            "name":       self.name,
            "avatar_url": self.avatar_url,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── Repo ─────────────────────────────────────────────────────────────────────

class Repo(Base):
    __tablename__ = "repos"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    git_url: Mapped[str] = mapped_column(String(512))
    name: Mapped[str] = mapped_column(String(256), default="")
    # pending | indexing | ready | failed
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, default=0)   # Phase 2: call edges
    error: Mapped[str] = mapped_column(Text, default="")
    # Phase 2: SHA of the last commit that was indexed (enables incremental re-index)
    last_commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True, default=None)
    # Compact file→symbols text map injected into every LLM call
    repo_map: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow
    )

    __table_args__ = (
        Index("ix_repos_user_status", "user_id", "status"),
    )

    def to_dict(self) -> dict:
        return {
            "id":              self.id,
            "user_id":         self.user_id,
            "git_url":         self.git_url,
            "name":            self.name,
            "status":          self.status,
            "chunk_count":     self.chunk_count,
            "file_count":      self.file_count,
            "edge_count":      self.edge_count,
            "error":           self.error,
            "last_commit_sha": self.last_commit_sha,
            "created_at":      self.created_at.isoformat() if self.created_at else None,
            "updated_at":      self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── CallEdge ─────────────────────────────────────────────────────────────────

class CallEdge(Base):
    """
    One directed edge in the call graph: caller_sym calls callee_sym.

    Built during ingestion by walking call_expression AST nodes inside
    every function/method definition. Cross-file edges are resolved by
    matching callee names against the symbol index built from all chunks.

    Cascade-deleted when the parent Repo row is removed.
    """
    __tablename__ = "call_edges"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    repo_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("repos.id", ondelete="CASCADE"),
        nullable=False,
    )
    caller_file: Mapped[str] = mapped_column(String(1024), nullable=False)
    caller_sym: Mapped[str] = mapped_column(String(1024), nullable=False)
    callee_sym: Mapped[str] = mapped_column(String(1024), nullable=False)
    # Resolved file path of the callee (NULL if external / unresolvable).
    callee_file: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    edge_type: Mapped[str] = mapped_column(String(32), nullable=False, default="call")

    __table_args__ = (
        # Fast lookup: "who calls X?" and "what does X call?"
        Index("ix_call_edges_caller", "repo_id", "caller_sym"),
        Index("ix_call_edges_callee", "repo_id", "callee_sym"),
        # Dedup: one edge per unique (caller, callee) pair per repo
        Index(
            "ix_call_edges_unique",
            "repo_id", "caller_sym", "callee_sym",
            unique=True,
        ),
    )

    def to_dict(self) -> dict:
        return {
            "caller_file": self.caller_file,
            "caller_sym":  self.caller_sym,
            "callee_sym":  self.callee_sym,
            "callee_file": self.callee_file,
            "line":        self.line,
            "edge_type":   self.edge_type,
        }


# ─── Conversation (Phase 2 W4) ────────────────────────────────────────────────

class Conversation(Base):
    """
    A named chat session tied to a single repo.
    Title defaults to the first 60 chars of the user's opening question.
    mode: "rag" | "agent"
    """
    __tablename__ = "conversations"

    id:            Mapped[str]      = mapped_column(String(32), primary_key=True, default=new_id)
    user_id:       Mapped[str]      = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    repo_id:       Mapped[str]      = mapped_column(String(32), ForeignKey("repos.id", ondelete="CASCADE"), nullable=False, index=True)
    title:         Mapped[str]      = mapped_column(String(200), default="New Conversation")
    mode:          Mapped[str]      = mapped_column(String(16), default="rag")
    message_count: Mapped[int]      = mapped_column(Integer, default=0)
    created_at:    Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at:    Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        Index("ix_conversations_user_repo", "user_id", "repo_id"),
    )

    messages: Mapped[list["ConversationMessage"]] = relationship(
        "ConversationMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.created_at",
    )

    def to_dict(self) -> dict:
        return {
            "id":            self.id,
            "user_id":       self.user_id,
            "repo_id":       self.repo_id,
            "title":         self.title,
            "mode":          self.mode,
            "message_count": self.message_count,
            "created_at":    self.created_at.isoformat() if self.created_at else None,
            "updated_at":    self.updated_at.isoformat() if self.updated_at else None,
        }


class ConversationMessage(Base):
    """
    One turn in a conversation (role: user | assistant).
    citations stored as JSON text so we avoid a join table.
    """
    __tablename__ = "conversation_messages"

    id:              Mapped[str]      = mapped_column(String(32), primary_key=True, default=new_id)
    conversation_id: Mapped[str]      = mapped_column(String(32), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role:            Mapped[str]      = mapped_column(String(16), nullable=False)
    content:         Mapped[str]      = mapped_column(Text, nullable=False)
    citations:       Mapped[str|None] = mapped_column(Text, nullable=True)   # JSON list
    contexts:        Mapped[str|None] = mapped_column(Text, nullable=True)   # JSON retrieval chunks
    confidence:      Mapped[float|None] = mapped_column(Float, nullable=True)
    step_count:      Mapped[int]      = mapped_column(Integer, default=0)
    interrupted:     Mapped[bool]     = mapped_column(Boolean, nullable=False, default=False)
    created_at:      Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    conversation: Mapped["Conversation"] = relationship("Conversation", back_populates="messages")

    def to_dict(self) -> dict:
        import json as _json
        return {
            "id":              self.id,
            "conversation_id": self.conversation_id,
            "role":            self.role,
            "content":         self.content,
            "citations":       _json.loads(self.citations) if self.citations else [],
            "contexts":        _json.loads(self.contexts) if self.contexts else [],
            "confidence":      self.confidence,
            "confidence_label": confidence_label(self.confidence),
            "step_count":      self.step_count,
            "interrupted":     self.interrupted,
            "created_at":      self.created_at.isoformat() if self.created_at else None,
        }


# ─── Chunks ───────────────────────────────────────────────────────────────────

class UsageEvent(Base):
    """One counted question or indexing run. No foreign keys: rows outlive deleted chats and repos."""
    __tablename__ = "usage_events"

    id:         Mapped[str]      = mapped_column(String(32), primary_key=True, default=new_id)
    user_id:    Mapped[str]      = mapped_column(String(32), index=True)
    kind:       Mapped[str]      = mapped_column(String(16))   # question | index
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


# Embedding size of jina-embeddings-v2-base-code (EMBEDDING_MODEL in .env);
# the config default gte-modernbert-base is also 768.
EMBEDDING_DIM = 768


class ChunkRow(Base):
    """One indexed chunk of code with its embedding. Primary key is (repo_id, id)."""
    __tablename__ = "chunks"

    repo_id:    Mapped[str]  = mapped_column(String(32), ForeignKey("repos.id", ondelete="CASCADE"), primary_key=True)
    id:         Mapped[str]  = mapped_column(String(32), primary_key=True)   # 16-char sha1 hex
    file_path:  Mapped[str]  = mapped_column(String(1024), nullable=False)
    start_line: Mapped[int]  = mapped_column(Integer, nullable=False)
    end_line:   Mapped[int]  = mapped_column(Integer, nullable=False)
    language:   Mapped[str]  = mapped_column(String(64), nullable=False)
    symbol:     Mapped[str]  = mapped_column(String(1024), nullable=False)
    kind:       Mapped[str]  = mapped_column(String(64), nullable=False)
    chunk_type: Mapped[str]  = mapped_column(String(32), nullable=False)
    code:       Mapped[str]  = mapped_column(Text, nullable=False)
    embedding = mapped_column(Vector(EMBEDDING_DIM), nullable=False)


# ─── Engine + session ─────────────────────────────────────────────────────────

_settings = get_settings()
_database_url = _settings.database_url
# Plain PostgreSQL URLs make SQLAlchemy select psycopg2 by default. The project
# depends on psycopg 3, so explicitly select that driver for generic URL schemes.
for _postgres_scheme in ("postgresql://", "postgres://"):
    if _database_url.startswith(_postgres_scheme):
        _database_url = _database_url.replace(
            _postgres_scheme, "postgresql+psycopg://", 1
        )
        break

# Bounded, retried connects: the Supabase host is IPv6-only and the route drops
# some attempts; without a timeout the app hung at startup for minutes.
_CONNECT_TIMEOUT_S = 10
_CONNECT_ATTEMPTS = 3


def _connect_args_for(url: str) -> dict:
    return {"connect_timeout": _CONNECT_TIMEOUT_S} if url.startswith("postgresql") else {}


def _connect_with_retry(dialect, conn_rec, cargs, cparams):
    for attempt in range(1, _CONNECT_ATTEMPTS + 1):
        try:
            return dialect.connect(*cargs, **cparams)
        except Exception as exc:
            if attempt == _CONNECT_ATTEMPTS:
                logger.error("Database connect failed after %d attempts: %s", attempt, exc)
                raise
            logger.warning("Database connect attempt %d/%d failed (%s); retrying",
                           attempt, _CONNECT_ATTEMPTS, exc)
            time.sleep(1)


_engine = create_engine(
    _database_url,
    future=True,
    pool_pre_ping=True,      # replace connections the server or network dropped
    pool_recycle=300,
    connect_args=_connect_args_for(_database_url),
)
event.listen(_engine, "do_connect", _connect_with_retry)
SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, future=True)


def init_db() -> None:
    with _engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    Base.metadata.create_all(_engine)
