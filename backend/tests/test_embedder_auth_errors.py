"""Jina 401/402/403 (bad key, no credit) must not be retried, must be logged
with Jina's error body, and must reach the user as a clear message."""

import io
import json
import logging
from urllib.error import HTTPError

import pytest

from app.retrieval import embedder
from app.user_errors import UserFacingError, friendly_error

BALANCE_BODY = json.dumps({
    "detail": "Insufficient account balance. Top up your account at https://jina.ai/api-dashboard/key-manager.",
    "code": "AUTHZ_INSUFFICIENT_BALANCE",
}).encode()


def _api(monkeypatch, status, body):
    calls = []

    def reject(req, timeout):
        calls.append(1)
        raise HTTPError(req.full_url, status, "Forbidden", {}, io.BytesIO(body))

    monkeypatch.setattr(embedder.request, "urlopen", reject)
    monkeypatch.setattr(embedder.time, "sleep", lambda s: pytest.fail("must not back off on auth errors"))
    api = embedder._ApiEmbedder(model_name="m", url="https://example.invalid", api_key="k", timeout_s=10)
    monkeypatch.setattr(embedder, "_get_model", lambda: (api, "api:m"))
    return calls


def test_query_embedding_out_of_credit(monkeypatch, caplog):
    calls = _api(monkeypatch, 403, BALANCE_BODY)
    with caplog.at_level(logging.ERROR, logger="devmind.retrieval.embedder"):
        with pytest.raises(UserFacingError) as info:
            embedder.embed_query("q")
    assert len(calls) == 1
    message = friendly_error(info.value)
    assert "rejected" in message and ("credit" in message or "quota" in message)
    assert "AUTHZ_INSUFFICIENT_BALANCE" in caplog.text        # Jina's body is logged


@pytest.mark.parametrize("status", [401, 402, 403])
def test_auth_errors_are_not_retried(monkeypatch, status):
    calls = _api(monkeypatch, status, b'{"detail": "Invalid API key"}')
    with pytest.raises(UserFacingError):
        embedder.embed_query("q")
    assert len(calls) == 1


def test_ingestion_stops_at_first_auth_error(monkeypatch):
    calls = _api(monkeypatch, 403, BALANCE_BODY)
    with pytest.raises(UserFacingError):
        embedder.embed_texts(["a"] * 300)   # 3 batches
    assert len(calls) == 1, "should not keep calling the API batch after batch"


def test_failed_batch_stops_the_index(monkeypatch):
    calls = []

    class FakeModel:
        def encode(self, texts, batch_label=""):
            calls.append(batch_label)
            if len(calls) == 2:
                raise TimeoutError("timed out")
            return [[0.0]] * len(texts)

    monkeypatch.setattr(embedder, "_get_model", lambda: (FakeModel(), "api:m"))
    with pytest.raises(UserFacingError, match="batch 2 of 3"):
        embedder.embed_texts(["a"] * 300)   # 3 batches
    assert len(calls) == 2


def test_wait_seconds_caps_retry_after():
    limited = HTTPError("https://example.invalid", 429, "Too Many", {"Retry-After": "500"}, None)
    assert embedder._wait_seconds(0, limited) == 60
    for attempt in range(4):
        assert embedder._wait_seconds(attempt, TimeoutError()) == 5 * 2 ** attempt
