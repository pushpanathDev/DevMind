"""Long multi-part questions are searched one part at a time (2026-10-30).

A 120-word question asking to trace compile -> loop -> node -> state update ->
checkpoint -> resume was searched as one query; the hits were a mix
(StateGraph schema, ExecutionInfo, BaseStore.get) and most stages had no code.
"""


from app.domain import RetrievedChunk
from app.llm import groq_client
from app.retrieval import query_rewriter
from app.services import query_service, symbol_lookup

LONG = " ".join(["Trace compile, the run loop, node calls, state updates and checkpoint saving."] * 4)


class _Chat:
    def __init__(self, reply=None, error=None):
        self.prompts = []
        self.reply = reply
        self.error = error

    def __call__(self, messages, max_tokens, **kw):
        self.prompts.append(messages[0]["content"])
        if self.error:
            raise self.error
        return self.reply


def _chunk(cid, path="a.py"):
    return RetrievedChunk(id=cid, file_path=path, start_line=1, end_line=2, language="python",
                          symbol=cid, kind="function", code="def f(): ...", score=1.0, chunk_type="code")


def test_decompose_parses_the_parts(monkeypatch):
    chat = _Chat(reply='Sure: {"queries": ["compile the graph into a runnable", "main loop that runs each step", '
                       '"compile the graph into a runnable", "save a checkpoint after a step"]}')
    monkeypatch.setattr(groq_client, "helper_chat", chat)
    assert query_rewriter.decompose(LONG) == [
        "compile the graph into a runnable", "main loop that runs each step", "save a checkpoint after a step"]
    assert "never invent" in chat.prompts[0]


def test_decompose_failure_means_one_search(monkeypatch):
    monkeypatch.setattr(groq_client, "helper_chat", _Chat(error=RuntimeError("down")))
    assert query_rewriter.decompose(LONG) == []
    monkeypatch.setattr(groq_client, "helper_chat", _Chat(reply='{"queries": ["only one"]}'))
    assert query_rewriter.decompose(LONG) == []


def test_every_part_keeps_its_best_hits(monkeypatch):
    embedded = []
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: embedded.append(texts))

    def fake(repo_id, q, final_k=None, *a, timings=None, rerank=True):
        return [_chunk(f"{q}-{i}") for i in range(final_k)]

    monkeypatch.setattr(query_service.hybrid, "retrieve", fake)
    monkeypatch.setattr(query_service.hybrid, "_rerank_scores", lambda q, c: None)
    out = query_service._per_part_retrieve("r", LONG, ["compile", "loop", "checkpoint"], final_k=6, timings={})
    assert [c.id for c in out[:3]] == ["compile-0", "loop-0", "checkpoint-0"], "round-robin: each part's best first"
    assert len(out) == 6
    assert embedded == [[LONG, "compile", "loop", "checkpoint"]], "one embedding request before the searches"


def test_failed_parts_fall_back_to_the_whole_question(monkeypatch):
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: None)

    def fake(repo_id, q, final_k=None, *a, timings=None, rerank=True):
        if q != LONG:
            raise RuntimeError("embedding API 429")
        return [_chunk("whole")]

    monkeypatch.setattr(query_service.hybrid, "retrieve", fake)
    assert [c.id for c in query_service._per_part_retrieve("r", LONG, ["a", "b"], final_k=4, timings={})] == ["whole"]


def _route(monkeypatch, question):
    split = []
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(query_rewriter, "decompose", lambda q: split.append(q) or ["part one", "part two"])
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: None)
    monkeypatch.setattr(query_service.hybrid, "retrieve",
                        lambda repo_id, q, final_k=None, *a, timings=None, rerank=True:
                        [_chunk(q, path=f"{q}.py")])
    monkeypatch.setattr(query_service.hybrid, "_rerank_scores", lambda q, c: None)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: [])
    monkeypatch.setattr(query_service, "stitch_context", lambda chunks, repo_id: chunks)
    out = query_service.retrieve("r", question)
    return split, out


def test_long_questions_are_split(monkeypatch):
    split, out = _route(monkeypatch, LONG)
    assert split == [LONG] and {c.id for c in out} >= {"part one", "part two"}


def test_ordinary_questions_are_not_split(monkeypatch):
    split, _ = _route(monkeypatch, "Which function saves the checkpoint during a run?")
    assert split == []
