"""Groq API keys and model calls.

Keys come from GROQ_API_KEYS (comma-separated) or GROQ_API_KEY. On a 429 the
key is marked limited for Groq's retry-after time and the next ready key is
used. When every key is limited, sync calls sleep at most once (if the soonest
key is ready within 20s); the stream raises PoolExhaustedError at once so the
user sees a rate-limit message instead of a hanging request.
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
from .citations import fix_citations
from .context import (
    _INSUFFICIENT_CONTEXT_MESSAGE,
    _build_messages,
    _has_sufficient_context,
    context_sources,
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
    """One API key, its clients, and when it may be used again."""

    def __init__(self, api_key: str) -> None:
        from groq import Groq

        self.api_key = api_key
        self.ready_at = 0.0
        # Retries off: on a 429 the pool moves to the next key instead.
        self._sync = Groq(api_key=api_key, max_retries=0,
                          http_client=httpx.Client(transport=httpx.HTTPTransport(retries=0)))
        self.reset_async()

    def reset_async(self) -> None:
        from groq import AsyncGroq

        self._async = AsyncGroq(api_key=self.api_key, max_retries=0,
                                http_client=httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(retries=0)))

    def is_available(self) -> bool:
        return self.ready_at <= time.monotonic()


class GroqKeyPool:
    """Round-robin over the keys, skipping keys that are rate-limited."""

    def __init__(self, api_keys: list[str]) -> None:
        if not api_keys:
            raise ValueError("GroqKeyPool requires at least one API key")
        self._keys = [_Key(k) for k in api_keys]
        self._next = 0
        self._lock = threading.Lock()   # the summarizer calls from several threads

    def __len__(self) -> int:
        return len(self._keys)

    def best_entry(self) -> _Key:
        """The next ready key in turn, or the one ready soonest when all are limited."""
        now = time.monotonic()
        with self._lock:
            for step in range(len(self._keys)):
                i = (self._next + step) % len(self._keys)
                if self._keys[i].ready_at <= now:
                    self._next = i + 1
                    return self._keys[i]
            return min(self._keys, key=lambda k: k.ready_at)

    # The summarizer still calls it by this name.
    next_entry = best_entry

    def mark_limited(self, api_key: str, seconds: float) -> None:
        with self._lock:
            for k in self._keys:
                if k.api_key == api_key:
                    k.ready_at = time.monotonic() + seconds
        logger.warning("Key ...%s limited for %.0fs | ready %d/%d",
                       api_key[-6:], seconds, self.available_count(), len(self._keys))

    def soonest_wait(self) -> float:
        """Seconds until a key is ready; 0 if one is ready now."""
        now = time.monotonic()
        with self._lock:
            return max(0.0, min(k.ready_at for k in self._keys) - now)

    def available_count(self) -> int:
        now = time.monotonic()
        with self._lock:
            return sum(1 for k in self._keys if k.ready_at <= now)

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
    for round_no in range(2):
        for _ in range(len(pool)):
            entry = pool.best_entry()
            if not entry.is_available():
                break
            call = {"model": settings.groq_model, "temperature": settings.groq_temperature, **kwargs}
            try:
                return entry._sync.chat.completions.create(**call, max_tokens=max_tokens, messages=messages)
            except Exception as exc:
                if not _is_rate_limit_error(exc):
                    raise
                pool.mark_limited(entry.api_key, _retry_after_seconds(exc) or 60.0)
        wait = pool.soonest_wait()
        if round_no == 1 or wait > _MAX_SLEEP_S:
            raise PoolExhaustedError(wait)
        logger.warning("All %d Groq keys limited; sleeping %.1fs once", len(pool), wait)
        time.sleep(wait + 0.5)


def helper_chat(messages: list[dict], max_tokens: int, **kwargs) -> str:
    """One helper-model call on the key pool; returns the reply text."""
    resp = _sync_pool_call(get_settings(), messages, max_tokens, **{**helper_model_kwargs(), **kwargs})
    return resp.choices[0].message.content or ""


def answer_with_usage(
    question: str,
    contexts: list[RetrievedChunk],
    *,
    synthesis_mode: bool = False,
    deep_mode: bool = False,
    conversation_history: list[dict] | None = None,
    repo_map: str | None = None,
) -> tuple[str, dict]:
    settings = get_settings()
    if not settings.groq_key_list:
        raise RuntimeError("GROQ_API_KEY / GROQ_API_KEYS is not configured")
    if not _has_sufficient_context(question, contexts, synthesis_mode):
        return _INSUFFICIENT_CONTEXT_MESSAGE, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    messages, max_tokens = _build_messages(
        question, contexts, synthesis_mode, settings,
        conversation_history, deep_mode=deep_mode, repo_map=repo_map,
    )
    resp = _sync_pool_call(settings, messages, max_tokens)
    usage = {}
    for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
        usage[name] = getattr(resp.usage, name, 0) or 0
    finish_reason = getattr(resp.choices[0], "finish_reason", None)
    text = fix_citations(resp.choices[0].message.content or "", context_sources(contexts))
    if finish_reason == "length":
        logger.warning("Answer hit max_tokens=%d (finish_reason=length)", max_tokens)
        text += truncation_note(finish_reason)
    return text, usage


async def astream_answer(
    question: str,
    contexts: list[RetrievedChunk],
    *,
    synthesis_mode: bool = False,
    deep_mode: bool = False,
    conversation_history: list[dict] | None = None,
    repo_map: str | None = None,
) -> AsyncIterator[str]:
    """Yield answer tokens. Moves to the next key on a 429 only before the first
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
        conversation_history, deep_mode=deep_mode, repo_map=repo_map,
    )
    pool = get_pool()
    tokens = 0
    for _ in range(len(pool) + 1):
        entry = pool.best_entry()
        if not entry.is_available():
            raise PoolExhaustedError(pool.soonest_wait())
        try:
            stream = await entry._async.chat.completions.create(
                model=settings.groq_model, temperature=settings.groq_temperature,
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
            pool.mark_limited(entry.api_key, _retry_after_seconds(exc) or 60.0)
    raise PoolExhaustedError(pool.soonest_wait())
