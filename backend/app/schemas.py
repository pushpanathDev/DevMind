"""Request and response models for the API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# ─── Ingestion ───────────────────────────────────────────────────────────────

class IngestRequest(BaseModel):
    git_url: str = Field(..., description="https://github.com/owner/repo")


# ─── Repo ────────────────────────────────────────────────────────────────────

class RepoOut(BaseModel):
    id:              str
    git_url:         str
    name:            str
    status:          str
    chunk_count:     int
    file_count:      int
    edge_count:      int          = 0
    last_commit_sha: str | None   = None
    error:           str          = ""
    created_at:      str | None   = None
    updated_at:      str | None   = None
    last_chat_title: str | None   = None    # filled by GET /repos only


class FileOut(BaseModel):
    path:         str
    symbols:      list[str]
    symbol_count: int


class MainPartOut(BaseModel):
    file:   str
    symbol: str


# ─── User and query ──────────────────────────────────────────────────────────

class UserOut(BaseModel):
    id: str
    name: str
    email: str
    avatar_url: str | None = None


class QueryRequest(BaseModel):
    question:   str      = Field(..., min_length=1)
    final_k:    int | None = Field(
        default=None, ge=1, le=20,
        description="Override context count (1-20). Leave null for default.",
    )
    mode:       str | None = Field(
        default=None, pattern="^(rag|agent)$",
        description="Leave null to use the mode of the conversation.",
    )
    retry:      bool     = Field(
        default=False,
        description="Ask the last question of the conversation again and replace its answer.",
    )


# ─── Conversations ───────────────────────────────────────────────────────────

class ConversationCreate(BaseModel):
    title: str = Field("New Conversation", max_length=200)
    mode:  str = Field("rag", pattern="^(rag|agent)$")


class ConversationTitleUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ConversationOut(BaseModel):
    id:            str
    repo_id:       str
    title:         str
    mode:          str
    message_count: int
    created_at:    datetime
    updated_at:    datetime

    class Config:
        from_attributes = True


class ConvMessageOut(BaseModel):
    id:              str
    conversation_id: str
    role:            str
    content:         str
    citations:       list[dict] = []
    contexts:        list[dict] = []
    confidence:      float | None = None
    confidence_label: str | None = None
    step_count:      int = 0
    interrupted:     bool = False
    created_at:      datetime

    class Config:
        from_attributes = True


class ConversationWithMessages(ConversationOut):
    messages: list[ConvMessageOut] = []
