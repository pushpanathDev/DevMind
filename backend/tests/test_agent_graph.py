"""Agent graph with a scripted model and fake chunks; no network."""

from types import SimpleNamespace

import groq
import httpx
import pytest
from langchain_core.messages import AIMessage

from app.agent import graph, tools
from app.config import get_settings
from app.domain import RetrievedChunk
from app.llm import groq_client
from app.retrieval import chunk_store
from app.retrieval.chunk_cut import cut_around

APP = "src/app.py"
UTIL = "src/util.py"


def _record(i, path, start, end, symbol):
    """A stored function: the def line, then numbered lines."""
    lines = [f"def {symbol}():"]
    for n in range(1, end - start + 1):
        lines.append(f"    x{n} = {n}")
    return {"id": str(i), "file_path": path, "start_line": start, "end_line": end, "symbol": symbol,
            "kind": "function", "language": "python", "chunk_type": "code", "code": "\n".join(lines)}


RECORDS = [
    _record(1, APP, 1, 9, "run"),
    _record(2, APP, 10, 60, "Box"),
    _record(3, APP, 20, 25, "Box.size"),
    _record(4, UTIL, 20, 29, "clean"),
    _record(5, UTIL, 30, 39, "load"),
    _record(6, UTIL, 101, 400, "long"),      # line n holds "x{n - 101} = ..."
]


def _initial(count):
    chunks = []
    for i in range(count):
        chunks.append(RetrievedChunk.from_record(_record(100 + i, f"src/f{i}.py", 1, 5, f"f{i}"), source="dense"))
    return chunks


def _next(action, text="", path="", line_start=0, line_end=0, note=""):
    """A planner reply."""
    return {"note": note, "action": action, "text": text, "path": path,
            "line_start": line_start, "line_end": line_end}


DONE = _next("done")


def _picks(*numbers):
    """A select reply."""
    return {"numbers": list(numbers)}


def _places(chunks):
    places = []
    for c in chunks:
        places.append(f"{c.file_path}:{c.start_line}-{c.end_line}")
    return places


PREVIEW = [{"file": UTIL, "line": 22, "text": "    preview text"}]


@pytest.fixture
def run(monkeypatch):
    """run(replies, initial) -> (result, model calls, queries that reached search).

    A reply is a dict, or a string: the reason why the model call failed.
    """
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    queries = []

    def fake_search(repo_id, query):
        queries.append((repo_id, query))
        return f"EXACT MATCHES: 1\n{UTIL}:22  {query}\n\nCLOSEST BY MEANING:\n{UTIL}:30-39  load\ndef load():", PREVIEW

    monkeypatch.setattr(tools, "search", fake_search)

    def start(replies, initial):
        sent = []

        def fake_model(system, user, response_format):
            sent.append((system, user, response_format))
            reply = replies[len(sent) - 1]
            if isinstance(reply, str):
                return None, reply
            return reply, ""

        monkeypatch.setattr(graph, "ask_model", fake_model)
        return graph.run_agent("r", "Who cleans?", initial), sent, queries

    return start


# ─── Loop ──────────────────────────────────────────────────────────────────────

def test_the_second_planner_call_sees_the_first_result_and_the_note(run):
    result, sent, queries = run([_next("search", "x", note="Need the cleaner."), DONE, _picks(1)], _initial(2))
    system, first, response_format = sent[0]
    assert (system, response_format) == (graph.PLANNER_PROMPT, graph.PLANNER_FORMAT)
    assert "Who cleans?" in first and "STEP" not in first
    assert "2. src/f1.py:1-5  f1\ndef f1():\n    x1 = 1\n    x2 = 2" in first
    second = sent[1][1]
    assert "YOUR LAST NOTE: Need the cleaner." in second
    assert f'STEP 1: search {{"text": "x"}}\nEXACT MATCHES: 1\n{UTIL}:22  x' in second
    assert (sent[2][0], sent[2][2]) == (graph.SELECT_PROMPT, graph.SELECT_FORMAT)
    assert queries == [("r", "x")]
    step = result.steps[0]
    assert (result.stopped, step["action"], step["arguments"]) == ("done", "search", {"text": "x"})
    assert step["result"].startswith("EXACT MATCHES: 1")


@pytest.mark.parametrize("reply,arguments", [
    (_next("search", "a"), ("a",)),
    (_next("find_symbol", "b"), ("b",)),
    (_next("callers_of", "c"), ("c",)),
    (_next("callees_of", "d"), ("d",)),
    (_next("read_lines", path=UTIL, line_start=3, line_end=9), (UTIL, 3, 9)),
])
def test_each_action_runs_its_tool(run, monkeypatch, reply, arguments):
    calls = []
    monkeypatch.setattr(tools, reply["action"], lambda *args: calls.append(args) or ("nothing", []))
    result, _, _ = run([reply, DONE, _picks()], _initial(1))
    assert calls == [("r", *arguments)]
    assert result.steps[0]["action"] == reply["action"]


def test_the_preview_goes_to_the_user_only(run, monkeypatch):
    seen = []
    run_agent = graph.run_agent
    monkeypatch.setattr(graph, "run_agent", lambda *args: run_agent(*args, seen.append))
    result, sent, _ = run([_next("search", "x"), _next("search", "x"), DONE, _picks(1)], _initial(1))
    assert [seen[0]["preview"], seen[1]["preview"]] == [PREVIEW, []]      # the second call is a repeat
    assert "preview" not in result.steps[0]
    for _, user, _ in sent:
        assert "preview text" not in user


def test_the_scene_goes_to_the_user_only(run, monkeypatch):
    seen = []
    scene = {"files": [{"file": UTIL, "lines": [22]}], "pieces": []}
    asked = []
    monkeypatch.setattr(tools, "scene", lambda *args: asked.append(args) or scene)
    run_agent = graph.run_agent
    monkeypatch.setattr(graph, "run_agent", lambda *args: run_agent(*args, seen.append))
    result, sent, _ = run([_next("search", "x"), _next("search", "x"), DONE, _picks(1)], _initial(1))
    assert [seen[0]["scene"], seen[1]["scene"]] == [scene, {"files": [], "pieces": []}]      # the second is a repeat
    assert asked == [("r", "search", {"text": "x"}, PREVIEW)]
    assert "scene" not in result.steps[0] and "scene" not in result.steps[1]
    for _, user, _ in sent:
        assert "scene" not in user and UTIL + '", "lines"' not in user


def test_a_scene_that_raises_does_not_stop_the_run(run, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("boom")

    seen = []
    monkeypatch.setitem(tools._SCENES, "search", broken)
    run_agent = graph.run_agent
    monkeypatch.setattr(graph, "run_agent", lambda *args: run_agent(*args, seen.append))
    result, _, _ = run([_next("search", "x"), DONE, _picks(1)], _initial(1))
    assert seen[0]["scene"] == {"files": [], "pieces": []} and seen[0]["preview"] == PREVIEW
    assert "Scene failed for search" in caplog.text
    assert result.stopped == "done" and len(result.steps) == 1


def test_a_run_without_a_listener_builds_no_scene(run, monkeypatch):
    monkeypatch.setattr(tools, "scene", lambda *args: pytest.fail("a scene was built"))
    result, _, _ = run([_next("search", "x"), DONE, _picks(1)], _initial(1))
    assert result.stopped == "done"


def test_no_step_returns_the_initial_chunks(run):
    initial = _initial(9)
    for reply, stopped in ((DONE, "done"), ("model_error", "model_error"), ("rate_limited", "rate_limited")):
        result, sent, _ = run([reply], initial)
        assert (result.stopped, result.steps, len(sent)) == (stopped, [], 1)
        assert result.contexts == initial


def test_one_repeat_goes_on_and_the_second_ends_the_run(run):
    x, y = _next("search", "x"), _next("search", "y")
    result, sent, queries = run([x, x, y, y, _picks(1)], _initial(1))
    assert result.stopped == "no_progress"
    assert queries == [("r", "x"), ("r", "y")]                  # a repeat is not run
    assert len(result.steps) == 3
    assert result.steps[1]["result"].startswith("Not run: this call was already made")
    assert "Not run: this call was already made" in sent[2][1]
    assert sent[4][0] == graph.SELECT_PROMPT


def test_stops_at_max_steps_without_another_planner_call(run):
    replies = []
    for i in range(graph.MAX_STEPS):
        replies.append(_next("search", f"t{i}"))
    result, sent, queries = run(replies + [_picks(1)], _initial(1))
    assert result.stopped == "max_steps"
    assert len(result.steps) == len(queries) == graph.MAX_STEPS
    assert len(sent) == graph.MAX_STEPS + 1


def test_stops_on_timeout_and_still_selects(run, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(graph, "time", SimpleNamespace(monotonic=lambda: clock.now))

    def slow_lines(repo_id, path, line_start, line_end):
        clock.now += graph.AGENT_TIMEOUT_S
        return f"{UTIL}:30-39\n30: def load():", []

    monkeypatch.setattr(tools, "read_lines", slow_lines)
    result, _, _ = run([_next("read_lines", path=UTIL, line_start=30, line_end=39), _picks(2)], _initial(1))
    assert (result.stopped, len(result.steps)) == ("timeout", 1)
    assert _places(result.contexts) == [f"{UTIL}:30-39", "src/f0.py:1-5"]


@pytest.mark.parametrize("reason", ["rate_limited", "model_error"])
def test_a_failed_planner_call_after_a_step_still_selects(run, reason):
    result, sent, _ = run([_next("search", "x"), reason, _picks(2)], _initial(1))
    assert (result.stopped, len(result.steps), len(sent)) == (reason, 1, 3)
    assert _places(result.contexts) == [f"{UTIL}:30-39", "src/f0.py:1-5"]


def test_the_planner_text_shortens_all_but_the_last_two_results():
    long = "\n".join(["x"] * 12)
    steps = []
    for i in range(4):
        steps.append({"action": "search", "arguments": {"text": str(i)}, "result": long, "seconds": 0})
    parts = graph._planner_text("q", "found", "", steps).split("STEP ")
    short = "\n".join(["x"] * 10) + "\n[earlier result shortened]"
    assert short in parts[1] and short in parts[2]
    assert long in parts[3] and long in parts[4]


# ─── Select ────────────────────────────────────────────────────────────────────

def _select(run, reply, count=5):
    """Run one search, then select with this reply. Entries: the initial chunks, load, the hit."""
    return run([_next("search", "x"), DONE, reply], _initial(count))


def test_picks_come_first_and_are_filled_up_to_eight(run):
    result, sent, _ = _select(run, _picks(9, 5, 10), count=8)
    listing = sent[2][1]
    assert "9. src/util.py:30-39  load\ndef load():" in listing
    assert "10. src/util.py:20-29  clean\nline 22: x2 = 2" in listing
    assert _places(result.contexts) == [
        f"{UTIL}:30-39", "src/f4.py:1-5", f"{UTIL}:20-29",                      # picked
        "src/f0.py:1-5", "src/f1.py:1-5", "src/f2.py:1-5", "src/f3.py:1-5", "src/f5.py:1-5"]


def test_invalid_and_repeated_numbers_are_ignored(run):
    result, _, _ = _select(run, _picks(0, 99, -1, 6, 6), count=5)
    assert _places(result.contexts) == [
        f"{UTIL}:30-39", "src/f0.py:1-5", "src/f1.py:1-5", "src/f2.py:1-5", "src/f3.py:1-5", "src/f4.py:1-5"]


def test_at_most_ten_entries_are_picked_and_none_is_dropped(run):
    result, _, _ = _select(run, _picks(12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1), count=12)
    assert len(result.contexts) == graph.MAX_PICKS
    assert _places(result.contexts)[-1] == "src/f2.py:1-5"


@pytest.mark.parametrize("reason", ["model_error", "rate_limited"])
def test_a_failed_select_returns_the_initial_chunks(run, reason):
    initial = _initial(9)
    result, _, _ = run([_next("search", "x"), DONE, reason], initial)
    assert (result.stopped, result.contexts) == (reason, initial)
    result, _, _ = run([_next("search", "x"), "model_error", reason], initial)
    assert (result.stopped, result.contexts) == (reason, initial)


def test_a_picked_cut_inside_another_chosen_chunk_gives_way_to_it(run, monkeypatch):
    long = RetrievedChunk.from_record(RECORDS[5], source="dense")      # 300 lines: hits get their own cut
    monkeypatch.setattr(tools, "search", lambda repo_id, query: (f"{UTIL}:250  x\n{UTIL}:350  x", []))
    # Entry 9 is the long chunk, 10 and 11 are the cuts.
    result, sent, _ = run([_next("search", "x"), DONE, _picks(10, 1, 9, 11)], _initial(8) + [long])
    assert "10. src/util.py:240-260" in sent[2][1] and "11. src/util.py:340-360" in sent[2][1]
    assert _places(result.contexts)[:3] == [f"{UTIL}:101-400", "src/f0.py:1-5", "src/f1.py:1-5"]
    assert len(result.contexts) == graph.MIN_CONTEXTS
    # The same when the long chunk only comes in while the picks are filled up.
    result, _, _ = run([_next("search", "x"), DONE, _picks(3, 2)], [long] + _initial(1))
    assert _places(result.contexts) == [f"{UTIL}:101-400", "src/f0.py:1-5"]
    # Without the long chunk both cuts stay.
    result, _, _ = run([_next("search", "x"), DONE, _picks(10, 9)], _initial(8))
    assert _places(result.contexts)[:2] == [f"{UTIL}:340-360", f"{UTIL}:240-260"]


# ─── Candidates ────────────────────────────────────────────────────────────────

def _found(monkeypatch, *results, initial=()):
    """(places, previews) of the list for these (action, result) pairs."""
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    steps = []
    for action, text in results:
        steps.append({"action": action, "result": text})
    chunks = []
    previews = []
    for place in graph.find_places("r", initial, steps):
        chunks.append(place.chunk)
        previews.append(place.preview)
    return _places(chunks), previews


def test_candidates_come_from_every_result_format(monkeypatch):
    # A single line takes the smallest chunk around it: Box.size, not Box.
    assert _found(monkeypatch, ("search", f"{APP}:21  x"))[0] == [f"{APP}:20-25"]
    assert _found(monkeypatch, ("find_symbol", f"{APP}:10-60  Box\ndef Box():"))[0] == [f"{APP}:10-60"]
    assert _found(monkeypatch, ("read_lines", f"{UTIL}:25-35\n25: a"))[0] == [f"{UTIL}:20-29", f"{UTIL}:30-39"]
    assert _found(monkeypatch, ("callers_of", "x was not found in the index."))[0] == []
    # The definition of a callee is kept whole.
    assert _found(monkeypatch, ("callees_of", f"long  {UTIL}:101\nnot resolved (external or builtin): add")) == (
        [f"{UTIL}:101-400"], ["def long():\n    x1 = 1\n    x2 = 2"])


def test_a_single_line_hit_is_cut_around_the_line(monkeypatch):
    chunk, hit = cut_around(RECORDS[5], 250, "agent")
    lines = chunk.code.split("\n")
    assert (chunk.start_line, chunk.end_line, len(lines), hit) == (240, 260, 21, "x149 = 149")
    assert (lines[0], lines[10], lines[20]) == ("    x139 = 139", "    x149 = 149", "    x159 = 159")
    first, _ = cut_around(RECORDS[5], 103, "agent")          # never outside the stored chunk
    assert (first.start_line, first.end_line) == (101, 113)
    assert _found(monkeypatch, ("callers_of", f"{UTIL}:250  long  x")) == ([f"{UTIL}:240-260"], ["line 250: x149 = 149"])


def test_a_cut_marks_an_inner_definition_stored_elsewhere():
    outer = dict(RECORDS[5], start_line=1, end_line=52, code=(
        "def outer():\n    ... [lines 2-3: inner, indexed separately]\n    inner()\n    return 2"))
    chunk, hit = cut_around(outer, 4, "agent")
    assert (chunk.start_line, chunk.end_line, hit) == (1, 5, "inner()")
    assert chunk.code == (
        "def outer():\n    ... [lines 2-3: inner definition, indexed separately]\n    inner()\n    return 2")


def test_a_hit_inside_a_listed_chunk_marks_that_chunk(monkeypatch):
    clean = RetrievedChunk.from_record(RECORDS[3])
    text = f"{UTIL}:22  a\n{UTIL}:25  b\n{UTIL}:22  a"
    assert _found(monkeypatch, ("search", text), initial=[clean]) == (
        [f"{UTIL}:20-29"], ["def clean():\n    x1 = 1\n    x2 = 2\nline 22: x2 = 2\nline 25: x5 = 5"])
    # The same when the chunk is found after the hit.
    later = _found(monkeypatch, ("search", f"{UTIL}:22  a"), ("find_symbol", f"{UTIL}:20-29  clean"))
    assert later == ([f"{UTIL}:20-29"], ["def clean():\n    x1 = 1\n    x2 = 2\nline 22: x2 = 2"])
    # A chunk over 80 lines gets a separate cut; a second hit in that cut is marked on it.
    long = RetrievedChunk.from_record(RECORDS[5])
    text = f"{UTIL}:150  a\n{UTIL}:152  b"
    places, previews = _found(monkeypatch, ("search", text), initial=[long])
    assert places == [f"{UTIL}:101-400", f"{UTIL}:140-160"]
    assert previews[1] == "line 150: x49 = 49\nline 152: x51 = 51"


def test_a_hit_in_an_inner_definition_is_not_marked_on_the_outer_chunk(monkeypatch):
    # The outer chunk covers the lines but only names the inner definition.
    outer = dict(RECORDS[1], code="def Box():\n    ... [lines 20-25: size, indexed separately]\n    return 1")
    places, _ = _found(monkeypatch, ("search", f"{APP}:21  x"), initial=[RetrievedChunk.from_record(outer)])
    assert places == [f"{APP}:10-60", f"{APP}:20-25"]


def test_the_list_has_no_duplicates_and_a_limit(monkeypatch):
    load = f"{UTIL}:30-39  load"
    assert _found(monkeypatch, ("search", load), ("find_symbol", load))[0] == [f"{UTIL}:30-39"]
    assert len(_found(monkeypatch, initial=_initial(70))[0]) == graph.MAX_CANDIDATES


# ─── Model call ────────────────────────────────────────────────────────────────

def _api_error(kind, status):
    response = httpx.Response(status, headers={"retry-after": "100"},
                              request=httpx.Request("POST", "https://example.invalid"))
    body = {"error": {"message": "m" * 250, "code": "json_validate_failed"}}
    return kind("raw detail", response=response, body=body)


@pytest.fixture
def model(monkeypatch):
    """model(errors) -> (pool with k1 and k2, keys used); errors maps a key to what it raises."""
    def start(errors):
        pool = groq_client.GroqKeyPool(["k1", "k2"])
        used = []

        class FakeGroq:
            def __init__(self, api_key, **kwargs):
                self.key = api_key

            def bind(self, response_format):
                assert response_format == graph.SELECT_FORMAT
                return self

            def invoke(self, messages):
                used.append(self.key)
                if self.key in errors:
                    raise errors[self.key]
                return AIMessage('{"numbers": [2, 1]}')

        monkeypatch.setattr(graph, "get_pool", lambda: pool)
        monkeypatch.setattr(graph, "ChatGroq", FakeGroq)
        monkeypatch.setattr(groq_client.time, "sleep", lambda s: pytest.fail("slept"))
        return pool, used

    return start


def _ask():
    return graph.ask_model("system", "user", graph.SELECT_FORMAT)


REPLY = ({"numbers": [2, 1]}, "")


def test_a_429_moves_to_the_next_key(model):
    pool, used = model({"k1": _api_error(groq.RateLimitError, 429)})
    assert _ask() == REPLY
    settings = get_settings()
    assert (used, pool.available_count(settings.groq_agent_model)) == (["k1", "k2"], 1)
    assert pool.available_count("another model") == 2
    _ask()
    assert used == ["k1", "k2", "k2"]               # the limited key is skipped


def test_no_ready_key_gives_rate_limited(model):
    limited = _api_error(groq.RateLimitError, 429)
    _, used = model({"k1": limited, "k2": limited})
    assert _ask() == (None, "rate_limited")
    assert _ask() == (None, "rate_limited")
    assert used == ["k1", "k2"]                     # each key once, then none


def test_a_rejected_reply_is_logged_and_asked_again_with_the_next_key(model, caplog):
    broken = _api_error(groq.BadRequestError, 400)
    _, used = model({"k1": broken})
    assert _ask() == REPLY
    assert used == ["k1", "k2"]
    assert "json_validate_failed | " + "m" * 200 in caplog.text and "m" * 201 not in caplog.text
    _, used = model({"k1": broken, "k2": broken})
    assert _ask() == (None, "model_error")
    assert used == ["k1", "k2"]                     # each key once, then none


def test_an_api_error_gives_model_error_and_logs_only_its_type(model, caplog):
    _, used = model({"k1": _api_error(groq.InternalServerError, 500)})
    assert _ask() == (None, "model_error")
    assert used == ["k1"]
    assert "InternalServerError" in caplog.text and "raw detail" not in caplog.text


def test_other_errors_are_raised(model):
    model({"k1": ValueError("bug")})
    with pytest.raises(ValueError):
        _ask()


def test_formats_are_strict_and_every_field_is_required():
    for response_format in (graph.PLANNER_FORMAT, graph.SELECT_FORMAT):
        schema = response_format["json_schema"]["schema"]
        assert response_format["json_schema"]["strict"] is True
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
    for action in graph.PLANNER_FORMAT["json_schema"]["schema"]["properties"]["action"]["enum"]:
        assert f"- {action}: " in graph.PLANNER_PROMPT
