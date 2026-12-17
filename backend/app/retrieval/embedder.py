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

_API_MAX_RETRIES = 6
_API_RETRYABLE_STATUS_CODES = {429, 503}
_API_AUTH_STATUS_CODES = {401, 402, 403}   # bad key / no credit: retrying cannot help


class EmbeddingAuthError(UserFacingError):
    """The embeddings API rejected the key (invalid, or the account is out of credit)."""


def _error_body(exc: HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", errors="replace")[:1000]
    except Exception:  # noqa: BLE001
        return ""


def _auth_error(status: int, body: str) -> EmbeddingAuthError:
    if "balance" in body.lower() or "quota" in body.lower():
        detail = "the account has run out of credit (quota used up)"
    else:
        detail = "the key is invalid or has no quota left"
    return EmbeddingAuthError(
        f"The embedding service rejected the API key: {detail}. "
        "An admin needs to top up the account or set a new EMBEDDING_API_KEY."
    )
_API_BATCH_SIZE = 128
_API_BATCH_DELAY_SECONDS = 0
_API_POST_RATE_LIMIT_DELAY = 60  # extra cooldown after any 429 to let the TPM window reset

# Query-time limits: a user is waiting, so give up quickly instead of backing
# off for minutes like ingestion does.
_QUERY_MAX_RETRIES = 2
_QUERY_TIMEOUT_S = 12
_QUERY_BUDGET_S = 30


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
        budget_s: float | None = None,
    ) -> list[list[float]]:
        """POST texts to the embeddings API, retrying on 429/503 and connection errors.

        budget_s caps the total time (requests + back-off); when the next wait
        would exceed it, the last error is raised.
        """
        deadline = time.monotonic() + budget_s if budget_s else None
        per_try = timeout_s or self.timeout_s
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
        def out_of_budget(delay: float) -> bool:
            return deadline is not None and time.monotonic() + delay >= deadline

        for attempt in range(max_retries + 1):
            timeout = per_try
            if deadline is not None:
                timeout = max(1.0, min(per_try, deadline - time.monotonic()))
            try:
                with request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                break
            except HTTPError as exc:
                if exc.code in _API_AUTH_STATUS_CODES:
                    body = _error_body(exc)
                    logger.error(
                        "Embedding API rejected the request%s: HTTP %d %s",
                        f" ({batch_label})" if batch_label else "", exc.code, body,
                    )
                    raise _auth_error(exc.code, body) from exc
                if exc.code not in _API_RETRYABLE_STATUS_CODES:
                    logger.error("Embedding API HTTP %d: %s", exc.code, _error_body(exc))
                    raise
                if attempt >= max_retries:
                    raise
                # Respect Retry-After header if present (Jina sends it on 429)
                try:
                    retry_after = int(exc.headers.get("Retry-After") or 0)
                except (ValueError, AttributeError):
                    retry_after = 0
                delay = max(retry_after, 5 * (2 ** attempt))
                if out_of_budget(delay):
                    raise
                logger.warning(
                    "Embedding API HTTP %d%s; retry %d/%d in %ds",
                    exc.code,
                    f" ({batch_label})" if batch_label else "",
                    attempt + 1,
                    max_retries,
                    delay,
                )
                exc.close()
                if exc.code == 429:
                    logger.info("embedding 429, waiting %ds", delay)
                time.sleep(delay)
            except OSError as exc:
                delay = 5 * (2 ** attempt)
                if attempt >= max_retries or out_of_budget(delay):
                    raise
                logger.warning(
                    "Embedding API connection error%s; retry %d/%d in %ds: %s",
                    f" ({batch_label})" if batch_label else "",
                    attempt + 1,
                    max_retries,
                    delay,
                    exc,
                )
                time.sleep(delay)

        data = body.get("data")
        if not isinstance(data, list):
            raise RuntimeError("Embedding API response missing 'data' list")

        try:
            ordered = sorted(data, key=lambda item: item.get("index", 0))
            return [item["embedding"] for item in ordered]
        except Exception as exc:
            raise RuntimeError("Embedding API response missing embeddings") from exc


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


def embed_texts(texts: list[str]) -> list[list[float] | None]:
    """Embed a list of code/document strings.

    Returns a parallel list where each entry is either the embedding vector or
    None when that batch failed permanently after all retries. Callers must
    filter out None entries before writing to the vector store.
    """
    if not texts:
        return []

    model, _ = _get_model()

    vectors: list[list[float] | None] = []
    total = len(texts)
    total_batches = (total + _API_BATCH_SIZE - 1) // _API_BATCH_SIZE
    _LOG_EVERY = 10
    batch_start_time = time.perf_counter()
    rate_limited_recently = False
    for batch_idx, start in enumerate(range(0, total, _API_BATCH_SIZE)):
        if start and _API_BATCH_DELAY_SECONDS:
            time.sleep(_API_BATCH_DELAY_SECONDS)
        # After a 429 that exhausted retries, let the TPM window fully reset
        if rate_limited_recently:
            logger.info(
                "Post-rate-limit cooldown: sleeping %ds before next batch",
                _API_POST_RATE_LIMIT_DELAY,
            )
            time.sleep(_API_POST_RATE_LIMIT_DELAY)
            rate_limited_recently = False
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
            raise  # every later batch would fail the same way: stop the ingestion
        except HTTPError as exc:
            logger.warning(
                "Embedding batch %d/%d failed permanently (HTTP %d) — skipping %d texts",
                batch_num, total_batches, exc.code, end - start,
            )
            if exc.code == 429:
                rate_limited_recently = True
            try:
                exc.close()
            except Exception:
                pass
            vectors.extend([None] * (end - start))
        except Exception as exc:
            logger.warning(
                "Embedding batch %d/%d failed permanently — skipping %d texts: %s",
                batch_num, total_batches, end - start, exc,
            )
            vectors.extend([None] * (end - start))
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
    return [list(found[text]) for text in texts]


def _embed_uncached(texts: list[str]) -> list[list[float]]:
    model, _ = _get_model()
    try:
        return model.encode(
            texts,
            max_retries=_QUERY_MAX_RETRIES,
            timeout_s=_QUERY_TIMEOUT_S,
            budget_s=_QUERY_BUDGET_S,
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
