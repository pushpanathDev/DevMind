"""Thin HTTP layer. All orchestration lives in the service modules."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import RedirectResponse, StreamingResponse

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
from ..db import Repo, SessionLocal, User
from ..schemas import (
    ConversationCreate,
    ConversationOut,
    ConversationTitleUpdate,
    ConversationWithMessages,
    ConvMessageOut,
    IngestRequest,
    QueryRequest,
    RepoOut,
    UserOut,
)
from ..security import UnsafeUrlError
from ..user_errors import friendly_error
from ..services import (
    conversation_service,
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


@router.get("/auth/github", tags=["auth"])
def github_login() -> RedirectResponse:
    return RedirectResponse(url=get_github_oauth_url())


@router.get("/auth/callback", tags=["auth"])
def github_callback(code: str) -> RedirectResponse:
    github_token = exchange_github_code(code)
    profile = get_github_user(github_token)
    user = create_or_update_user(profile)
    token = create_jwt(user.id)
    settings = get_settings()
    return RedirectResponse(
        url=f"{settings.frontend_url.rstrip('/')}/auth/callback#token={token}"
    )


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
        limits.record_usage(session, current_user.id, "index")
    try:
        repo = ingestion_service.create_repo(payload.git_url, current_user.id)
    except UnsafeUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    background.add_task(ingestion_service.run_ingestion, repo["id"])
    return RepoOut(**repo)


@router.get("/repos", response_model=list[RepoOut], tags=["repos"])
def list_repos(current_user: User = Depends(get_current_user)) -> list[RepoOut]:
    with SessionLocal() as session:
        repos = session.query(Repo).filter(Repo.user_id == current_user.id).order_by(Repo.created_at.desc()).all()
        return [RepoOut(**r.to_dict()) for r in repos]


@router.get("/repos/{repo_id}", response_model=RepoOut, tags=["repos"])
def get_repo(repo_id: str, current_user: User = Depends(get_current_user)) -> RepoOut:
    return RepoOut(**_get_repo_or_404(repo_id, current_user.id).to_dict())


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
    from ..ingestion import progress as prog

    async def generate():
        last_status: str | None = None
        consecutive_errors = 0
        while True:
            try:
                with SessionLocal() as session:
                    repo = session.get(Repo, repo_id)
                consecutive_errors = 0
            except Exception:
                consecutive_errors += 1
                if consecutive_errors >= 5:
                    yield f"data: {json.dumps({'error': 'db_unavailable'})}\n\n"
                    break
                await asyncio.sleep(2)
                continue

            if repo is None:
                yield f"data: {json.dumps({'error': 'not_found'})}\n\n"
                break

            for step_event in await prog.drain(repo_id):
                yield f"data: {json.dumps({'progress': step_event})}\n\n"

            if repo.status != last_status:
                yield f"data: {json.dumps(repo.to_dict())}\n\n"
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
    settings = get_settings()
    _get_repo_or_404(repo_id, current_user.id)
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty")
    if len(question) > settings.max_question_len:
        raise HTTPException(
            status_code=400,
            detail=f"Question exceeds {settings.max_question_len} characters",
        )

    limit_error = None
    with SessionLocal() as session:
        try:
            limits.check_question_limits(session, current_user.id)
            limits.record_usage(session, current_user.id, "question")
        except HTTPException as exc:
            limit_error = exc.detail

    async def generate():
        if limit_error:
            yield f"data: {json.dumps({'type': 'error', 'content': limit_error})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            return
        try:
            async for evt in query_service.astream_answer_question(
                repo_id, question, final_k=payload.final_k
            ):
                yield f"data: {json.dumps(evt)}\n\n"
        except query_service.RepoNotReadyError as exc:
            yield f"data: {json.dumps({'type': 'error', 'content': friendly_error(exc)})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception as exc:
            logger.error("Query stream failed | repo=%s: %s", repo_id, exc, exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'content': friendly_error(exc)})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


def _get_conv_or_404(conv_id: str, repo_id: str, current_user: User):
    conv = conversation_service.get(conv_id)
    if conv is None or conv.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your conversation")
    return conv


@router.post("/repos/{repo_id}/conversations", response_model=ConversationOut, status_code=201, tags=["conversations"])
def create_conversation(repo_id: str, payload: ConversationCreate, current_user: User = Depends(get_current_user)) -> ConversationOut:
    _get_repo_or_404(repo_id, current_user.id)
    try:
        conv = conversation_service.create(repo_id, current_user.id, title=payload.title, mode=payload.mode)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return ConversationOut(**conv.to_dict())


@router.get("/repos/{repo_id}/conversations", response_model=list[ConversationOut], tags=["conversations"])
def list_conversations(repo_id: str, current_user: User = Depends(get_current_user)) -> list[ConversationOut]:
    _get_repo_or_404(repo_id, current_user.id)
    rows = conversation_service.list_for_repo(repo_id, current_user.id)
    return [ConversationOut(**r.to_dict()) for r in rows]


@router.get("/repos/{repo_id}/conversations/{conv_id}", response_model=ConversationWithMessages, tags=["conversations"])
def get_conversation(repo_id: str, conv_id: str, current_user: User = Depends(get_current_user)) -> ConversationWithMessages:
    conv = _get_conv_or_404(conv_id, repo_id, current_user)
    msgs = [ConvMessageOut(**m.to_dict()) for m in conv.messages]
    return ConversationWithMessages(**conv.to_dict(), messages=msgs)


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


@router.post("/repos/{repo_id}/conversations/{conv_id}/query/stream", tags=["conversations"])
async def stream_conversation_query(
    repo_id: str,
    conv_id: str,
    payload: QueryRequest,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream an answer inside a conversation; both turns are saved."""
    settings = get_settings()
    _get_conv_or_404(conv_id, repo_id, current_user)
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty")
    if len(question) > settings.max_question_len:
        raise HTTPException(
            status_code=400,
            detail=f"Question exceeds {settings.max_question_len} characters",
        )

    limit_error = None
    with SessionLocal() as session:
        try:
            limits.check_question_limits(session, current_user.id)
            limits.record_usage(session, current_user.id, "question")
        except HTTPException as exc:
            limit_error = exc.detail

    history = None
    if not limit_error:
        # Saved first, so the question shows in the sidebar even if the LLM fails.
        await asyncio.to_thread(conversation_service.add_message, conv_id, "user", question)

        history = await asyncio.to_thread(conversation_service.get_history, conv_id, 3)
        # Drop the question just saved: it is the prompt, not history.
        if history and history[-1]["role"] == "user":
            history = history[:-1]

    async def generate():
        if limit_error:
            yield f"data: {json.dumps({'type': 'error', 'content': limit_error})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            return
        full_answer: list[str] = []
        citations: list[dict]  = []
        contexts: list[dict] = []
        confidence: float | None = None
        assistant_saved = False

        async def save_assistant() -> None:
            nonlocal assistant_saved
            if assistant_saved:
                return
            answer_text = "".join(full_answer)
            if answer_text:
                await asyncio.to_thread(
                    conversation_service.add_message,
                    conv_id,
                    "assistant",
                    answer_text,
                    citations,
                    contexts=contexts,
                    confidence=confidence,
                )
            assistant_saved = True

        try:
            async for evt in query_service.astream_answer_question(
                repo_id, question,
                final_k=payload.final_k,
                conversation_history=history or None,
            ):
                if evt["type"] == "meta":
                    citations = evt.get("citations", [])
                    contexts = evt.get("contexts", [])
                    confidence = evt.get("confidence")
                elif evt["type"] == "meta_update":
                    confidence = evt.get("confidence")
                elif evt["type"] == "token":
                    full_answer.append(evt.get("text", ""))
                elif evt["type"] == "replace":
                    # Same answer with citations fixed: save this version.
                    full_answer[:] = [evt.get("text", "")]
                elif evt["type"] == "done":
                    # Save before the client sees "done", so a refresh finds the contexts.
                    await save_assistant()
                yield f"data: {json.dumps(evt)}\n\n"
        except query_service.RepoNotReadyError as exc:
            await save_assistant()
            yield f"data: {json.dumps({'type': 'error', 'content': friendly_error(exc)})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            return
        except Exception as exc:
            logger.error("Conversation query stream failed | conv=%s: %s", conv_id, exc, exc_info=True)
            await save_assistant()
            yield f"data: {json.dumps({'type': 'error', 'content': friendly_error(exc)})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            return
        finally:
            # The browser leaving cancels this generator: keep the partial answer.
            await save_assistant()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )
