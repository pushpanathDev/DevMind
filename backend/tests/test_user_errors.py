"""Users see short, readable errors; raw exception text stays in the logs."""

import asyncio

import pytest

from app.retrieval import embedder
from app.services import query_service


def test_query_embedding_timeout_budget_and_message(monkeypatch):
    attempts, slept = [], []

    def slow(req, timeout):
        attempts.append(timeout)
        raise TimeoutError("The read operation timed out")

    monkeypatch.setattr(embedder.request, "urlopen", slow)
    monkeypatch.setattr(embedder.time, "sleep", lambda s: slept.append(s))
    api = embedder._ApiEmbedder(model_name="m", url="https://example.invalid", api_key="k", timeout_s=120)
    monkeypatch.setattr(embedder, "_get_model", lambda: (api, "api:m"))

    with pytest.raises(RuntimeError) as info:
        embedder.embed_query("q")
    assert "didn't respond in time" in str(info.value)
    assert "read operation" not in str(info.value)
    assert len(attempts) >= 2, "should retry at least once within a 30 s budget"
    assert max(attempts) <= 12
    assert sum(slept) <= 30


def _events(agen):
    async def collect():
        return [e async for e in agen]
    return asyncio.run(collect())


def _raise_timeout(*args, **kwargs):
    raise TimeoutError("The read operation timed out")


def test_rag_stream_error_is_friendly(monkeypatch):
    monkeypatch.setattr(query_service, "retrieve", _raise_timeout)
    events = _events(query_service.astream_answer_question("r", "q"))
    error = [e for e in events if e["type"] == "error"][0]["content"]
    assert "read operation" not in error and "took too long" in error
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize("exc, expected", [
    (TimeoutError("The read operation timed out"), "took too long"),
    (type("E", (Exception,), {"status_code": 429})("Error code: 429"), "rate-limited"),
    (type("E", (Exception,), {"status_code": 413})("Request too large"), "too large"),
    (ConnectionError("connection refused"), "reach"),
    (KeyError("weird internal thing"), "Something went wrong"),
])
def test_friendly_error_mapping(exc, expected):
    from app.user_errors import friendly_error
    message = friendly_error(exc)
    assert expected in message
    assert "weird internal" not in message and "Error code" not in message
