"""Thin HTTP layer. All orchestration lives in the service modules."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy import select

from ..auth import (
    create_jwt,
    create_or_update_user,
    exchange_github_code,
    get_current_user,
    get_github_oauth_url,
    get_github_user,
)
from .. import limits
from ..config import get_settings
from ..db import Conversation, Repo, SessionLocal, User
from ..ingestion import progress
from ..retrieval import chunk_store
from ..schemas import (
    ConversationCreate,
    ConversationOut,
    ConversationTitleUpdate,
    ConversationWithMessages,
    ConvMessageOut,
    FileOut,
    IngestRequest,
    MainPartOut,
    QueryRequest,
    RepoOut,
    UserOut,
)
from ..security import UnsafeUrlError
from ..user_errors import friendly_error
from ..services import (
    conversation_service,
    film_service,
    graph_service,
    ingestion_service,
    query_service,
)

router = APIRouter()
logger = logging.getLogger("devmind.api")

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _sse(event: dict) -> str:
    """Format one event as an SSE data line."""
    return "data: " + json.dumps(event) + "\n\n"


def _error_lines(text: str) -> list[str]:
    """Return the SSE lines for an error event followed by done."""
    return [_sse({"type": "error", "content": text}), _sse({"type": "done"})]


def _clean_question(payload: QueryRequest) -> str:
    """Return the stripped question, or raise 400 if it is empty or too long."""
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty")
    max_len = get_settings().max_question_len
    if len(question) > max_len:
        raise HTTPException(status_code=400, detail=f"Question exceeds {max_len} characters")
    return question


def _question_limit_error(user_id: str, mode: str) -> str | None:
    """Count the question against the limits; return the limit message if one is reached."""
    with SessionLocal() as session:
        try:
            limits.check_question_limits(session, user_id)
            if mode == "agent":
                limits.check_agent_limits(session, user_id)
                limits.record_usage(session, user_id, "agent")
            limits.record_usage(session, user_id, "question")
        except HTTPException as exc:
            # Returned, not raised: the chat shows it as a stream error event.
            return exc.detail
    return None


@router.get("/auth/github", tags=["auth"])
def github_login() -> RedirectResponse:
    # The callback only accepts the state of this browser, so a prepared link cannot log it in.
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(url=get_github_oauth_url(state))
    response.set_cookie(
        "oauth_state", state, max_age=600, path="/", httponly=True, samesite="lax",
        secure=get_settings().github_callback_url.startswith("https"),
    )
    return response


@router.get("/auth/callback", tags=["auth"])
def github_callback(
    code: str | None = None,
    state: str | None = None,
    oauth_state: str | None = Cookie(None),
) -> RedirectResponse:
    frontend_url = get_settings().frontend_url.rstrip("/")
    # No code: the user pressed Cancel on GitHub. Bytes, because compare_digest refuses non-ASCII text.
    if (not code or not state or not oauth_state
            or not secrets.compare_digest(state.encode(), oauth_state.encode())):
        response = RedirectResponse(url=f"{frontend_url}/login?error=auth_failed")
        response.delete_cookie("oauth_state", path="/")
        return response
    github_token = exchange_github_code(code)
    profile = get_github_user(github_token)
    user = create_or_update_user(profile)
    token = create_jwt(user.id)
    response = RedirectResponse(url=f"{frontend_url}/auth/callback#token={token}")
    response.delete_cookie("oauth_state", path="/")
    return response


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut(
        id=current_user.id,
        name=current_user.name,
        email=current_user.email,
        avatar_url=current_user.avatar_url,
    )


def _get_repo_or_404(repo_id: str, user_id: str) -> Repo:
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise HTTPException(status_code=404, detail="Repo not found")
        if repo.user_id != user_id:
            raise HTTPException(status_code=403, detail="Not your repository")
        return repo


@router.post("/repos", response_model=RepoOut, status_code=202, tags=["repos"])
def ingest_repo(payload: IngestRequest, background: BackgroundTasks, current_user: User = Depends(get_current_user)) -> RepoOut:
    with SessionLocal() as session:
        limits.check_repo_limit(session, current_user.id)
        limits.check_index_limits(session, current_user.id)
        limits.check_indexing_free(session)
    try:
        repo = ingestion_service.create_repo(payload.git_url, current_user.id)
    except UnsafeUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Counted after the repo exists, so an invalid link costs nothing.
    with SessionLocal() as session:
        limits.record_usage(session, current_user.id, "index")
    background.add_task(ingestion_service.run_ingestion, repo["id"])
    return RepoOut(**repo)


@router.get("/repos", response_model=list[RepoOut], tags=["repos"])
def list_repos(current_user: User = Depends(get_current_user)) -> list[RepoOut]:
    last_title = (
        select(Conversation.title)
        .where(Conversation.repo_id == Repo.id, Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    stmt = select(Repo, last_title).where(Repo.user_id == current_user.id).order_by(Repo.created_at.desc())
    with SessionLocal() as session:
        out = []
        for repo, title in session.execute(stmt):
            out.append(RepoOut(**repo.to_dict(), last_chat_title=title))
        return out


@router.get("/repos/{repo_id}", response_model=RepoOut, tags=["repos"])
def get_repo(repo_id: str, current_user: User = Depends(get_current_user)) -> RepoOut:
    return RepoOut(**_get_repo_or_404(repo_id, current_user.id).to_dict())


@router.get("/repos/{repo_id}/files", response_model=list[FileOut], tags=["repos"])
def list_repo_files(repo_id: str, current_user: User = Depends(get_current_user)) -> list[dict]:
    _get_repo_or_404(repo_id, current_user.id)
    return chunk_store.list_files(repo_id)


@router.get("/repos/{repo_id}/film", tags=["repos"])
def get_repo_film(repo_id: str, current_user: User = Depends(get_current_user)) -> dict:
    _get_repo_or_404(repo_id, current_user.id)
    return film_service.get(repo_id)


@router.get("/repos/{repo_id}/city", tags=["repos"])
def get_repo_city(repo_id: str, current_user: User = Depends(get_current_user)) -> dict:
    _get_repo_or_404(repo_id, current_user.id)
    return film_service.city(repo_id)


@router.get("/repos/{repo_id}/main-parts", response_model=list[MainPartOut], tags=["repos"])
def list_main_parts(repo_id: str, current_user: User = Depends(get_current_user)) -> list[dict]:
    _get_repo_or_404(repo_id, current_user.id)
    return graph_service.main_parts(repo_id)


@router.delete("/repos/{repo_id}", status_code=204, tags=["repos"])
def delete_repo(repo_id: str, current_user: User = Depends(get_current_user)) -> None:
    _get_repo_or_404(repo_id, current_user.id)
    if not ingestion_service.delete_repo(repo_id):
        raise HTTPException(status_code=404, detail="Repo not found")


@router.post("/repos/{repo_id}/reindex", response_model=RepoOut, status_code=202, tags=["repos"])
def reindex_repo(repo_id: str, background: BackgroundTasks, current_user: User = Depends(get_current_user)) -> RepoOut:
    _get_repo_or_404(repo_id, current_user.id)
    with SessionLocal() as session:
        limits.check_index_limits(session, current_user.id)
        limits.check_indexing_free(session)
        limits.record_usage(session, current_user.id, "index")
    try:
        repo = ingestion_service.reindex_repo(repo_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Repo not found")
    background.add_task(ingestion_service.run_ingestion, repo["id"])
    return RepoOut(**repo)


@router.get("/repos/{repo_id}/stream", tags=["repos"])
async def stream_repo_status(repo_id: str, current_user: User = Depends(get_current_user)) -> StreamingResponse:
    """SSE: repo status and ingestion step events until the repo is ready or failed."""
    _get_repo_or_404(repo_id, current_user.id)

    async def generate():
        last_status: str | None = None
        while True:
            with SessionLocal() as session:
                repo = session.get(Repo, repo_id)

            if repo is None:
                yield _sse({"error": "not_found"})
                break

            for event in progress.drain(repo_id):
                yield _sse({"progress": event})

            if repo.status != last_status:
                yield _sse(repo.to_dict())
                last_status = repo.status

            if repo.status in ("ready", "failed"):
                break

            yield ": keep-alive\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@router.post("/repos/{repo_id}/query/stream", tags=["query"])
async def stream_query(repo_id: str, payload: QueryRequest, current_user: User = Depends(get_current_user)) -> StreamingResponse:
    """Stateless answer stream (SSE); the chat falls back to it when no conversation exists."""
    _get_repo_or_404(repo_id, current_user.id)
    question = _clean_question(payload)
    mode = payload.mode or "rag"
    limit_error = _question_limit_error(current_user.id, mode)

    async def generate():
        if limit_error:
            for line in _error_lines(limit_error):
                yield line
            return
        try:
            async for event in query_service.astream_answer_question(
                repo_id, question, final_k=payload.final_k, mode=mode
            ):
                yield _sse(event)
        except query_service.RepoNotReadyError as exc:
            for line in _error_lines(friendly_error(exc)):
                yield line
        except Exception as exc:
            logger.error("Query stream failed | repo=%s: %s", repo_id, exc, exc_info=True)
            for line in _error_lines(friendly_error(exc)):
                yield line

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


def _get_conv_or_404(conv_id: str, repo_id: str, current_user: User):
    conversation = conversation_service.get(conv_id)
    if conversation is None or conversation.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conversation.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your conversation")
    return conversation


@router.post("/repos/{repo_id}/conversations", response_model=ConversationOut, status_code=201, tags=["conversations"])
def create_conversation(repo_id: str, payload: ConversationCreate, current_user: User = Depends(get_current_user)) -> ConversationOut:
    _get_repo_or_404(repo_id, current_user.id)
    try:
        conversation = conversation_service.create(
            repo_id, current_user.id, title=payload.title, mode=payload.mode)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return ConversationOut(**conversation.to_dict())


@router.get("/repos/{repo_id}/conversations", response_model=list[ConversationOut], tags=["conversations"])
def list_conversations(repo_id: str, current_user: User = Depends(get_current_user)) -> list[ConversationOut]:
    _get_repo_or_404(repo_id, current_user.id)
    out = []
    for conversation in conversation_service.list_for_repo(repo_id, current_user.id):
        out.append(ConversationOut(**conversation.to_dict()))
    return out


@router.get("/repos/{repo_id}/conversations/{conv_id}", response_model=ConversationWithMessages, tags=["conversations"])
def get_conversation(repo_id: str, conv_id: str, current_user: User = Depends(get_current_user)) -> ConversationWithMessages:
    conversation = _get_conv_or_404(conv_id, repo_id, current_user)
    messages = []
    for message in conversation.messages:
        messages.append(ConvMessageOut(**message.to_dict()))
    return ConversationWithMessages(**conversation.to_dict(), messages=messages)


@router.patch("/repos/{repo_id}/conversations/{conv_id}/title", response_model=ConversationOut, tags=["conversations"])
def rename_conversation(
    repo_id: str,
    conv_id: str,
    payload: ConversationTitleUpdate,
    current_user: User = Depends(get_current_user),
) -> ConversationOut:
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Title cannot be empty")
    _get_conv_or_404(conv_id, repo_id, current_user)
    conversation_service.update_title(conv_id, title)
    updated = conversation_service.get(conv_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationOut(**updated.to_dict())


@router.delete("/repos/{repo_id}/conversations/{conv_id}", status_code=204, tags=["conversations"])
def delete_conversation(repo_id: str, conv_id: str, current_user: User = Depends(get_current_user)) -> None:
    _get_conv_or_404(conv_id, repo_id, current_user)
    conversation_service.delete(conv_id)


async def _save_question(conv_id: str, question: str, retry: bool) -> list[dict]:
    """Save the question, unless a retry found it already saved; return the messages before it."""
    saved = False
    if retry:
        saved = await asyncio.to_thread(conversation_service.prepare_retry, conv_id, question)
    if not saved:
        # Saved first, so the question shows in the sidebar even if the LLM fails.
        await asyncio.to_thread(conversation_service.add_message, conv_id, "user", question)

    history = await asyncio.to_thread(conversation_service.get_history, conv_id, 3)
    # Drop the question itself: it is the prompt, not history.
    if history and history[-1]["role"] == "user":
        history = history[:-1]
    return history


@router.post("/repos/{repo_id}/conversations/{conv_id}/query/stream", tags=["conversations"])
async def stream_conversation_query(
    repo_id: str,
    conv_id: str,
    payload: QueryRequest,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream an answer inside a conversation; both turns are saved."""
    conversation = _get_conv_or_404(conv_id, repo_id, current_user)
    question = _clean_question(payload)
    mode = payload.mode or conversation.mode
    limit_error = _question_limit_error(current_user.id, mode)
    history = []
    if not limit_error:
        history = await _save_question(conv_id, question, payload.retry)

    async def generate():
        if limit_error:
            for line in _error_lines(limit_error):
                yield line
            return
        full_answer: list[str] = []
        citations: list[dict]  = []
        contexts: list[dict] = []
        confidence: float | None = None
        step_count = 0
        failed = False          # an error or rate_limit event was sent
        interrupted = True      # until the answer is done without a failure
        assistant_saved = False

        async def save_assistant() -> None:
            nonlocal assistant_saved
            if assistant_saved:
                return
            assistant_saved = True      # before the save, because the browser can leave while it runs
            answer_text = "".join(full_answer)
            if answer_text:
                await asyncio.to_thread(
                    conversation_service.add_message,
                    conv_id,
                    "assistant",
                    answer_text,
                    citations,
                    step_count=step_count,
                    contexts=contexts,
                    confidence=confidence,
                    interrupted=interrupted,
                )

        try:
            async for event in query_service.astream_answer_question(
                repo_id, question,
                final_k=payload.final_k,
                conversation_history=history or None,
                mode=mode,
            ):
                if event["type"] == "meta":
                    citations = event.get("citations", [])
                    contexts = event.get("contexts", [])
                    confidence = event.get("confidence")
                elif event["type"] == "agent_step":
                    step_count = event["number"]
                elif event["type"] == "meta_update":
                    confidence = event.get("confidence")
                elif event["type"] == "token":
                    full_answer.append(event.get("text", ""))
                elif event["type"] == "replace":
                    # Same answer with citations fixed: save this version.
                    full_answer[:] = [event.get("text", "")]
                elif event["type"] in ("error", "rate_limit"):
                    failed = True
                elif event["type"] == "done":
                    interrupted = failed
                    # Save before the client sees "done", so a refresh finds the contexts.
                    await save_assistant()
                yield _sse(event)
        except query_service.RepoNotReadyError as exc:
            await save_assistant()
            for line in _error_lines(friendly_error(exc)):
                yield line
        except Exception as exc:
            logger.error("Conversation query stream failed | conv=%s: %s", conv_id, exc, exc_info=True)
            await save_assistant()
            for line in _error_lines(friendly_error(exc)):
                yield line
        finally:
            # The browser leaving cancels this generator: keep the partial answer.
            await save_assistant()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )
