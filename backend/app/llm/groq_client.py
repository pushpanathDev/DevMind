"""Groq API keys and model calls.

Keys come from GROQ_API_KEYS (comma-separated) or GROQ_API_KEY. On a 429 the
key is marked limited for that model (Groq limits each model on its own) for
Groq's retry-after time and the next ready key is used. When every key is
limited, sync calls sleep at most once (if the soonest key is ready within
20s); the stream raises PoolExhaustedError at once so the user sees a
rate-limit message instead of a hanging request.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import AsyncIterator

import httpx

from ..config import get_settings
from ..domain import RetrievedChunk
from .context import (
    _INSUFFICIENT_CONTEXT_MESSAGE,
    _build_messages,
    _has_sufficient_context,
    truncation_note,
)

logger = logging.getLogger("devmind.llm.groq")

# Daily limits can ask for 20+ minutes; a user is waiting, so never sleep longer.
_MAX_SLEEP_S = 20.0


class PoolExhaustedError(Exception):
    """Every key in the pool is rate-limited."""

    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        self.status_code = 429
        super().__init__(f"All Groq API keys are rate-limited. Try again in {retry_after:.0f}s.")


class _Key:
    """One API key, its clients, and when each model may be used again."""

    def __init__(self, api_key: str) -> None:
        from groq import Groq

        self.api_key = api_key
        self.ready_at = {}      # model -> time; a model without an entry is ready
        # Retries off: on a 429 the pool moves to the next key instead.
        self._sync = Groq(api_key=api_key, max_retries=0,
                          http_client=httpx.Client(transport=httpx.HTTPTransport(retries=0)))
        self.reset_async()

    def reset_async(self) -> None:
        from groq import AsyncGroq

        self._async = AsyncGroq(api_key=self.api_key, max_retries=0,
                                http_client=httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(retries=0)))

    def wait(self, model: str) -> float:
        """Seconds until the key is ready for a model; 0 or less if it is ready now."""
        return self.ready_at.get(model, 0.0) - time.monotonic()

    def is_available(self, model: str) -> bool:
        return self.wait(model) <= 0


class GroqKeyPool:
    """Round-robin over the keys, skipping keys that are rate-limited for the model."""

    def __init__(self, api_keys: list[str]) -> None:
        if not api_keys:
            raise ValueError("GroqKeyPool requires at least one API key")
        self._keys = []
        for k in api_keys:
            self._keys.append(_Key(k))
        self._next = 0
        self._lock = threading.Lock()   # the summarizer calls from several threads

    def __len__(self) -> int:
        return len(self._keys)

    def best_entry(self, model: str) -> _Key:
        """The next ready key in turn, or the one ready soonest when all are limited."""
        with self._lock:
            for step in range(len(self._keys)):
                i = (self._next + step) % len(self._keys)
                if self._keys[i].is_available(model):
                    self._next = i + 1
                    return self._keys[i]
            return min(self._keys, key=lambda k: k.wait(model))

    def mark_limited(self, model: str, api_key: str, seconds: float) -> None:
        position = 0
        with self._lock:
            for i, k in enumerate(self._keys, start=1):
                if k.api_key == api_key:
                    k.ready_at[model] = time.monotonic() + seconds
                    position = i
        logger.warning("Key %d limited for %.0fs on %s | ready %d/%d",
                       position, seconds, model, self.available_count(model), len(self._keys))

    def soonest_wait(self, model: str) -> float:
        """Seconds until a key is ready; 0 if one is ready now."""
        with self._lock:
            return max(0.0, min(k.wait(model) for k in self._keys))

    def available_count(self, model: str) -> int:
        with self._lock:
            return sum(1 for k in self._keys if k.is_available(model))

    def reset_async(self) -> None:
        """New async clients, to drop stale connections."""
        with self._lock:
            for k in self._keys:
                k.reset_async()


_pool: GroqKeyPool | None = None
_pool_lock = threading.Lock()


def get_pool() -> GroqKeyPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            keys = get_settings().groq_key_list
            if not keys:
                raise RuntimeError("No Groq API keys configured. Set GROQ_API_KEY or GROQ_API_KEYS in .env.")
            _pool = GroqKeyPool(keys)
            logger.info("Groq key pool initialised with %d key(s)", len(keys))
        return _pool


def reset_async_client() -> None:
    get_pool().reset_async()


def _retry_after_seconds(exc: Exception) -> float | None:
    """Groq's suggested wait, from the retry-after header or the error message."""
    if isinstance(exc, PoolExhaustedError):
        return exc.retry_after
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers:
        value = headers.get("retry-after")
        if value and re.fullmatch(r"\s*\d+(\.\d+)?\s*", str(value)):
            return float(value)
    match = re.search(
        r"try again in\s+(?:(\d+(?:\.\d+)?)\s*m(?:in(?:ute)?s?)?\s*)?"
        r"(?:(\d+(?:\.\d+)?)\s*s(?:ec(?:ond)?s?)?)",
        str(exc),
        re.IGNORECASE,
    )
    if not match:
        return None
    return float(match.group(1) or 0) * 60 + float(match.group(2) or 0)


def _is_rate_limit_error(exc: Exception) -> bool:
    return (
        isinstance(exc, PoolExhaustedError)
        or getattr(exc, "status_code", None) == 429
        or "429" in str(exc)
    )


def helper_model_kwargs() -> dict:
    """Model arguments for small helper calls (query rewrites, summaries)."""
    settings = get_settings()
    kwargs: dict = {"model": settings.groq_helper_model}
    if settings.groq_helper_reasoning_effort:
        kwargs["reasoning_effort"] = settings.groq_helper_reasoning_effort
    return kwargs


def _sync_pool_call(settings, messages: list[dict], max_tokens: int, **kwargs):
    """One chat call: on a 429 move to the next key; when all are limited, sleep at most once.

    kwargs override the answer model and temperature (helper_chat passes the helper model).
    """
    pool = get_pool()
    call = {"model": settings.groq_model, "temperature": settings.groq_temperature, **kwargs}
    model = call["model"]
    for round_no in range(2):
        for _ in range(len(pool)):
            entry = pool.best_entry(model)
            if not entry.is_available(model):
                break
            try:
                return entry._sync.chat.completions.create(**call, max_tokens=max_tokens, messages=messages)
            except Exception as exc:
                if not _is_rate_limit_error(exc):
                    raise
                pool.mark_limited(model, entry.api_key, _retry_after_seconds(exc) or 60.0)
        wait = pool.soonest_wait(model)
        if round_no == 1 or wait > _MAX_SLEEP_S:
            raise PoolExhaustedError(wait)
        logger.warning("All %d Groq keys limited; sleeping %.1fs once", len(pool), wait)
        time.sleep(wait + 0.5)


def helper_chat(messages: list[dict], max_tokens: int, **kwargs) -> str:
    """One helper-model call on the key pool; returns the reply text."""
    resp = _sync_pool_call(get_settings(), messages, max_tokens, **{**helper_model_kwargs(), **kwargs})
    return resp.choices[0].message.content or ""


async def astream_answer(
    question: str,
    contexts: list[RetrievedChunk],
    *,
    synthesis_mode: bool = False,
    deep_mode: bool = False,
    conversation_history: list[dict] | None = None,
    repo_map: str | None = None,
    focus: list[str] | None = None,
    flow: list[dict] | None = None,
) -> AsyncIterator[str]:
    """Yield answer tokens. Chunks that are cut keep the lines around the names in focus; flow is the
    calls between the main parts of an overview. Moves to the next key on a 429 only before the first
    token; raises PoolExhaustedError when all keys are limited."""
    settings = get_settings()
    if not settings.groq_key_list:
        yield "GROQ_API_KEY is not configured."
        return
    if not _has_sufficient_context(question, contexts, synthesis_mode):
        yield _INSUFFICIENT_CONTEXT_MESSAGE
        return

    messages, max_tokens = _build_messages(
        question, contexts, synthesis_mode, settings,
        conversation_history, deep_mode=deep_mode, repo_map=repo_map, focus=focus, flow=flow,
    )
    model = settings.groq_model
    pool = get_pool()
    tokens = 0
    for _ in range(len(pool) + 1):
        entry = pool.best_entry(model)
        if not entry.is_available(model):
            raise PoolExhaustedError(pool.soonest_wait(model))
        try:
            stream = await entry._async.chat.completions.create(
                model=model, temperature=settings.groq_temperature,
                max_tokens=max_tokens, messages=messages, stream=True,
            )
            finish_reason = None
            async for chunk in stream:
                delta = chunk.choices[0].delta.content
                finish_reason = getattr(chunk.choices[0], "finish_reason", None) or finish_reason
                if delta:
                    tokens += 1
                    yield delta
            note = truncation_note(finish_reason, streamed_text=tokens > 0)
            if note:
                logger.warning("Answer stream unfinished | finish_reason=%s | max_tokens=%d | tokens=%d",
                               finish_reason, max_tokens, tokens)
                yield note
            return
        except Exception as exc:
            # Once tokens are sent, another key would repeat the answer, so re-raise.
            if not _is_rate_limit_error(exc) or tokens > 0:
                raise
            pool.mark_limited(model, entry.api_key, _retry_after_seconds(exc) or 60.0)
    raise PoolExhaustedError(pool.soonest_wait(model))
