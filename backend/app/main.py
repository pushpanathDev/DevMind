"""DevMind FastAPI application entrypoint."""

from __future__ import annotations

import logging
import logging.config
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware

from .api.routes import router
from .config import get_settings
from .db import ChunkRow, Repo, SessionLocal, init_db


def _configure_logging() -> None:
    """Log to stderr and to backend/logs/devmind.log (daily, 7 days); quiet the noisy libraries."""
    logs_dir = Path(__file__).resolve().parents[1] / "logs"
    logs_dir.mkdir(exist_ok=True)

    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {
                    "format": "%(asctime)s [%(levelname)s] %(name)s  %(message)s",
                    "datefmt": "%H:%M:%S",
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "standard",
                    "stream": "ext://sys.stderr",
                },
                "file": {
                    "class": "logging.handlers.TimedRotatingFileHandler",
                    "formatter": "standard",
                    "filename": str(logs_dir / "devmind.log"),
                    "when": "midnight",
                    "backupCount": 7,
                    "encoding": "utf-8",
                },
            },
            "loggers": {
                "devmind":              {"level": "DEBUG",   "propagate": True},
                "httpx":                {"level": "WARNING", "propagate": True},
                "httpcore":             {"level": "WARNING", "propagate": True},
                "uvicorn":              {"level": "INFO",    "propagate": True},
                "uvicorn.access":       {"level": "WARNING", "propagate": True},
            },
            "root": {
                "level": "INFO",
                "handlers": ["console", "file"],
            },
        }
    )


_configure_logging()
logger = logging.getLogger("devmind.main")


def _cleanup_stale_indexing() -> None:
    """At startup no indexing job is running, so any pending or indexing repo was cut off."""
    with SessionLocal() as session:
        stale = session.execute(
            select(Repo).where(Repo.status.in_(["indexing", "pending"]))
        ).scalars().all()
        for repo in stale:
            chunk_id = session.scalar(select(ChunkRow.id).where(ChunkRow.repo_id == repo.id).limit(1))
            if chunk_id is not None:
                repo.status = "ready"
                repo.error = ("Re-indexing failed, so the previous index is still in use. "
                              "Reason: Indexing was interrupted by a server restart.")
            else:
                repo.status = "failed"
                repo.error = "Indexing was interrupted by a server restart. Please add the repo again."
        session.commit()
        if stale:
            logger.info("Startup: reset %d interrupted repo(s)", len(stale))


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Put a short random id on every request and response, for matching log lines."""

    async def dispatch(self, request: Request, call_next):
        request_id = uuid.uuid4().hex[:8]
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    init_db()
    _cleanup_stale_indexing()

    logger.info(
        "DevMind started | model=%s | embedding=%s | reranker=%s | groq_configured=%s",
        settings.groq_model,
        settings.embedding_model,
        settings.reranker_provider,
        bool(settings.groq_api_key),
    )
    yield
    logger.info("DevMind shutting down.")


app = FastAPI(
    title="DevMind",
    description=(
        "Codebase intelligence platform. "
        "Drop a GitHub repo URL → get citation-grounded answers about your codebase."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

def _cors_origins() -> list[str]:
    origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # Browsers send Origin without a trailing slash; the match is exact.
    frontend = (get_settings().frontend_url or "").strip().rstrip("/")
    if frontend and frontend not in origins:
        origins.append(frontend)
    return origins


app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}


app.include_router(router, prefix="")
