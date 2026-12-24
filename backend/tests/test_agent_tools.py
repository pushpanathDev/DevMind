"""Agent tools over fake in-memory chunks and a fake call graph."""

import pytest

from app.agent import tools
from app.domain import RetrievedChunk
from app.retrieval import chunk_store, hybrid
from app.services import graph_service, symbol_lookup

APP = "src/app.py"
UTIL = "src/util.py"

RECORDS = [
    {"id": "1", "file_path": APP, "start_line": 1, "end_line": 4, "symbol": "run", "kind": "function",
     "chunk_type": "code", "code": "def run():\n    data = load()\n    return clean(data)\n"},
    # Overlaps the first chunk on line 3 and leaves a gap at lines 5-9.
    {"id": "2", "file_path": APP, "start_line": 3, "end_line": 4, "symbol": "tail", "kind": "function",
     "chunk_type": "code", "code": "    return clean(data)\n"},
    {"id": "3", "file_path": APP, "start_line": 10, "end_line": 11, "symbol": "Box.size", "kind": "method",
     "chunk_type": "code", "code": "def size(self):\n    return 1"},
    {"id": "4", "file_path": UTIL, "start_line": 20, "end_line": 21, "symbol": "clean", "kind": "function",
     "chunk_type": "code", "code": "def clean(x):\n    return x"},
]


def _edge(caller_file, caller_sym, callee_sym, callee_file, line, edge_type="call"):
    return {"caller_file": caller_file, "caller_sym": caller_sym, "callee_sym": callee_sym,
            "callee_file": callee_file, "line": line, "edge_type": edge_type}


EDGES = [
    _edge(APP, "run", "clean", UTIL, 3),
    _edge(APP, "run", "load", None, 2),
    _edge("tests/test_app.py", "test_run", "clean", UTIL, 7),
]


@pytest.fixture
def repo(monkeypatch):
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: RECORDS)
    monkeypatch.setattr(chunk_store, "bm25", lambda *a, **k: [])

    def callers(repo_id, name, files=None):
        out = []
        for e in EDGES:
            if e["callee_sym"] == name:
                out.append(e)
        return out

    def callees(repo_id, name, files=None):
        out = []
        for e in EDGES:
            if e["caller_sym"] == name:
                out.append(e)
        return out

    monkeypatch.setattr(graph_service, "callers", callers)
    monkeypatch.setattr(graph_service, "callees", callees)


def _chunk(i):
    return RetrievedChunk(id=str(i), file_path=f"f{i}.py", start_line=1, end_line=2,
                          language="python", symbol=f"s{i}", kind="function", code=f"code {i}")


# ─── search ────────────────────────────────────────────────────────────────────

def _search(monkeypatch, query, chunks):
    seen = {}

    def fake_retrieve(repo_id, text, final_k=None, **kw):
        seen["k"] = final_k
        seen["rerank"] = kw["rerank"]
        return chunks

    monkeypatch.setattr(hybrid, "retrieve", fake_retrieve)
    out = tools.search("r", query)[0]
    assert seen == {"k": 3, "rerank": False}
    return out


def test_search_lists_exact_matches_before_matches_by_meaning(repo, monkeypatch):
    long = _chunk(2)
    long.code = "\n".join(["x"] * 20)
    out = _search(monkeypatch, "clean(data)", [_chunk(1), long])
    assert out == (                                         # line 3 is in two chunks, listed once
        "EXACT MATCHES: 1\nsrc/app.py:3  return clean(data)\n\n"
        "CLOSEST BY MEANING:\nf1.py:1-2  s1\ncode 1\nf2.py:1-2  s2\n" + "\n".join(["x"] * 8))


def test_search_is_case_sensitive_and_says_when_nothing_matches(repo, monkeypatch):
    out = _search(monkeypatch, "CLEAN(data)", [_chunk(1)])
    assert out.startswith("EXACT MATCHES: 0\n\nCLOSEST BY MEANING:\nf1.py:1-2")
    assert tools.search("r", "")[0] == "Give the text to search for."


def test_search_orders_source_config_docs_tests_and_shows_eight(repo, monkeypatch):
    records = []
    for path, kind in (("CHANGES.rst", "documentation"), ("app.toml", "config"), ("lib/tests/conftest.py", "code"),
                       ("src/z.py", "code"), ("test_a.py", "test")):
        records.append(dict(RECORDS[0], file_path=path, chunk_type=kind, end_line=2, code="hit\nhit"))
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    lines = _search(monkeypatch, "hit", []).split("\n")
    assert lines[1:10] == [
        "src/z.py:1  hit", "src/z.py:2  hit", "app.toml:1  hit", "app.toml:2  hit",
        "CHANGES.rst:1  hit", "CHANGES.rst:2  hit", "lib/tests/conftest.py:1  hit",
        "lib/tests/conftest.py:2  hit", "2 more matches not shown"]


def test_search_is_capped(repo, monkeypatch):
    big = _chunk(1)
    big.code = "\n".join(["y" * 500] * 8)
    out = _search(monkeypatch, "q", [big, big, big, big])
    assert len(out) < tools.MAX_CHARS + 200
    assert out.splitlines()[-1].startswith("[output cut:")


# ─── find_symbol ───────────────────────────────────────────────────────────────

def test_find_symbol_hit_and_member(repo):
    out = tools.find_symbol("r", "clean")[0]
    assert out.startswith("src/util.py:20-21  clean\ndef clean(x):")
    assert "src/app.py:10-11  Box.size" in tools.find_symbol("r", "size")[0]


def test_find_symbol_miss(repo):
    assert tools.find_symbol("r", "nothing_here")[0] == "nothing_here was not found in the index."


def test_find_symbol_is_capped(repo, monkeypatch):
    big = [dict(RECORDS[3], code="y = 1\n" * 3000)]
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: big)
    out = tools.find_symbol("r", "clean")[0]
    assert out.splitlines()[-1].startswith("[output cut:")


# ─── callers_of / callees_of ───────────────────────────────────────────────────

def test_callers_of_lists_path_function_and_line(repo):
    lines = tools.callers_of("r", "clean")[0].split("\n")
    assert lines[0] == "src/app.py:3  run  return clean(data)"
    assert lines[1].startswith("tests/test_app.py:7  test_run")     # tests last
    assert len(lines) == 2


def test_callers_of_miss(repo):
    assert tools.callers_of("r", "nothing_here")[0] == "nothing_here was not found in the index."
    assert tools.callers_of("r", "run")[0] == "No callers of run found in the call graph."


def test_callers_of_is_capped(repo, monkeypatch):
    many = []
    for i in range(500):
        many.append(_edge(APP, f"caller_{i}", "clean", UTIL, 3))
    monkeypatch.setattr(graph_service, "callers", lambda *a, **k: many)
    out = tools.callers_of("r", "clean")[0]
    assert len(out) < tools.MAX_CHARS + 200
    assert out.splitlines()[-1].startswith("[output cut:")


def test_callees_of_shows_definition_line(repo):
    lines = tools.callees_of("r", "run")[0].split("\n")
    assert lines == ["clean  src/util.py:20", "not resolved (external or builtin): load"]


def test_callees_of_miss(repo):
    assert tools.callees_of("r", "nothing_here")[0] == "nothing_here was not found in the index."
    assert tools.callees_of("r", "clean")[0] == "clean calls nothing recorded in the call graph."


def test_callees_of_is_capped(repo, monkeypatch):
    many = []
    for i in range(500):
        many.append(_edge(APP, "run", f"callee_number_{i}", None, 3))
    monkeypatch.setattr(graph_service, "callees", lambda *a, **k: many)
    out = tools.callees_of("r", "run")[0]
    assert out.splitlines()[-1].startswith("[output cut:")


# ─── Line numbers ──────────────────────────────────────────────────────────────

def test_line_numbers_follow_placeholders_and_skip_the_method_list(repo, monkeypatch):
    outer = dict(RECORDS[0], end_line=22, symbol="outer:1-22", code=(
        "def outer():\n    ... [lines 2-20: inner, indexed separately]\n    inner()\n    return 2"))
    box = dict(RECORDS[0], id="2", start_line=30, end_line=31, symbol="Box", kind="class", code=(
        "class Box:\n    x = 1\n\n# class Box spans lines 30-90 (1 methods):\n#   L40: def inner(self):"))
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: [outer, box])
    assert _search(monkeypatch, "inner", []).split("\n")[1] == "src/app.py:21  inner()"
    assert tools.read_lines("r", APP, 20, 22)[0].split("\n")[1:] == [
        "21:     inner()", "22:     return 2", "[lines not in any chunk: 20]"]


# ─── read_lines ────────────────────────────────────────────────────────────────

def test_read_lines_hit(repo):
    out = tools.read_lines("r", APP, 1, 3)[0]
    assert out == "src/app.py:1-3\n1: def run():\n2:     data = load()\n3:     return clean(data)"


def test_read_lines_gap_message(repo):
    out = tools.read_lines("r", APP, 3, 11)[0]
    assert out.split("\n")[-1] == "[lines not in any chunk: 5-9]"
    assert "10: def size(self):" in out


def test_read_lines_miss(repo):
    assert tools.read_lines("r", "nope.py", 1, 5)[0].startswith("No indexed lines for nope.py:1-5")
    assert tools.read_lines("r", APP, 5, 9)[0].startswith("No indexed lines")


def test_read_lines_is_limited_to_80_lines(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=200, code="\n".join(["x"] * 200))]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    out = tools.read_lines("r", APP, 1, 200)[0].split("\n")
    assert out[0] == "src/app.py:1-80"
    assert out[80] == "80: x"
    assert out[-1] == "[range cut to 80 lines; call again from line 81]"


def test_read_lines_is_capped(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=80, code="\n".join(["y" * 200] * 80))]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    out = tools.read_lines("r", APP, 1, 80)[0]
    assert out.splitlines()[-1] == "[output cut: read fewer lines]"


# ─── Previews ──────────────────────────────────────────────────────────────────

def _item(path, line, text):
    return {"file": path, "line": line, "text": text}


def test_search_preview_shows_one_matching_line_per_file(repo, monkeypatch):
    monkeypatch.setattr(hybrid, "retrieve", lambda *a, **k: [_chunk(1), _chunk(1), _chunk(2)])
    records = [RECORDS[0], RECORDS[3], dict(RECORDS[0], file_path="src/long.py", code="def f():\n        clean" + "y" * 200)]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    assert tools.search("r", "clean")[1] == [
        _item(APP, 3, "    return clean(data)"), _item(UTIL, 20, "def clean(x):"),
        _item("src/long.py", 2, "        clean" + "y" * 107)]
    # No exact match: the first line of the closest chunks.
    assert tools.search("r", "tidy up")[1] == [_item("f1.py", 1, "code 1"), _item("f2.py", 1, "code 2")]
    assert tools.search("r", "")[1] == []


def test_find_symbol_preview_shows_the_first_lines_of_the_definition(repo, monkeypatch):
    assert tools.find_symbol("r", "size")[1] == [_item(APP, 10, "def size(self):"), _item(APP, 11, "    return 1")]
    assert tools.find_symbol("r", "nothing_here")[1] == []
    long = dict(RECORDS[3], end_line=40, code="def clean(x):" + "\n    x += 1" * 20)
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: [long])
    preview = tools.find_symbol("r", "clean")[1]
    assert len(preview) == 7 and preview[6] == _item(UTIL, 26, "    x += 1")


def test_callers_of_preview_names_the_calling_functions(repo):
    assert tools.callers_of("r", "clean")[1] == [_item(APP, 3, "run"), _item("tests/test_app.py", 7, "test_run")]
    assert tools.callers_of("r", "run")[1] == []


def test_callees_of_preview_shows_where_each_function_is_called(repo):
    assert tools.callees_of("r", "run")[1] == [_item(APP, 3, "clean")]      # load is not in the repo
    assert tools.callees_of("r", "clean")[1] == []


def test_read_lines_preview_shows_the_first_lines(repo):
    assert tools.read_lines("r", APP, 2, 10)[1] == [
        _item(APP, 2, "    data = load()"), _item(APP, 3, "    return clean(data)"), _item(APP, 4, ""),
        _item(APP, 10, "def size(self):")]
    assert tools.read_lines("r", APP, 5, 9)[1] == []


# ─── Scenes ────────────────────────────────────────────────────────────────────

EMPTY = {"files": [], "pieces": []}


def _piece(path, start, end, name, line, code):
    return {"file": path, "start": start, "end": end, "name": name, "line": line, "code": code}


def test_search_scene_lists_every_file_with_a_match_most_matches_first(repo, monkeypatch):
    records = [
        dict(RECORDS[0], file_path="b.py", end_line=3, code="hit\nhit\nhit"),
        dict(RECORDS[0], file_path="a.py", end_line=2, code="hit\nno"),
        dict(RECORDS[0], file_path="c.py", end_line=3, code="hit\n  hit\nhit"),
        dict(RECORDS[0], file_path="c.py", start_line=3, end_line=4, code="hit\nhit"),     # overlaps line 3
    ]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    assert tools.scene("r", "search", {"text": "hit"}, []) == {"files": [
        {"file": "c.py", "lines": [1, 2, 3, 4]}, {"file": "b.py", "lines": [1, 2, 3]},
        {"file": "a.py", "lines": [1]}], "pieces": []}


def test_search_scene_counts_all_matches_and_keeps_40_files_of_60_lines(repo, monkeypatch):
    records = [dict(RECORDS[0], file_path="big.py", end_line=100, code="\n".join(["hit"] * 100))]
    for number in range(45):
        records.append(dict(RECORDS[0], file_path="f%02d.py" % number, end_line=1, code="hit"))
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    monkeypatch.setattr(hybrid, "retrieve", lambda *a, **k: [])
    assert "137 more matches not shown" in tools.search("r", "hit")[0]         # the planner sees 8 of 145
    scene = tools.scene("r", "search", {"text": "hit"}, [])
    assert [f["file"] for f in scene["files"]][:3] == ["big.py", "f00.py", "f01.py"]
    assert len(scene["files"]) == 40
    assert scene["files"][0]["lines"] == list(range(1, 61))


def _similar_records(monkeypatch, big_end=2):
    big = _chunk(1)
    big.end_line = big_end
    big.code = "\n".join(["    line %d" % n for n in range(30)])
    chunks = [big, _chunk(2)]
    records = []
    for c in chunks:
        records.append({"id": c.id, "file_path": c.file_path, "start_line": c.start_line, "end_line": c.end_line,
                        "symbol": c.symbol, "kind": "function", "chunk_type": "code", "code": c.code})
    calls = []
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    monkeypatch.setattr(hybrid, "retrieve", lambda *a, **k: calls.append(1) or chunks)
    return calls


def test_search_scene_without_a_match_has_the_similar_code_and_looks_it_up_once(repo, monkeypatch):
    calls = _similar_records(monkeypatch)
    text, preview = tools.search("r", "tidy up")
    scene = tools.scene("r", "search", {"text": "tidy up"}, preview)
    assert len(calls) == 1                                   # the scene did not retrieve again
    assert scene["files"] == [] and len(scene["pieces"]) == 2
    first = scene["pieces"][0]
    assert (first["file"], first["start"], first["end"], first["name"], first["line"]) == ("f1.py", 1, 2, "s1", None)
    assert first["code"] == [[1, "    line 0"], [2, "    line 1"]]            # only lines 1-2 are in the file
    assert scene["pieces"][1] == _piece("f2.py", 1, 2, "s2", None, [[1, "code 2"]])


def test_search_scene_takes_at_most_12_lines_of_similar_code(repo, monkeypatch):
    _similar_records(monkeypatch, big_end=40)
    preview = [{"file": "f1.py", "line": 1, "text": "x"}]
    code = tools.scene("r", "search", {"text": "tidy up"}, preview)["pieces"][0]["code"]
    assert len(code) == 12 and code[11] == [12, "    line 11"]


def test_find_symbol_scene_has_the_definitions(repo):
    assert tools.scene("r", "find_symbol", {"text": "size"}, []) == {"files": [], "pieces": [
        _piece(APP, 10, 11, "Box.size", None, [[10, "def size(self):"], [11, "    return 1"]])]}
    scene = tools.scene("r", "find_symbol", {"text": "clean"}, [])
    assert scene["pieces"] == [_piece(UTIL, 20, 21, "clean", None, [[20, "def clean(x):"], [21, "    return x"]])]


def test_find_symbol_scene_takes_4_definitions_of_14_lines(repo, monkeypatch):
    many = []
    for number in range(6):
        many.append(dict(RECORDS[3], id=str(number), file_path="f%d.py" % number, end_line=60,
                         code="def clean(x):" + "\n    x += 1" * 40))
    monkeypatch.setattr(symbol_lookup, "_load_records", lambda repo_id: many)
    pieces = tools.scene("r", "find_symbol", {"text": "clean"}, [])["pieces"]
    assert len(pieces) == 4 and len(pieces[0]["code"]) == 14 and pieces[0]["code"][13] == [33, "    x += 1"]


def test_callers_of_scene_has_the_function_and_the_lines_of_each_call(repo):
    scene = tools.scene("r", "callers_of", {"text": "clean"}, [])
    assert scene["files"] == []
    assert scene["pieces"][0] == _piece(UTIL, 20, 21, "clean", None, [[20, "def clean(x):"], [21, "    return x"]])
    assert scene["pieces"][1] == _piece(                # the smaller chunk holds line 3
        APP, 3, 4, "tail", 3, [[3, "    return clean(data)"], [4, ""]])
    assert scene["pieces"][2] == _piece("tests/test_app.py", 7, 7, "test_run", 7, [])     # not in the chunks
    assert len(scene["pieces"]) == 3


def test_callers_of_scene_takes_4_callers_and_6_lines_from_the_call(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=50, code="\n".join(["    line %d" % n for n in range(1, 51)]))]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    many = []
    for number in range(6):
        many.append(_edge(APP, "run", "clean", UTIL, 10 + number))
    monkeypatch.setattr(graph_service, "callers", lambda *a, **k: many)
    pieces = tools.scene("r", "callers_of", {"text": "clean"}, [])["pieces"]
    assert len(pieces) == 5                              # clean, then 4 of the 6 callers
    assert pieces[1]["line"] == 10 and pieces[1]["code"] == [[n, "    line %d" % n] for n in range(10, 16)]
    assert (pieces[1]["start"], pieces[1]["end"], pieces[1]["name"]) == (1, 50, "run")


def test_callers_of_scene_without_the_chunk_uses_the_call_graph_name(repo, monkeypatch):
    monkeypatch.setattr(graph_service, "callers", lambda *a, **k: [_edge(APP, "ghost", "clean", UTIL, 10)])
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: RECORDS[:1])
    assert tools.scene("r", "callers_of", {"text": "clean"}, [])["pieces"][1] == _piece(APP, 10, 10, "ghost", 10, [])


def test_callees_of_scene_has_the_function_and_the_functions_it_calls(repo):
    scene = tools.scene("r", "callees_of", {"text": "run"}, [])
    assert scene == {"files": [], "pieces": [
        _piece(APP, 1, 4, "run", None, [[1, "def run():"], [2, "    data = load()"], [3, "    return clean(data)"],
                                        [4, ""]]),
        _piece(UTIL, 20, 21, "clean", None, [[20, "def clean(x):"], [21, "    return x"]])]}     # load is external


def test_callees_of_scene_takes_4_functions_of_6_lines(repo, monkeypatch):
    records = []
    edges = []
    for number in range(6):
        records.append(dict(RECORDS[3], id=str(number), symbol="f%d" % number, code="def f():" + "\n    x = 1" * 9,
                            end_line=29))
        edges.append(_edge(APP, "run", "f%d" % number, UTIL, 2))
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    monkeypatch.setattr(graph_service, "callees", lambda *a, **k: edges)
    pieces = tools.scene("r", "callees_of", {"text": "run"}, [])["pieces"]
    assert [p["name"] for p in pieces] == ["run", "f0", "f1", "f2", "f3"]
    assert len(pieces[1]["code"]) == 6 and pieces[1]["line"] is None


def test_read_lines_scene_has_the_lines_read_and_the_function_around_them(repo):
    assert tools.scene("r", "read_lines", {"path": APP, "line_start": 2, "line_end": 3}, []) == {"files": [], "pieces": [
        _piece(APP, 2, 3, "run", None, [[2, "    data = load()"], [3, "    return clean(data)"]])]}
    # Lines 5-9 are in no chunk: the piece goes from the first line that is there to the last.
    piece = tools.scene("r", "read_lines", {"path": "./src\\app.py", "line_start": 3, "line_end": 40}, [])["pieces"][0]
    assert (piece["start"], piece["end"], piece["name"]) == (3, 11, "tail")
    assert piece["code"][-2:] == [[10, "def size(self):"], [11, "    return 1"]]


def test_read_lines_scene_is_at_most_24_lines_and_80_are_read(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=200, symbol="long", code="\n".join(["x"] * 200))]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    piece = tools.scene("r", "read_lines", {"path": APP, "line_start": 1, "line_end": 200}, [])["pieces"][0]
    assert (piece["start"], piece["end"], len(piece["code"])) == (1, 80, 24)


@pytest.mark.parametrize("action,arguments", [
    ("search", {"text": ""}),
    ("find_symbol", {"text": "nothing_here"}),
    ("callers_of", {"text": "nothing_here"}),
    ("callers_of", {"text": "run"}),
    ("callees_of", {"text": "nothing_here"}),
    ("callees_of", {"text": "clean"}),
    ("read_lines", {"path": "nope.py", "line_start": 1, "line_end": 5}),
    ("read_lines", {"path": APP, "line_start": 5, "line_end": 9}),
    ("read_lines", {"path": APP, "line_start": 9, "line_end": 5}),
])
def test_a_scene_without_a_result_is_empty(repo, action, arguments):
    assert tools.scene("r", action, arguments, []) == EMPTY


def test_scene_lines_keep_their_indent_and_stop_at_160_characters(repo, monkeypatch):
    records = [dict(RECORDS[0], end_line=1, code="        " + "y" * 300)]
    monkeypatch.setattr(chunk_store, "load_records", lambda repo_id: records)
    code = tools.scene("r", "read_lines", {"path": APP, "line_start": 1, "line_end": 1}, [])["pieces"][0]["code"]
    assert code == [[1, "        " + "y" * 152]]


def test_a_scene_that_raises_is_logged_and_empty(repo, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(chunk_store, "load_records", broken)
    assert tools.scene("r", "search", {"text": "clean"}, []) == EMPTY
    assert "Scene failed for search" in caplog.text
