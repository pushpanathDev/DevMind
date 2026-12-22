"""Agent graph with a scripted model and fake chunks; no network."""

from types import SimpleNamespace

import groq
import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent import graph, tools
from app.domain import RetrievedChunk
from app.llm import groq_client
from app.retrieval import chunk_store

APP = "src/app.py"
UTIL = "src/util.py"


def _code(symbol, count):
    """count lines: the def line, then numbered lines."""
    lines = [f"def {symbol}():"]
    for n in range(1, count):
        lines.append(f"    x{n} = {n}")
    return "\n".join(lines)


def _record(i, path, start, end, symbol):
    return {"id": str(i), "file_path": path, "start_line": start, "end_line": end, "symbol": symbol,
            "kind": "function", "language": "python", "chunk_type": "code", "code": _code(symbol, end - start + 1)}


RECORDS = [
    _record(1, APP, 1, 9, "run"),
    _record(2, APP, 10, 60, "Box"),
    _record(3, APP, 20, 25, "Box.size"),
    _record(4, UTIL, 20, 29, "clean"),
    _record(5, UTIL, 30, 39, "load"),
    _record(6, UTIL, 40, 49, "save"),
    _record(7, UTIL, 50, 59, "drop"),
]


class FakeModel:
    """Returns the scripted replies in order (raises errors) and keeps what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.received = []

    def invoke(self, messages):
        self.received.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _call(call_id, name, **args):
    return AIMessage("", tool_calls=[{"id": call_id, "name": name, "args": args}])


def _api_error(kind, status, headers=None):
    response = httpx.Response(status, headers=headers, request=httpx.Request("POST", "https://example.invalid"))
    return kind("failed", response=response, body=None)


def _tool_texts(messages):
    texts = []
    for m in messages:
        if isinstance(m, ToolMessage):
            texts.append(m.content)
    return texts


def _ids(chunks):
    ids = []
    for c in chunks:
        ids.append(c.id)
    return ids


@pytest.fixture
def run(monkeypatch):
    """run(replies) -> (result, model, queries that really reached grep_exact)."""
    ran = []

    def fake_grep(repo_id, text):
        ran.append((repo_id, text))
        return f"{UTIL}:20  {text}\nline two\nline three\nline four"

    monkeypatch.setattr(tools, "grep_exact", fake_grep)
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)

    def start(replies):
        model = FakeModel(replies)
        monkeypatch.setattr(graph, "make_planner", lambda bound: model)
        initial = [RetrievedChunk.from_record(RECORDS[0], source="dense")]
        return graph.run_agent("r", "Who cleans?", initial), model, ran

    return start


def test_planner_sees_the_retrieved_chunks_then_the_tool_result(run):
    result, model, ran = run([_call("a", "grep_exact", text="x"), AIMessage("DONE")])
    first, second = model.received
    assert isinstance(first[0], SystemMessage)
    assert "Who cleans?" in first[1].content and "src/app.py:1-9  run\ndef run():\n    x1 = 1" in first[1].content
    assert second[:2] == first                      # same conversation, not a new prompt
    assert second[2].tool_calls[0]["id"] == "a"
    assert _tool_texts(second) == ["src/util.py:20  x\nline two\nline three\nline four"]
    assert ran == [("r", "x")]                      # repo_id comes from the wrapper


def test_stops_when_the_planner_answers_without_tools(run):
    result, model, _ = run([AIMessage("DONE")])
    assert (result.stopped, result.steps, len(model.received)) == ("done", [], 1)
    assert _ids(result.contexts) == ["1"]


def test_steps_are_reported(run):
    result, _, _ = run([_call("a", "grep_exact", text="x"), AIMessage("DONE")])
    step = result.steps[0]
    assert step["tool"] == "grep_exact" and step["arguments"] == {"text": "x"}
    assert step["result"] == "src/util.py:20  x" and step["seconds"] >= 0


def test_stops_at_max_steps(run):
    replies = []
    for i in range(graph.MAX_STEPS + 3):
        replies.append(_call(f"c{i}", "grep_exact", text=f"t{i}"))
    result, _, ran = run(replies)
    assert result.stopped == "max_steps"
    assert len(result.steps) == len(ran) == graph.MAX_STEPS


def test_stops_on_timeout_and_keeps_the_evidence(run, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(graph, "time", SimpleNamespace(monotonic=lambda: clock.now))

    def slow_grep(repo_id, text):
        clock.now += graph.AGENT_TIMEOUT_S
        return f"{UTIL}:20  {text}"

    monkeypatch.setattr(tools, "grep_exact", slow_grep)
    result, _, _ = run([_call("a", "grep_exact", text="x"), _call("b", "grep_exact", text="y")])
    assert result.stopped == "timeout"
    assert len(result.steps) == 1
    assert _ids(result.contexts) == ["1", "4"]


def test_api_error_ends_the_run_and_keeps_the_evidence(run, caplog):
    error = _api_error(groq.BadRequestError, 400)
    result, _, _ = run([_call("a", "grep_exact", text="x"), error])
    assert result.stopped == "model_error"
    assert len(result.steps) == 1
    assert _ids(result.contexts) == ["1", "4"]
    assert "BadRequestError" in caplog.text and "failed" not in caplog.text


def test_no_ready_key_ends_the_run_and_keeps_the_evidence(run):
    result, _, _ = run([_call("a", "grep_exact", text="x"), groq_client.PoolExhaustedError(30)])
    assert result.stopped == "rate_limited"
    assert len(result.steps) == 1
    assert _ids(result.contexts) == ["1", "4"]


def test_other_errors_are_raised(run):
    with pytest.raises(ValueError):
        run([ValueError("bug")])


# ─── Planner keys ──────────────────────────────────────────────────────────────

@pytest.fixture
def planner(monkeypatch):
    """planner(limited keys) -> (planner, pool, keys used); the pool has k1 and k2."""
    def start(limited):
        pool = groq_client.GroqKeyPool(["k1", "k2"])
        used = []

        class FakeGroq:
            def __init__(self, api_key, **kwargs):
                self.key = api_key

            def bind_tools(self, bound):
                return self

            def invoke(self, messages):
                used.append(self.key)
                if self.key in limited:
                    raise _api_error(groq.RateLimitError, 429, {"retry-after": "100"})
                return AIMessage("DONE")

        monkeypatch.setattr(graph, "get_pool", lambda: pool)
        monkeypatch.setattr(graph, "ChatGroq", FakeGroq)
        monkeypatch.setattr(groq_client.time, "sleep", lambda s: pytest.fail("slept"))
        return graph.make_planner([]), pool, used

    return start


def test_a_429_moves_to_the_next_key(planner):
    model, pool, used = planner(["k1"])
    assert model.invoke([HumanMessage("q")]).content == "DONE"
    assert used == ["k1", "k2"]
    assert pool.available_count() == 1
    model.invoke([HumanMessage("q")])
    assert used == ["k1", "k2", "k2"]               # the limited key is skipped


def test_no_ready_key_raises_pool_exhausted(planner):
    model, _, used = planner(["k1", "k2"])
    for _ in range(2):
        with pytest.raises(groq_client.PoolExhaustedError):
            model.invoke([HumanMessage("q")])
    assert used == ["k1", "k2"]                     # each key once, then none


def test_every_tool_argument_is_described():
    for tool in graph.make_tools("r"):
        for name, field in tool.args.items():
            assert field["description"], f"{tool.name}.{name}"
        if tool.name == "read_lines":
            assert list(tool.args) == ["path", "line_start", "line_end"]


def test_repeated_call_is_not_run_again(run):
    result, model, ran = run([
        _call("a", "grep_exact", text="x"), _call("b", "grep_exact", text="x"), AIMessage("DONE"),
    ])
    assert len(ran) == 1
    assert _tool_texts(model.received[2])[1] == graph.REPEATED
    assert result.steps[1]["result"] == graph.REPEATED


def test_repeated_call_in_the_same_reply_runs_once(run):
    both = AIMessage("", tool_calls=[
        {"id": "a", "name": "grep_exact", "args": {"text": "x"}},
        {"id": "b", "name": "grep_exact", "args": {"text": "x"}},
    ])
    result, _, ran = run([both, AIMessage("DONE")])
    assert len(ran) == 1
    assert result.steps[1]["result"] == graph.REPEATED


def test_trim_shortens_all_but_the_last_two_results():
    long = "1\n2\n3\n4\n5"
    messages = [SystemMessage("s"), HumanMessage("q")]
    for i in range(4):
        messages.append(_call(f"c{i}", "grep_exact", text=str(i)))
        messages.append(ToolMessage(long, tool_call_id=f"c{i}", name="grep_exact"))
    out = graph.trim(messages)
    short = "1\n2\n3\n[earlier result shortened]"
    assert _tool_texts(out) == [short, short, long, long]
    assert len(out) == len(messages) and out[:3] == messages[:3]
    assert _tool_texts(messages) == [long] * 4      # the state is unchanged


def test_trim_does_not_count_repeated_calls():
    long = "1\n2\n3\n4\n5"
    messages = []
    for i, text in enumerate([long, long, long, graph.REPEATED, graph.REPEATED]):
        messages.append(ToolMessage(text, tool_call_id=str(i), name="grep_exact"))
    short = "1\n2\n3\n[earlier result shortened]"
    assert _tool_texts(graph.trim(messages)) == [short, long, long, graph.REPEATED, graph.REPEATED]


# ─── Evidence ──────────────────────────────────────────────────────────────────

def _evidence(monkeypatch, initial, *results):
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    messages = []
    for i, (name, text) in enumerate(results):
        messages.append(ToolMessage(text, tool_call_id=str(i), name=name))
    return _ids(graph.collect_evidence("r", initial, messages))


def test_evidence_follows_the_initial_chunks_without_duplicates(monkeypatch):
    initial = [RetrievedChunk.from_record(RECORDS[3]), RetrievedChunk.from_record(RECORDS[0])]
    ids = _evidence(monkeypatch, initial,
                    ("callers_of", f"{UTIL}:22  clean  x()\n{UTIL}:33  load  x()"),
                    ("find_symbol", f"{UTIL}:30-39  load\ndef load():"))
    assert ids == ["4", "1", "5"]


def test_evidence_reads_every_result_format(monkeypatch):
    # A single line takes the smallest chunk around it: Box.size, not Box.
    assert _evidence(monkeypatch, [], ("grep_exact", f"{APP}:21  x = 1")) == ["3"]
    assert _evidence(monkeypatch, [], ("search_code", f"{APP}:10-60  Box\nclass Box:")) == ["2"]
    assert _evidence(monkeypatch, [], ("read_lines", f"{UTIL}:25-35\n25: a\n26: b")) == ["4", "5"]
    assert _evidence(monkeypatch, [], ("callees_of", f"load  {UTIL}:30\nnot resolved (external or builtin): add")) == ["5"]
    assert _evidence(monkeypatch, [], ("find_symbol", "x was not found in the index.")) == []


def test_evidence_is_limited_per_call(monkeypatch):
    records = []
    hits = []
    chunks = []
    for i in range(8):
        records.append(_record(i, f"src/m{i}.py", 1, 5, "m"))
        hits.append(f"src/m{i}.py:2  x")
        chunks.append(f"src/m{i}.py:1-5  m")
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    for name, lines, count in (("grep_exact", hits, 6), ("callers_of", hits, 6), ("find_symbol", chunks, 3)):
        result = ToolMessage("\n".join(lines), tool_call_id="a", name=name)
        assert len(graph.collect_evidence("r", [], [result])) == count


def _cap(monkeypatch, chars):
    settings = SimpleNamespace(max_chunk_chars=1200, max_context_chars=chars)
    monkeypatch.setattr(graph, "get_settings", lambda: settings)


def test_evidence_stops_at_the_prompt_size_cap(monkeypatch):
    _cap(monkeypatch, 500)
    lines = f"{UTIL}:20  a\n{UTIL}:30  b\n{UTIL}:40  c"
    ids = _evidence(monkeypatch, [], ("grep_exact", lines))
    assert 0 < len(ids) < 3


def _initial(count):
    chunks = []
    for i in range(count):
        chunks.append(RetrievedChunk.from_record(_record(100 + i, f"src/f{i}.py", 1, 30, f"f{i}"), source="dense"))
    return chunks


def test_evidence_comes_after_five_chunks_when_the_initial_ones_fill_the_cap(monkeypatch):
    initial = _initial(12)
    _cap(monkeypatch, 4400)
    assert len(graph.shown_chunks(initial)) < 12    # already too much without evidence
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    result = ToolMessage(f"{UTIL}:22  x", tool_call_id="a", name="grep_exact")
    contexts = graph.collect_evidence("r", initial, [result])
    ids = _ids(contexts)
    assert ids[:6] == ["100", "101", "102", "103", "104", "4"]
    assert ids[6:] == ["105", "106", "107", "108", "109", "110", "111"][:len(ids) - 6]
    assert 6 < len(ids) < 13
    assert len(graph.shown_chunks(contexts)) == len(contexts)


def test_a_chunk_that_does_not_fit_is_skipped_and_the_next_is_tried(monkeypatch):
    big = _record(50, "src/big.py", 1, 9, "big")
    big["code"] = big["code"].replace("= ", "= " + "y" * 300)
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [big] + RECORDS)
    _cap(monkeypatch, 600)
    result = ToolMessage(f"src/big.py:5  y\n{UTIL}:22  x", tool_call_id="a", name="grep_exact")
    assert _ids(graph.collect_evidence("r", [], [result])) == ["4"]


def test_no_evidence_returns_the_initial_chunks(monkeypatch):
    initial = _initial(8)
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    assert graph.collect_evidence("r", initial, [ToolMessage("No match", tool_call_id="a", name="grep_exact")]) is initial


def test_source_files_come_before_test_files(monkeypatch):
    records = list(RECORDS)
    text = ""
    for i in range(20, 26):
        records.append(_record(i, f"tests/t{i}.py", 1, 5, "t"))
        text += f"tests/t{i}.py:2  x\n"
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    result = ToolMessage(f"{text}{UTIL}:22  x", tool_call_id="a", name="grep_exact")
    assert _ids(graph.collect_evidence("r", [], [result])) == ["4", "20", "21", "22", "23", "24"]


# ─── Single-line hits ──────────────────────────────────────────────────────────

LONG = _record(9, "src/long.py", 101, 1100, "long")   # line n holds "x{n - 101} = ..."


def _long_hits(monkeypatch, initial, *lines):
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [LONG])
    text = []
    for line in lines:
        text.append(f"src/long.py:{line}  long  x")
    result = ToolMessage("\n".join(text), tool_call_id="a", name="callers_of")
    return graph.collect_evidence("r", initial, [result])


def test_single_line_hit_is_cut_around_the_line(monkeypatch):
    chunk = _long_hits(monkeypatch, [], 250)[0]
    lines = chunk.code.split("\n")
    assert (chunk.start_line, chunk.end_line, len(lines)) == (240, 260, 21)
    assert (lines[0], lines[10], lines[20]) == ("    x139 = 139", "    x149 = 149", "    x159 = 159")
    first = _long_hits(monkeypatch, [], 103)[0]     # never outside the stored chunk
    assert (first.start_line, first.end_line) == (101, 113)
    assert first.code.startswith("def long():")
    last = _long_hits(monkeypatch, [], 1099)[0]
    assert (last.start_line, last.end_line) == (1089, 1100)


def test_hit_hidden_in_an_initial_chunk_is_added(monkeypatch):
    initial = _initial(9) + [RetrievedChunk.from_record(LONG, source="dense")]
    initial.insert(0, initial.pop())                # the long function is the best initial chunk
    contexts = _long_hits(monkeypatch, initial, 600)
    assert "    x499 = 499" not in graph.shown_chunks(initial)[0]
    assert (contexts[5].start_line, contexts[5].end_line) == (590, 610)
    assert "    x499 = 499" in graph.shown_chunks(contexts)[5]


def test_two_far_hits_in_one_function_give_two_cuts(monkeypatch):
    starts = []
    for c in _long_hits(monkeypatch, [], 150, 152, 350):
        starts.append(c.start_line)
    assert starts == [140, 340]                     # line 152 is already in the first cut


def test_whole_function_replaces_its_cut(monkeypatch):
    short = _record(9, "src/long.py", 101, 140, "long")
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [short])
    messages = [ToolMessage("src/long.py:120  long  x", tool_call_id="a", name="callers_of"),
                ToolMessage("src/long.py:101-140  long\ndef long():", tool_call_id="b", name="find_symbol")]
    contexts = graph.collect_evidence("r", [], messages)
    assert len(contexts) == 1
    assert (contexts[0].start_line, contexts[0].end_line) == (101, 140)


def test_cut_skips_an_inner_definition_stored_elsewhere(monkeypatch):
    outer = dict(LONG, start_line=1, end_line=52, code=(
        "def outer():\n    ... [lines 2-50: inner, indexed separately]\n    inner()\n    return 2"))
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [outer])
    result = ToolMessage("src/long.py:51  outer  inner()", tool_call_id="a", name="callers_of")
    chunk = graph.collect_evidence("r", [], [result])[0]
    assert (chunk.start_line, chunk.end_line, chunk.code) == (51, 52, "    inner()\n    return 2")
