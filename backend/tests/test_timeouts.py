"""Every external call must be bounded so a request ends with an answer or an error."""

import io
import json
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from app.llm import groq_client
from app.retrieval import embedder


# ─── Query embedding budget ──────────────────────────────────────────────────

def test_query_embedding_gives_up_within_budget(monkeypatch):
    attempts, slept = [], []

    def always_429(req, timeout):
        attempts.append(timeout)
        raise HTTPError(req.full_url, 429, "Too Many Requests", {"Retry-After": "0"}, io.BytesIO(b""))

    monkeypatch.setattr(embedder.request, "urlopen", always_429)
    monkeypatch.setattr(embedder.time, "sleep", lambda s: slept.append(s))
    api = embedder._ApiEmbedder(model_name="m", url="https://example.invalid", api_key="k", timeout_s=120)
    monkeypatch.setattr(embedder, "_get_model", lambda: (api, "api:m"))

    with pytest.raises(Exception):
        embedder.embed_query("how does auth work?")
    assert len(attempts) <= 3, f"{len(attempts)} attempts"
    assert sum(slept) <= 20, f"slept {sum(slept)}s"
    assert max(attempts) <= 20, f"per-attempt timeout {max(attempts)}s"


def test_embed_queries_sends_only_uncached_texts_in_one_request(monkeypatch):
    sent = []

    def fake_urlopen(req, timeout):
        texts = json.loads(req.data)["input"]
        sent.append(texts)
        data = [{"index": i, "embedding": [float(len(t))]} for i, t in enumerate(texts)]
        return io.BytesIO(json.dumps({"data": data}).encode())

    monkeypatch.setattr(embedder.request, "urlopen", fake_urlopen)
    api = embedder._ApiEmbedder(model_name="m", url="https://example.invalid", api_key="k", timeout_s=120)
    monkeypatch.setattr(embedder, "_get_model", lambda: (api, "api:m"))
    monkeypatch.setattr(embedder, "_query_cache", {"bb": [99.0]})

    out = embedder.embed_queries(["a", "bb", "cccc"])
    assert sent == [["a", "cccc"]]
    assert out == [[1.0], [99.0], [4.0]]


# ─── Sync Groq helper must not sleep for minutes ─────────────────────────────

def test_helper_chat_fails_fast_when_all_keys_cool_for_long(monkeypatch):
    pool = groq_client.GroqKeyPool(["k1", "k2"])
    for key in ("k1", "k2"):
        pool.mark_limited("m", key, 1_000)
    monkeypatch.setattr(groq_client, "get_pool", lambda: pool)
    monkeypatch.setattr(groq_client.time, "sleep", lambda s: pytest.fail(f"slept {s:.0f}s"))
    settings = SimpleNamespace(groq_helper_model="m", groq_helper_reasoning_effort="")
    monkeypatch.setattr(groq_client, "get_settings", lambda: settings)
    with pytest.raises(groq_client.PoolExhaustedError):
        groq_client.helper_chat([{"role": "user", "content": "hi"}], 10)


def test_a_rate_limit_counts_for_one_model_only():
    pool = groq_client.GroqKeyPool(["k1", "k2"])
    pool.mark_limited("big", "k1", 1_000)
    assert (pool.available_count("big"), pool.available_count("small")) == (1, 2)
    assert pool.best_entry("big").api_key == pool.best_entry("big").api_key == "k2"
    assert {pool.best_entry("small").api_key, pool.best_entry("small").api_key} == {"k1", "k2"}
    pool.mark_limited("big", "k2", 500)
    assert 499 < pool.soonest_wait("big") <= 500.001 and pool.soonest_wait("small") == 0
    assert pool.best_entry("big").api_key == "k2"       # the one ready soonest
