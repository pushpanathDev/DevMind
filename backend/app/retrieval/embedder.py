"""Embeddings from an OpenAI-compatible embeddings API (Jina)."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from urllib.error import HTTPError
from urllib import request

from ..config import get_settings
from ..user_errors import UserFacingError

logger = logging.getLogger("devmind.retrieval.embedder")

_API_MAX_RETRIES = 4   # waits of 5, 10, 20 and 40 s
_MAX_WAIT_S = 60       # a large Retry-After must not outlast the 120 s retrieval timeout
_API_RETRYABLE_STATUS_CODES = {429, 503}
_API_AUTH_STATUS_CODES = {401, 402, 403}   # bad key / no credit: retrying cannot help


class EmbeddingAuthError(UserFacingError):
    """The embeddings API rejected the key (invalid, or the account is out of credit)."""


def _error_body(exc: HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", errors="replace")[:1000]
    except Exception:  # noqa: BLE001
        return ""


def _auth_error(body: str) -> EmbeddingAuthError:
    if "balance" in body.lower() or "quota" in body.lower():
        detail = "the account has run out of credit (quota used up)"
    else:
        detail = "the key is invalid or has no quota left"
    return EmbeddingAuthError(
        f"The embedding service rejected the API key: {detail}. "
        "An admin needs to top up the account or set a new EMBEDDING_API_KEY."
    )


def _wait_seconds(attempt: int, exc: OSError) -> int:
    """Seconds before the next try: 5, 10, 20, 40, or Retry-After when that is longer (60 at most)."""
    wait = 5 * 2 ** attempt
    if isinstance(exc, HTTPError) and exc.headers:
        retry_after = exc.headers.get("Retry-After") or ""
        if retry_after.isdecimal():
            wait = max(wait, int(retry_after))
    return min(wait, _MAX_WAIT_S)


_API_BATCH_SIZE = 128

# A user is waiting for a query, so it gets fewer retries and a shorter timeout than ingestion.
_QUERY_MAX_RETRIES = 1
_QUERY_TIMEOUT_S = 12


@dataclass(frozen=True)
class _ApiEmbedder:
    model_name: str
    url: str
    api_key: str
    timeout_s: int

    def encode(
        self,
        texts: list[str],
        *,
        batch_label: str = "",
        max_retries: int = _API_MAX_RETRIES,
        timeout_s: float | None = None,
    ) -> list[list[float]]:
        """POST texts to the embeddings API, retrying on 429/503 and connection errors."""
        payload = json.dumps(
            {
                "model": self.model_name,
                "input": texts,
            }
        ).encode("utf-8")
        req = request.Request(
            self.url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        timeout = timeout_s or self.timeout_s
        label = f" ({batch_label})" if batch_label else ""

        for attempt in range(max_retries + 1):
            try:
                with request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                break
            except HTTPError as exc:
                if exc.code in _API_AUTH_STATUS_CODES:
                    body = _error_body(exc)
                    logger.error("Embedding API rejected the request%s: HTTP %d %s",
                                 label, exc.code, body)
                    raise _auth_error(body) from exc
                if exc.code not in _API_RETRYABLE_STATUS_CODES:
                    logger.error("Embedding API HTTP %d%s: %s", exc.code, label, _error_body(exc))
                    raise
                if attempt == max_retries:
                    raise
                wait = _wait_seconds(attempt, exc)
                logger.warning("Embedding API HTTP %d%s; retry %d/%d in %ds",
                               exc.code, label, attempt + 1, max_retries, wait)
                time.sleep(wait)
            except OSError as exc:   # connection errors and timeouts
                if attempt == max_retries:
                    raise
                wait = _wait_seconds(attempt, exc)
                logger.warning("Embedding API connection error%s; retry %d/%d in %ds: %s",
                               label, attempt + 1, max_retries, wait, exc)
                time.sleep(wait)

        data = body.get("data")
        if not isinstance(data, list):
            raise RuntimeError("Embedding API response missing 'data' list")

        # The API may return the vectors out of order.
        vectors = []
        for item in sorted(data, key=lambda item: item.get("index", 0)):
            vectors.append(item["embedding"])
        return vectors


@lru_cache
def _get_model():
    settings = get_settings()
    if not settings.embedding_api_url or not settings.embedding_api_key:
        raise RuntimeError("Embeddings need EMBEDDING_API_URL and EMBEDDING_API_KEY")
    model = _ApiEmbedder(
        model_name=settings.embedding_model,
        url=settings.embedding_api_url,
        api_key=settings.embedding_api_key,
        timeout_s=settings.embedding_api_timeout_s,
    )
    logger.info("Using embedding API: %s", settings.embedding_api_url)
    return model, f"api:{settings.embedding_model}"


def embed_texts(texts: list[str], on_batch=None) -> list[list[float]]:
    """Embed a list of code/document strings, one vector per text.

    on_batch(done, total) is called after each batch with the number of texts embedded so far.

    Raises UserFacingError when a batch still fails after its retries, so a
    repo is never indexed with chunks missing.
    """
    if not texts:
        return []

    model, _ = _get_model()

    vectors: list[list[float]] = []
    total = len(texts)
    total_batches = (total + _API_BATCH_SIZE - 1) // _API_BATCH_SIZE
    _LOG_EVERY = 10
    batch_start_time = time.perf_counter()
    for batch_idx, start in enumerate(range(0, total, _API_BATCH_SIZE)):
        batch_num = batch_idx + 1
        end = min(start + _API_BATCH_SIZE, total)
        label = f"batch {batch_num}/{total_batches}, texts {start+1}–{end}/{total}"
        if batch_num == 1 or batch_num % _LOG_EVERY == 0 or batch_num == total_batches:
            elapsed = time.perf_counter() - batch_start_time
            logger.info("Embedding %s (%.1fs elapsed)", label, elapsed)
        try:
            batch_vectors = model.encode(texts[start:end], batch_label=label)
            vectors.extend(batch_vectors)
        except EmbeddingAuthError:
            raise  # its message already tells the user what to fix
        except Exception as exc:
            logger.warning("Embedding batch %d/%d failed: %s", batch_num, total_batches, exc)
            raise UserFacingError(
                f"Embedding failed at batch {batch_num} of {total_batches} "
                "(the embedding service is rate-limited or not responding). "
                "Wait a minute and re-index."
            ) from exc
        if on_batch is not None:
            on_batch(len(vectors), total)
    return vectors


_QUERY_CACHE_SIZE = 256
# Query text -> vector, oldest first. Only successful embeddings are stored.
_query_cache: dict[str, list[float]] = {}


def embed_query(text: str) -> list[float]:
    """Embed a single query string (cached: the same question is often embedded
    more than once per request, e.g. by flow expansion).
    """
    return embed_queries([text])[0]


def embed_queries(texts: list[str]) -> list[list[float]]:
    """Embed query strings; the ones not in the cache go out in one request."""
    found: dict[str, list[float]] = {}
    missing: list[str] = []
    for text in texts:
        vec = _query_cache.get(text)
        if vec is not None:
            found[text] = vec
        elif text not in missing:
            missing.append(text)
    if missing:
        for text, vec in zip(missing, _embed_uncached(missing)):
            found[text] = vec
            if len(_query_cache) >= _QUERY_CACHE_SIZE:
                _query_cache.pop(next(iter(_query_cache)), None)   # drop the oldest
            _query_cache[text] = vec
    out = []
    for text in texts:
        out.append(list(found[text]))
    return out


def _embed_uncached(texts: list[str]) -> list[list[float]]:
    model, _ = _get_model()
    try:
        return model.encode(
            texts,
            max_retries=_QUERY_MAX_RETRIES,
            timeout_s=_QUERY_TIMEOUT_S,
        )
    except HTTPError as exc:
        if exc.code == 429:
            raise UserFacingError(
                "The embedding service is rate-limited right now. "
                "Please try again in a minute."
            ) from exc
        raise
    except OSError as exc:  # includes socket timeouts and connection errors
        raise UserFacingError(
            "The embedding service didn't respond in time. Please try again in a minute."
        ) from exc
