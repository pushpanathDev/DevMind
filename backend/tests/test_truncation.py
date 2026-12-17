"""Answers cut off by the token limit (or a dropped stream) must say so."""

import asyncio
from types import SimpleNamespace


from app.llm import groq_client
from app.retrieval import chunk_store
from app.services import query_service

CUT_OFF = "cut off"
ENDED_EARLY = "ended early"


def _chunk(text, finish=None):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text), finish_reason=finish)])


class _Stream:
    def __init__(self, chunks):
        self._chunks = list(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._chunks:
            raise StopAsyncIteration
        return self._chunks.pop(0)


def _fake_pool(chunks):
    async def create(**kwargs):
        return _Stream(chunks)

    entry = SimpleNamespace(
        api_key="k", is_available=lambda: True,
        _async=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))),
    )
    return SimpleNamespace(best_entry=lambda: entry, __len__=lambda self=None: 1,
                           mark_limited=lambda *a: None, available_count=lambda: 1)


class _OneKeyPool:
    def __init__(self, chunks):
        self.p = _fake_pool(chunks)

    def __len__(self):
        return 1

    def __getattr__(self, name):
        return getattr(self.p, name)


def _rag_answer(monkeypatch, chunks):
    monkeypatch.setattr(query_service, "retrieve", lambda *a, **k: [])
    monkeypatch.setattr(query_service, "_get_repo_map", lambda repo_id: None)
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(chunk_store, "load_records", lambda r: [])
    monkeypatch.setattr(groq_client, "_has_sufficient_context", lambda *a: True)
    monkeypatch.setattr(groq_client, "get_pool", lambda: _OneKeyPool(chunks))

    async def collect():
        return [e async for e in query_service.astream_answer_question("r", "q")]

    events = asyncio.run(collect())
    return "".join(e.get("text", "") for e in events if e["type"] == "token"), events


def test_rag_stream_cut_by_length_says_so(monkeypatch):
    text, events = _rag_answer(monkeypatch, [_chunk("The loop is run by "), _chunk("Pregel in", "length")])
    assert text.startswith("The loop is run by Pregel in")
    assert CUT_OFF in text[-200:]
    assert events[-1]["type"] == "done"


def test_rag_stream_without_finish_reason_says_it_ended_early(monkeypatch):
    text, _ = _rag_answer(monkeypatch, [_chunk("The loop is run by "), _chunk("Pregel in")])
    assert ENDED_EARLY in text[-200:]


def test_rag_stream_normal_finish_has_no_note(monkeypatch):
    text, _ = _rag_answer(monkeypatch, [_chunk("Done."), _chunk("", "stop")])
    assert text == "Done."


def test_sync_answer_cut_by_length_says_so(monkeypatch):
    resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Partial answer that stops"), finish_reason="length")],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    )
    monkeypatch.setattr(groq_client, "_has_sufficient_context", lambda *a: True)
    monkeypatch.setattr(groq_client, "_sync_pool_call", lambda *a, **k: resp)
    text, _ = groq_client.answer_with_usage("q", [])
    assert text.startswith("Partial answer that stops") and CUT_OFF in text
