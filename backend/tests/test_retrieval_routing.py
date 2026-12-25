"""RAG retrieval: exact names, question routing, and reranker input.

Eval 2026-10-28:
- r06 named StateGraph.validate; a chunk with exactly that name exists but was not retrieved.
- r13 was sent to the overview path because "because of" contains "use of";
  r10/r18 because they contain "what is". The overview/deep paths add fixed
  generic queries, and the fused list kept RRF scores instead of reranker
  scores, so r13, r18 and r21 got the same unrelated chunks.
- The reranker saw only raw code, never the file path or symbol name.
"""

from app.domain import RetrievedChunk, classify_chunk_type
from app.llm.code_view import clip
from app.retrieval import hybrid, pinning, question_kind
from app.services import graph_service, query_service, symbol_lookup

R13 = "When does the Pregel loop stop because of the recursion limit, and what error does the caller get?"


def _chunk(symbol, path="libs/lg/graph/state.py", code="x = 1", start=1, end=2, chunk_type="code", score=0.0):
    return RetrievedChunk(id=f"{path}:{symbol}:{start}", file_path=path, start_line=start, end_line=end,
                          language="python", symbol=symbol, kind="function", code=code, score=score,
                          chunk_type=chunk_type)


def _record(symbol, path="libs/lg/graph/state.py", start=1, end=40, kind="function"):
    return {"id": f"{path}:{symbol}:{start}", "file_path": path, "start_line": start, "end_line": end,
            "language": "python", "symbol": symbol, "kind": kind, "code": f"def {symbol.split('.')[-1]}(): ...",
            "chunk_type": "test" if "/tests/" in path else "code"}


# ── Routing ──────────────────────────────────────────────────────────────────

def test_because_of_is_not_an_overview_signal():
    assert not question_kind.is_overview_question(R13)


def test_ordinary_what_is_questions_are_not_overview():
    assert not question_kind.is_overview_question("What fields does the Send class carry and what is it used for?")
    assert not question_kind.is_overview_question("What is the default recursion limit for a graph run?")


def test_repo_level_questions_are_overview():
    assert question_kind.is_overview_question("What is this repository and what are its main packages?")
    assert question_kind.is_overview_question("What does this project do?")
    assert question_kind.is_overview_question("Explain the architecture")


def test_langchain_does_not_turn_on_flow_mode():
    assert not question_kind.is_flow_question("How does LangChain integration work here?")
    assert question_kind.is_flow_question("Trace the flow from compile to invoke")


def test_deep_questions_search_only_with_the_question(monkeypatch):
    seen = []
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(query_service.hybrid, "retrieve",
                        lambda repo_id, q, final_k=None, *a, timings=None: seen.append(q) or [_chunk("f", score=3.0)])
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: [])
    monkeypatch.setattr(query_service, "stitch_context", lambda chunks, repo_id: chunks)
    query_service.retrieve("r", "How does the caching logic work internally?")
    assert seen == ["How does the caching logic work internally?"]


def test_multi_query_results_are_reranked_against_the_question(monkeypatch):
    answer = _chunk("readme_intro", path="README.md", code="LangGraph is a library", chunk_type="documentation")
    junk = [_chunk(f"junk{i}", path=f"libs/cli/x{i}.py") for i in range(6)]
    lists = {"q": [junk[0], junk[1], answer], "a": junk[2:4], "b": junk[4:]}
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: None)
    monkeypatch.setattr(query_service.hybrid, "retrieve", lambda repo_id, q, k, timings, rerank: lists[q])
    monkeypatch.setattr(hybrid, "_rerank_scores",
                        lambda question, cands: [9.0 if "library" in c.code else -1.0 for c in cands])
    out = query_service._multi_query_retrieve("r", ["q", "a", "b"], final_k=5, timings={})
    assert out[0].symbol == "readme_intro"


def test_overview_question_calls_the_reranker_once(monkeypatch):
    calls = []
    monkeypatch.setattr(query_service.embedder, "embed_queries", lambda texts: None)
    monkeypatch.setattr(hybrid.embedder, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(hybrid.chunk_store, "dense", lambda *a, **k: [_chunk("d1"), _chunk("d2")])
    monkeypatch.setattr(hybrid.chunk_store, "bm25", lambda *a, **k: [_chunk("b1"), _chunk("d1")])
    monkeypatch.setattr(hybrid.reranker_api, "score",
                        lambda question, texts: calls.append(question) or [1.0] * len(texts))
    queries = query_service._expand_queries("What does this project do?")
    assert len(queries) == 4
    query_service._multi_query_retrieve("r", queries, final_k=5, timings={})
    assert calls == ["What does this project do?"]


def test_overview_keeps_documentation_in_the_top_results():
    code = [_chunk(f"f{i}", score=5.0 - i) for i in range(12)]
    readme = _chunk("Intro", path="README.md", chunk_type="documentation", score=9.0)
    out = query_service._prioritize_chunk_types(code + [readme], 10, is_overview=True)
    assert readme in out


# ── Exact names ──────────────────────────────────────────────────────────────

def _retrieve_with_records(monkeypatch, question, records, hits=None, calls=()):
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: list(calls))
    monkeypatch.setattr(query_service, "_ensure_ready", lambda repo_id: None)
    monkeypatch.setattr(query_service.hybrid, "retrieve",
                        lambda *a, **k: hits if hits is not None else [_chunk(f"other{i}", score=3.0 - i) for i in range(10)])
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(query_service, "stitch_context", lambda chunks, repo_id: chunks)
    return query_service.retrieve("r", question)


def test_a_named_method_is_retrieved_first(monkeypatch):
    records = [_record("StateGraph.validate", start=1129, end=1175), _record("StateGraph.compile", start=1177)]
    out = _retrieve_with_records(monkeypatch, "What does StateGraph.validate check before a graph is compiled?", records)
    assert out[0].symbol == "StateGraph.validate"
    assert "symbol" in out[0].sources


def test_snake_case_name_and_window_chunks(monkeypatch):
    records = [_record("run_with_retry", path="libs/lg/pregel/_retry.py", start=573, end=682),
               _record("Runner.run_with_retry_helper", start=10)]
    out = _retrieve_with_records(monkeypatch, "How does run_with_retry decide how long to wait?", records)
    assert out[0].symbol == "run_with_retry"


def test_ambiguous_bare_names_are_not_pinned(monkeypatch):
    records = [_record(f"C{i}.compile", path=f"libs/lg/m{i}.py") for i in range(5)]
    out = _retrieve_with_records(monkeypatch, "what does compile() do?", records)
    assert all("symbol" not in c.sources for c in out)


def test_test_files_are_not_pinned_unless_asked(monkeypatch):
    records = [_record("tools_condition", path="libs/prebuilt/tests/test_x.py")]
    out = _retrieve_with_records(monkeypatch, "What does tools_condition return?", records)
    assert all("symbol" not in c.sources for c in out)


def test_class_named_with_the_word_class(monkeypatch):
    records = [_record("Send", path="libs/lg/types.py", start=738, end=826, kind="class")]
    out = _retrieve_with_records(monkeypatch, "What fields does the Send class carry?", records)
    assert out[0].symbol == "Send"


# ── Reranker input ───────────────────────────────────────────────────────────

def test_reranker_sees_file_path_and_symbol(monkeypatch):
    seen = {}

    def fake_score(question, texts):
        seen["texts"] = texts
        return [0.0] * len(texts)

    monkeypatch.setattr(hybrid.reranker_api, "score", fake_score)
    monkeypatch.setattr(hybrid, "get_settings", lambda: type("S", (), {"reranker_provider": "jina"})())
    hybrid._rerank_scores("q", [_chunk("StateGraph.compile:1227-1286", code="    return compiled")])
    assert "libs/lg/graph/state.py" in seen["texts"][0]
    assert "StateGraph.compile" in seen["texts"][0]


def test_sentence_words_are_not_names():
    assert "What" not in pinning.named_symbols("It is stored on the graph. What object holds it?")


def test_overloads_pin_the_real_definition_first(monkeypatch):
    records = [_record("interrupt", path="libs/lg/types.py", start=895, end=896),
               _record("interrupt", path="libs/lg/types.py", start=899, end=900),
               _record("interrupt", path="libs/lg/types.py", start=903, end=1046)]
    out = _retrieve_with_records(monkeypatch, "What happens when interrupt() is called inside a node?", records)
    assert (out[0].start_line, out[0].end_line) == (903, 1046)


def test_a_name_qualified_by_another_named_symbol(monkeypatch):
    records = [_record("create_react_agent.should_continue", path="libs/prebuilt/agent.py", start=831, end=859)] + [
        _record(f"Example{i}.should_continue", path=f"libs/lg/ex{i}.py") for i in range(3)]
    out = _retrieve_with_records(monkeypatch, "In create_react_agent, how does should_continue decide?", records)
    assert out[0].symbol == "create_react_agent.should_continue"


def test_core_definition_wins_over_sdk_copy(monkeypatch):
    records = [_record("Send", path="libs/lg/types.py", start=738, end=826, kind="class"),
               _record("Send", path="libs/sdk-py/langgraph_sdk/schema.py", start=877, end=889, kind="class")]
    out = _retrieve_with_records(monkeypatch, "What does the Send class carry?", records)
    pinned = [c for c in out if "symbol" in c.sources]
    assert [c.file_path for c in pinned] == ["libs/lg/types.py"]


def test_attribute_falls_back_to_its_class(monkeypatch):
    records = [_record("Command", path="libs/lg/types.py", start=832, end=882, kind="class")]
    out = _retrieve_with_records(monkeypatch, "What does Command(graph=Command.PARENT) do?", records)
    assert out[0].symbol == "Command"


def test_at_most_four_chunks_are_pinned(monkeypatch):
    records = [_record(f"Big.method:{s}-{s + 59}", start=s, end=s + 59, kind="block") for s in range(1, 600, 50)] + [
        _record("other_func", start=900), _record("third_func", start=950)]
    out = _retrieve_with_records(monkeypatch, "How do Big.method, other_func and third_func work?", records)
    assert sum("symbol" in c.sources for c in out) <= 4


def test_overview_questions_start_with_the_readme(monkeypatch):
    """Eval r21: "What is this repository?" got SearchOp and get_distance_operator, no README."""
    records = [
        {"id": "r1", "file_path": "README.md", "start_line": 1, "end_line": 34, "language": "markdown",
         "symbol": "(intro)", "kind": "section", "code": "# LangGraph", "chunk_type": "documentation"},
        {"id": "r2", "file_path": "README.md", "start_line": 35, "end_line": 47, "language": "markdown",
         "symbol": "Why use LangGraph?", "kind": "section", "code": "...", "chunk_type": "documentation"},
        {"id": "r3", "file_path": "README.md", "start_line": 48, "end_line": 60, "language": "markdown",
         "symbol": "Ecosystem", "kind": "section", "code": "...", "chunk_type": "documentation"},
        {"id": "x", "file_path": "libs/x/README.md", "start_line": 1, "end_line": 9, "language": "markdown",
         "symbol": "(intro)", "kind": "section", "code": "sub", "chunk_type": "documentation"},
    ]
    monkeypatch.setattr(query_service, "_multi_query_retrieve",
                        lambda *a, **k: [_chunk(f"SearchOp{i}", score=5.0) for i in range(10)])
    out = _retrieve_with_records(monkeypatch, "What is this repository and what are its main packages?", records)
    assert [c.id for c in out[:2]] == ["r1", "r2"]
    # No call edges: the search hits still fill the rest.
    assert len(out) == 10 and all(c.symbol.startswith("SearchOp") for c in out[2:])


# ── Overview questions: the main code ────────────────────────────────────────

def _call(caller, callee, line=1):
    """caller and callee are (file, name)."""
    return (*caller, *callee, line)


def _main_symbols(monkeypatch, records, calls):
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: calls)
    return [r["symbol"] for r in pinning.main_code("r")]


def test_main_code_prefers_connecting_functions_over_helpers(monkeypatch):
    records = [_record("Session.send", path="a.py"), _record("Adapter.send", path="b.py"),
               _record("build", path="c.py"), _record("to_text", path="d.py")]
    calls = [_call(("a.py", "send"), ("b.py", "send")), _call(("b.py", "send"), ("c.py", "build")),
             _call(("a.py", "send"), ("d.py", "to_text")), _call(("b.py", "send"), ("d.py", "to_text")),
             _call(("c.py", "build"), ("d.py", "to_text"))]
    # to_text is called most often, but calls nothing.
    assert _main_symbols(monkeypatch, records, calls) == ["Adapter.send", "Session.send", "build"]


def test_main_code_leaves_out_tests_docs_examples_and_generated_code(monkeypatch):
    paths = ["tests/util.py", "docs/conf.py", "examples/app.py", "src/test_run.py", "dist/run.py", "src/run.py"]
    records = [_record("helper", path="src/helper.py")]
    calls = []
    for path in paths:
        record = _record("run", path=path)
        record["chunk_type"] = classify_chunk_type(path, "python")
        records.append(record)
        calls.append(_call((path, "run"), ("src/helper.py", "helper")))
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: calls)
    assert [r["file_path"] for r in pinning.main_code("r")] == ["src/run.py"]


def test_main_code_takes_two_parts_per_file_and_eight_in_all(monkeypatch):
    records = [_record("helper", path="helper.py")]
    calls = []
    for file in range(6):
        for name in ("one", "two", "three"):
            records.append(_record(name, path=f"m{file}.py"))
            calls.append(_call((f"m{file}.py", name), ("helper.py", "helper")))
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: calls)
    paths = [r["file_path"] for r in pinning.main_code("r")]
    assert len(paths) == 8
    assert max(paths.count(p) for p in paths) == 2


def test_main_code_ignores_calls_to_names_of_builtin_methods(monkeypatch):
    """options.get() on a dict was stored as a call to Scaffold.get."""
    records = [_record("run", path="a.py"), _record("Scaffold.get", path="b.py")]
    assert _main_symbols(monkeypatch, records, [_call(("a.py", "run"), ("b.py", "get"))]) == []


def _lines_record(symbol, path, start, end, calls):
    """A record with one line of code per file line; calls: line -> text."""
    lines = []
    for number in range(start, end + 1):
        lines.append(calls.get(number, f"    step_{number}()"))
    return dict(_record(symbol, path=path, start=start, end=end), code="\n".join(lines))


def test_main_code_puts_a_long_function_together_from_its_windows(monkeypatch):
    calls = {80: "    one()", 130: "    two()"}
    records = [_record("Base.send", path="a.py", start=1, end=5),
               _record("Real.send", path="a.py", start=6, end=8),       # an @overload stub
               _lines_record("Real.send:60-119", "a.py", 60, 119, calls),
               _lines_record("Real.send:10-69", "a.py", 10, 69, calls),
               _lines_record("Real.send:125-140", "a.py", 125, 140, calls),
               _record("one", path="b.py"), _record("two", path="b.py")]
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "all_calls",
                        lambda repo_id: [_call(("a.py", "send"), ("b.py", "one"), 80),
                                         _call(("a.py", "send"), ("b.py", "two"), 130)])
    [part] = pinning.main_code("r")
    assert (part["symbol"], part["start_line"], part["end_line"]) == ("Real.send", 10, 140)

    # The first lines and both calls are shown, from three windows, with the numbers of the file.
    shown = clip(part["code"], 700, 10, 140, ["one()", "two()"])
    assert len(shown) <= 700
    assert shown.startswith("10     step_10()\n11     step_11()")
    assert "\n80     one()\n81     step_81()" in shown and "\n130     two()\n131     step_131()" in shown
    assert "lines omitted] ..." in shown


def test_main_code_is_empty_without_call_edges(monkeypatch):
    assert _main_symbols(monkeypatch, [_record("run", path="a.py")], []) == []


README = {"id": "r1", "file_path": "README.md", "start_line": 1, "end_line": 4, "language": "markdown",
          "symbol": "(intro)", "kind": "section", "chunk_type": "documentation",
          "code": '<img src="logo.png">\n[![Version](https://x/v.svg)](https://x)\n\nShop is a small web shop.'}


def test_overview_with_main_code_is_one_readme_section_and_code(monkeypatch):
    records = [README, dict(README, id="r2", start_line=5, end_line=9), _record("helper", path="helper.py")]
    calls = []
    for file in range(8):
        records.append(_record("run", path=f"m{file}.py"))
        calls.append(_call((f"m{file}.py", "run"), ("helper.py", "helper")))
    monkeypatch.setattr(query_service, "_multi_query_retrieve", lambda *a, **k: 1 / 0)      # no search
    out = _retrieve_with_records(monkeypatch, "What does this project do?", records, calls=calls)
    assert [c.chunk_type for c in out] == ["documentation"] + ["code"] * 8
    # The README starts at its first sentence, not at the logo and the badges.
    assert (out[0].start_line, out[0].end_line, out[0].code) == (4, 4, "Shop is a small web shop.")


def test_overview_of_a_small_repo_is_filled_with_search_hits(monkeypatch):
    records = [README, _record("run", path="a.py"), _record("helper", path="b.py")]
    monkeypatch.setattr(query_service, "_multi_query_retrieve",
                        lambda *a, **k: [_chunk(f"hit{i}", score=5.0) for i in range(10)])
    out = _retrieve_with_records(monkeypatch, "What does this project do?", records,
                                 calls=[_call(("a.py", "run"), ("b.py", "helper"))])
    assert [c.symbol for c in out[:3]] == ["(intro)", "run", "hit0"]
    assert len(out) == 10


def test_other_questions_do_not_use_the_main_code(monkeypatch):
    monkeypatch.setattr(query_service, "main_code", lambda repo_id: 1 / 0)
    for question in ("How are errors handled?", "How does the caching logic work internally?",
                     "Trace the flow from compile to invoke", "What does StateGraph.validate check?"):
        out = _retrieve_with_records(monkeypatch, question, [README])
        assert out and all(c.symbol.startswith("other") for c in out)


# ── Overview questions: the calls between the main parts ─────────────────────

def _flow(monkeypatch, parts, calls, others=()):
    """(caller, function in between, callee, line) of each step; every part is a function of 50 lines."""
    records = []
    chunks = []
    for name in parts:
        record = _lines_record(name, f"{name}.py", 1, 50, {})
        records.append(record)
        chunks.append(RetrievedChunk.from_record(record, source="overview"))
    for name in others:
        records.append(_record(name, path=f"{name}.py"))
    edges = []
    for caller, callee, line in calls:
        edges.append(_call((f"{caller}.py", caller), (f"{callee}.py", callee), line))
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "all_calls", lambda repo_id: edges)
    steps = []
    for link in pinning.call_flow(pinning.part_links("r", chunks)):
        assert link["text"] == f"step_{link['line']}()"
        steps.append((link["caller"].symbol, link["between"], link["callee"].symbol, link["line"]))
    return steps


def test_the_flow_starts_at_the_part_that_reaches_the_most_parts(monkeypatch):
    calls = [("b", "c", 5), ("b", "d", 6), ("a", "b", 7)]
    # b calls more parts itself, a reaches more in all.
    assert _flow(monkeypatch, ["b", "a", "c", "d"], calls)[0] == ("a", "", "b", 7)


def test_the_better_score_starts_the_flow_when_two_parts_are_equal(monkeypatch):
    calls = [("a", "c", 5), ("a", "d", 6), ("a", "e", 7), ("b", "c", 5), ("b", "d", 6), ("b", "e", 7)]
    assert _flow(monkeypatch, ["b", "a", "c", "d", "e"], calls) == [
        ("b", "", "c", 5), ("b", "", "d", 6), ("b", "", "e", 7)]


def test_the_flow_follows_the_call_lines_into_each_part(monkeypatch):
    calls = [("a", "d", 30), ("a", "b", 20), ("b", "c", 9), ("c", "a", 3)]
    assert _flow(monkeypatch, ["a", "b", "c", "d"], calls) == [
        ("a", "", "b", 20), ("b", "", "c", 9), ("c", "", "a", 3), ("a", "", "d", 30)]


def test_a_link_can_go_through_one_function_but_not_two(monkeypatch):
    calls = [("a", "x", 10), ("x", "b", 4), ("a", "c", 20), ("a", "y", 30), ("y", "z", 2), ("z", "d", 2),
             ("x", "c", 5), ("a", "e", 40)]
    # The direct call of c counts, not the one through x.
    assert _flow(monkeypatch, ["a", "b", "c", "d", "e"], calls, "xyz") == [
        ("a", "x", "b", 10), ("a", "", "c", 20), ("a", "", "e", 40)]


def test_fewer_than_three_links_are_no_flow(monkeypatch):
    assert _flow(monkeypatch, ["a", "b", "c"], [("a", "b", 5)]) == []
    assert _flow(monkeypatch, ["a", "b", "c"], [("a", "b", 5), ("a", "c", 6)]) == []
    assert _flow(monkeypatch, ["a", "b", "c"], []) == []


def test_three_links_are_a_flow(monkeypatch):
    calls = [("a", "b", 5), ("a", "c", 6), ("a", "d", 7)]
    assert len(_flow(monkeypatch, ["a", "b", "c", "d"], calls)) == 3


def test_a_call_in_another_function_with_the_same_name_is_no_link(monkeypatch):
    assert _flow(monkeypatch, ["a", "b", "c"], [("a", "b", 5), ("a", "c", 70)]) == []


def test_confidence_is_max_score_not_first_chunk():
    from app.retrieval.confidence import compute_confidence
    chunks = [_chunk("a", score=0.2), _chunk("b", score=0.9), _chunk("c", score=0.4)]
    for c in chunks:
        c.reranker_score = c.score
    assert compute_confidence(chunks, False) == 0.9


def test_confidence_none_without_reranker_scores():
    """Eval f01: a failed rerank left search-order scores, shown as Low (0.03) on a correct answer."""
    from app.retrieval.confidence import compute_confidence
    chunks = [_chunk("a", score=0.03), _chunk("b", score=0.02)]
    assert compute_confidence(chunks, False) is None
    chunks[1].reranker_score = chunks[1].score = 0.7   # one real score is enough
    assert compute_confidence(chunks, False) == 0.7


def test_confidence_none_for_overview_empty_and_no_code():
    from app.retrieval.confidence import compute_confidence
    code = _chunk("a", score=0.9)
    doc = _chunk("a", chunk_type="doc", score=0.9)
    code.reranker_score = doc.reranker_score = 0.9
    assert compute_confidence([code], True) is None
    assert compute_confidence([], False) is None
    assert compute_confidence([doc], False) is None


def test_confidence_label_boundaries():
    from app.retrieval.confidence import confidence_label
    assert confidence_label(0.60) == "High"
    assert confidence_label(0.40) == "Medium"
    assert confidence_label(0.399) == "Low"


def test_confidence_label_none():
    from app.retrieval.confidence import confidence_label
    assert confidence_label(None) is None


def test_says_not_in_sources():
    from app.retrieval.confidence import says_not_in_sources
    assert says_not_in_sources("The provided sources do not include any DynamoDB checkpointer.")
    assert says_not_in_sources("**No.** The retrieved code only describes HTML parsing, but there is "
                               "no component that attempts to solve or bypass CAPTCHAs.")
    assert not says_not_in_sources("`StateGraph.compile` builds the graph [libs/a/state.py:1-9].")
