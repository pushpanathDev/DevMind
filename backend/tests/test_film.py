"""The film: lines, pieces, vectors, groups, globe, calls, and the service that keeps it."""

import numpy as np
import pytest

from app.domain import Chunk
from app.ingestion import film
from app.ingestion.walker import SourceFile
from app.retrieval import chunk_store
from app.services import film_service


def _chunk(path, symbol, kind="function", start=1, end=5, language="python"):
    return Chunk(id=f"{path}:{symbol}:{start}", repo_id="r", file_path=path, start_line=start, end_line=end,
                 language=language, symbol=symbol, kind=kind, code="x")


# ── Files ────────────────────────────────────────────────────────────────────

def test_file_row_has_indent_and_length_per_line():
    text = "def f():\n\n\tx = 1\n        " + "y" * 100 + "\n" + " " * 40 + "z\n   \n"
    row = film.file_row("a.py", text)
    assert row == {"p": "a.py", "n": 6, "L": [[0, 8], [0, 0], [4, 5], [8, 76], [24, 1], [0, 0]]}


def test_file_row_of_an_empty_file():
    assert film.file_row("e.py", "") == {"p": "e.py", "n": 0, "L": []}


def test_limit_lines_keeps_every_kth_line_above_the_limit(monkeypatch):
    monkeypatch.setattr(film, "MAX_LINES", 4)
    rows = [film.file_row("a.py", "x\n" * 6), film.file_row("b.py", "\ny\n" * 2)]     # 8 non-empty lines
    out = film.limit_lines(rows)
    assert out[0]["L"] == [[0, 1], [0, 0], [0, 1], [0, 0], [0, 1], [0, 0]]
    assert out[1]["L"] == [[0, 0]] * 4
    assert out[0]["n"] == 6 and out[1]["n"] == 4


def test_limit_lines_leaves_small_repos_alone():
    rows = [film.file_row("a.py", "x\ny\n")]
    assert film.limit_lines(rows)[0]["L"] == [[0, 1], [0, 1]]


# ── Pieces ───────────────────────────────────────────────────────────────────

PATHS = ["app/box.py", "app/big.py", "app/long.py", "tests/test_box.py", "README.md"]


def _pieces(chunks):
    pieces, members = film.film_pieces(chunks, PATHS)
    return pieces, members


def test_a_small_class_with_its_methods_inside_is_one_piece():
    pieces, members = _pieces([_chunk("app/box.py", "Box", kind="class", start=3, end=30)])
    assert pieces == [{"f": 0, "s": 3, "e": 30, "n": "Box", "k": "c"}]
    assert members == [[0]]


def test_a_class_whose_methods_are_pieces_is_not_a_piece():
    chunks = [
        _chunk("app/big.py", "Big", kind="class", start=1, end=40),          # header of a big class
        _chunk("app/big.py", "Big:150-190", kind="block", start=150, end=190),
        _chunk("app/big.py", "Big.put", kind="function", start=41, end=80),
        _chunk("app/big.py", "Big.get", kind="method", start=81, end=120),
        _chunk("app/big.py", "helper", kind="function", start=200, end=210),
    ]
    pieces, members = _pieces(chunks)
    assert pieces == [
        {"f": 1, "s": 41, "e": 80, "n": "put", "k": "f"},
        {"f": 1, "s": 81, "e": 120, "n": "get", "k": "f"},
        {"f": 1, "s": 200, "e": 210, "n": "helper", "k": "f"},
    ]
    assert members == [[2], [3], [4]]


def test_the_windows_of_a_long_function_are_one_piece():
    chunks = [
        _chunk("app/long.py", "run:10-69", kind="block", start=10, end=69),
        _chunk("app/long.py", "run:60-119", kind="block", start=60, end=119),
        _chunk("app/long.py", "run:110-130", kind="block", start=110, end=130),
        _chunk("app/long.py", "<module>:1-5", kind="block", start=1, end=5),     # not a function
        _chunk("app/long.py", "L200-260", kind="block", start=200, end=260),     # plain window
    ]
    pieces, members = _pieces(chunks)
    assert pieces == [{"f": 2, "s": 10, "e": 130, "n": "run", "k": "f"}]
    assert members == [[0, 1, 2]]


def test_pieces_leave_out_docs_and_files_not_in_the_list_and_keep_tests():
    chunks = [
        _chunk("README.md", "Intro", kind="section", language="markdown"),
        _chunk("elsewhere.py", "f"),
        _chunk("tests/test_box.py", "test_put", start=4, end=9),
        _chunk("app/box.py", "later", start=50, end=60),
        _chunk("app/box.py", "first", start=2, end=9),
    ]
    pieces, _ = _pieces(chunks)
    assert pieces == [
        {"f": 0, "s": 2, "e": 9, "n": "first", "k": "f"},
        {"f": 0, "s": 50, "e": 60, "n": "later", "k": "f"},
        {"f": 3, "s": 4, "e": 9, "n": "test_put", "k": "f"},
    ]


def test_the_same_name_twice_in_a_file_gives_two_pieces():
    pieces, members = _pieces([_chunk("app/box.py", "send", start=1, end=9), _chunk("app/box.py", "send", start=20, end=29)])
    assert [(p["s"], p["e"]) for p in pieces] == [(1, 9), (20, 29)]
    assert members == [[0], [1]]


# ── Vectors, groups and the globe ────────────────────────────────────────────

def _vectors(count=40, dim=16, clusters=4, seed=1):
    """Piece i belongs to cluster i % clusters; the vectors of a cluster are close."""
    rng = np.random.default_rng(seed)
    centres = rng.standard_normal((clusters, dim))
    rows = []
    for i in range(count):
        rows.append(centres[i % clusters] + 0.15 * rng.standard_normal(dim))
    return film._unit(np.array(rows, dtype=np.float32))


def test_piece_vector_is_the_normalised_mean_of_its_chunk_vectors():
    embeddings = [[1.0, 0.0], [0.0, 1.0], [0.0, 3.0]]
    out = film.piece_vectors([[0, 1], [2]], embeddings)
    assert np.allclose(out, [[0.7071, 0.7071], [0.0, 1.0]], atol=1e-4)
    assert film.piece_vectors([], embeddings).shape[0] == 0


def test_film_space_gives_direction_group_place_and_net():
    vectors = _vectors()
    v, g, o, net = film.film_space(vectors)
    assert len(v) == len(g) == len(o) == 40
    for row in v + o:
        assert len(row) == 3 and abs(sum(x * x for x in row) ** 0.5 - 1) < 0.01
        assert all(x == round(x, 3) for x in row)
    assert set(g) <= set(range(7)) and len(set(g)) >= 4
    assert net == sorted(net) and len(set(map(tuple, net))) == len(net)
    degree = [0] * 40
    for i, j in net:
        assert i < j
        degree[i] += 1
        degree[j] += 1
    assert min(degree) >= 3
    # Pieces of one cluster get the same group (clusters 1 and 2; the other two are split between groups).
    assert g[1] == g[5] == g[9] == g[13] and g[2] == g[6] == g[10] == g[14] and g[1] != g[2]


def test_film_space_is_the_same_every_time_and_parts_pieces_with_equal_vectors():
    vectors = _vectors()
    vectors[1] = vectors[0]
    first = film.film_space(vectors)
    assert film.film_space(vectors) == first
    o = np.array(first[2])
    assert np.linalg.norm(o[0] - o[1]) > 0.05


def test_film_space_pushes_close_pieces_apart():
    vectors = _vectors(count=60, clusters=2)
    v, _, o, _ = film.film_space(vectors)
    def closest(points):
        points = np.array(points)
        dist = np.linalg.norm(points[:, None, :] - points[None, :, :], axis=2) + 10 * np.eye(len(points))
        return dist.min()
    assert closest(o) > closest(v) and closest(o) > 0.1


def test_a_few_pieces_that_are_alike_go_all_around_the_globe():
    _, _, o, _ = film.film_space(_vectors(count=14, clusters=1))
    assert np.linalg.norm(np.array(o).mean(axis=0)) < 0.2


def test_two_pieces_go_to_opposite_sides_of_the_globe():
    v, g, o, net = film.film_space(_vectors(count=2, clusters=1))
    assert len(v) == len(g) == len(o) == 2
    assert np.isfinite(np.array(v)).all() and np.isfinite(np.array(o)).all()
    assert np.linalg.norm(np.array(o).mean(axis=0)) < 0.2
    assert net == [[0, 1]]


# ── Calls ────────────────────────────────────────────────────────────────────

FILES = [{"p": "app/a.py"}, {"p": "app/b.py"}, {"p": "tests/test_a.py"}, {"p": "app/c.py"}]


def _piece(f, s, e, n, k="f"):
    return {"f": f, "s": s, "e": e, "n": n, "k": k}


def _edge(caller_file, caller, callee_file, callee, line=1, edge_type="call"):
    return {"caller_file": caller_file, "caller_sym": caller, "callee_file": callee_file, "callee_sym": callee,
            "line": line, "edge_type": edge_type}


def test_edges_connect_pieces_once_per_pair_without_self_calls():
    pieces = [_piece(0, 1, 9, "run"), _piece(1, 1, 9, "load"), _piece(1, 20, 24, "load"), _piece(0, 20, 40, "send"),
              _piece(0, 50, 60, "send")]
    edges = [
        _edge("app/a.py", "run", "app/b.py", "load"),                 # the longer load, piece 1 (8 lines vs 4)
        _edge("app/a.py", "run", "app/b.py", "load"),                 # same pair again: times 2
        _edge("app/a.py", "send", "app/a.py", "run", line=55),        # the send around line 55: piece 4
        _edge("app/a.py", "send", "app/a.py", "send", line=25),       # to itself
        _edge("app/a.py", "run", "app/a.py", "run"),                  # to itself
        _edge("app/a.py", "run", None, "print"),                      # not in the repo
        _edge("app/a.py", "run", "app/b.py", "nothing"),              # no such piece
        _edge("app/a.py", "run", "app/b.py", "load", edge_type="reference"),
    ]
    assert film.film_edges(edges, pieces, FILES) == [[0, 1, 2], [4, 0, 1]]


def test_a_repo_without_calls_has_no_edges_and_no_chain():
    pieces = [_piece(0, 1, 9, "run"), _piece(1, 1, 9, "load")]
    assert film.film_edges([], pieces, FILES) == []
    assert film.film_chain(pieces, FILES, []) == []


def test_chain_follows_the_callees_that_call_more():
    # 0 calls 1, 2, 3 and 4; 1 calls 5 and 6; 5 calls 7 and 8; 2 calls 9; 10 calls 3, 4 and 5.
    names = ["run", "load", "save", "emit", "check", "clean", "fmt", "log", "write", "tail", "side"]
    pieces = []
    for number, name in enumerate(names):
        pieces.append(_piece(0, number * 10, number * 10 + 5, name))
    pairs = [(0, 1), (0, 2), (0, 3), (0, 4), (1, 5), (1, 6), (5, 7), (5, 8), (2, 9), (10, 3), (10, 4), (10, 5)]
    edges = []
    for a, b in pairs:
        edges.append([a, b, 1])
    # reach: 0 -> 4 + 2 + 0 + ... = 4 + (2 + 1 + 0 + 0) = 7; 1 -> 2 + 2 = 4; 5 -> 2; 10 -> 3 + 2 = 5
    assert film.film_chain(pieces, FILES, edges) == [0, 1, 5, 10]
    # 1 (2 calls) is the callee of 0 with the highest reach; then 5 (2 calls); 5's callees call nothing,
    # so the chain is filled with the next highest reach that has 3 calls or more: 10.


def test_chain_leaves_out_tests_dunders_and_classes():
    pieces = [_piece(0, 1, 9, "run"), _piece(1, 1, 9, "__init__"), _piece(2, 1, 9, "test_run"), _piece(3, 1, 9, "Box", "c")]
    edges = [[0, 1, 1], [0, 2, 1], [0, 3, 1], [2, 0, 1]]
    assert film.film_chain(pieces, FILES, edges) == []


def test_near_takes_the_most_called_from_other_groups_with_similar_functions():
    pieces = []
    for number in range(8):
        pieces.append(dict(_piece(0, number * 10, number * 10 + 6, "f%d" % number), g=number % 2))
    pieces[7]["e"] = pieces[7]["s"] + 2                  # too short
    pieces[6]["n"] = "f4"                                # the same name as piece 4
    vectors = np.zeros((8, 4), dtype=np.float32)
    for number in range(8):
        vectors[number][number % 4] = 1.0
        vectors[number][(number + 1) % 4] = 0.1 * number
    vectors = film._unit(vectors)
    # Piece 2 is called 3 times, piece 4 twice (both group 0), piece 3 once (group 1), piece 7 ten times (too short).
    edges = [[0, 2, 3], [1, 4, 2], [0, 3, 1], [0, 7, 10]]
    found = film.film_near(pieces, FILES, edges, vectors)
    assert [item[0] for item in found] == [2, 3]          # 4 is group 0 like 2
    for number, similar in found:
        assert 1 <= len(similar) <= 4
        names = [pieces[number]["n"]]
        for other, likeness in similar:
            assert pieces[other]["n"] not in names and -1 <= likeness <= 1
            names.append(pieces[other]["n"])
        likenesses = [item[1] for item in similar]
        assert likenesses == sorted(likenesses, reverse=True)


# ── The service ──────────────────────────────────────────────────────────────

@pytest.fixture
def films(monkeypatch):
    monkeypatch.setattr(film_service, "_films", {})
    monkeypatch.setattr(film_service, "_work", {})
    monkeypatch.setattr(film_service, "_cities", {})


def _source_file(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return SourceFile(abs_path=path, rel_path=name, language="python")


def test_the_steps_build_the_film_part_by_part(films, tmp_path):
    files = [_source_file(tmp_path, "a.py", "def run():\n    return load()\n"),
             _source_file(tmp_path, "b.py", "def load():\n    return 1\n")]
    chunks = [_chunk("a.py", "run", start=1, end=2), _chunk("b.py", "load", start=1, end=2)]
    film_service.add("r", "files", files)
    assert film_service.get("r") == {"files": [{"p": "a.py", "n": 2, "L": [[0, 10], [4, 13]]},
                                               {"p": "b.py", "n": 2, "L": [[0, 11], [4, 8]]}]}
    film_service.add("r", "pieces", chunks)
    film_service.add("r", "space", [[1.0, 0.0], [0.0, 1.0]])
    placed = film_service.get("r")["pieces"]
    assert film_service.get("r")["net"] == [[0, 1]] and "v" in placed[0] and "o" in placed[1]    # two are enough
    edges = [_edge("a.py", "run", "b.py", "load", line=2)]
    film_service.add("r", "calls", edges)
    got = film_service.get("r")
    assert got["pieces"] == placed and (placed[0]["n"], placed[1]["n"]) == ("run", "load")
    assert got["edges"] == [[0, 1, 1]] and "chain" not in got and "near" not in got
    film_service.finish("r")
    assert film_service._work == {}
    assert film_service.get("r") == got


def test_a_repo_without_calls_has_empty_edges(films, tmp_path):
    film_service.add("r", "files", [_source_file(tmp_path, "a.py", "def run():\n    return 1\n")])
    film_service.add("r", "pieces", [_chunk("a.py", "run", start=1, end=2)])
    film_service.add("r", "space", [[1.0]])
    assert "net" not in film_service.get("r") and "v" not in film_service.get("r")["pieces"][0]    # only one piece
    film_service.add("r", "calls", [])
    assert film_service.get("r")["edges"] == [] and "chain" not in film_service.get("r")


def test_enough_pieces_get_vectors_groups_places_net_and_near(films, tmp_path):
    names = []
    chunks = []
    lines = ""
    for number in range(40):
        names.append("f%d" % number)
        chunks.append(_chunk("a.py", names[-1], start=number * 10 + 1, end=number * 10 + 8))
        lines += "def f%d():\n    pass\n" % number
    film_service.add("r", "files", [_source_file(tmp_path, "a.py", lines)])
    film_service.add("r", "pieces", chunks)
    film_service.add("r", "space", _vectors().tolist())
    got = film_service.get("r")
    assert sorted(got["pieces"][0]) == ["e", "f", "g", "k", "n", "o", "s", "v"]
    assert len(got["net"]) >= 40
    edges = []
    for caller, callee in ((0, 1), (0, 2), (1, 3), (1, 4), (3, 5), (3, 6), (7, 3), (8, 3), (9, 4)):
        edges.append(_edge("a.py", "f%d" % caller, "a.py", "f%d" % callee, line=caller * 10 + 2))
    film_service.add("r", "calls", edges)
    got = film_service.get("r")
    assert 1 <= len(got["near"]) <= 5
    assert got["chain"] == [0, 1, 3]


def test_a_film_step_that_raises_is_logged_and_the_next_steps_go_on(films, tmp_path, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(film, "film_pieces", broken)
    film_service.add("r", "files", [_source_file(tmp_path, "a.py", "x = 1\n")])
    film_service.add("r", "pieces", [_chunk("a.py", "run")])           # raises inside, nothing is raised here
    assert "Film step pieces failed for repo r" in caplog.text
    film_service.add("r", "space", [[1.0]])                            # members are missing: logged too
    film_service.add("r", "calls", [])
    assert film_service.get("r") == {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}


def test_the_film_of_at_most_five_repos_is_kept_oldest_out_first(films, tmp_path):
    source = [_source_file(tmp_path, "a.py", "x = 1\n")]
    for number in range(6):
        film_service.add("r%d" % number, "files", source)
    assert film_service.get("r0") == {}
    assert list(film_service._films) == ["r1", "r2", "r3", "r4", "r5"]
    film_service.forget("r3")
    assert film_service.get("r3") == {} and "r3" not in film_service._work


# ── The city ─────────────────────────────────────────────────────────────────

def _rec(path, start, end, code):
    return {"file_path": path, "start_line": start, "end_line": end, "code": code}


@pytest.fixture
def stored(films, monkeypatch):
    """stored.records is what the chunk store holds; stored.loads counts the loads."""
    holder = type("Holder", (), {"records": [], "loads": 0})()

    def load_records(repo_id):
        holder.loads += 1
        return holder.records

    monkeypatch.setattr(chunk_store, "load_records", load_records)
    return holder


def test_the_city_is_the_film_when_it_is_in_memory(stored):
    film_service._films["r"] = {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}
    assert film_service.city("r") == {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}
    assert stored.loads == 0


def test_a_film_without_files_gives_the_city_from_the_chunks(stored):
    film_service._films["r"] = {"pieces": []}
    stored.records = [_rec("a.py", 1, 1, "x = 1")]
    assert film_service.city("r") == {"files": [{"p": "a.py", "n": 1, "L": [[0, 5]]}]}


def test_the_city_from_chunks_has_a_pair_per_line_and_zeros_for_gaps(stored):
    stored.records = [
        _rec("a.py", 1, 2, "def run():\n    return 1"),
        _rec("a.py", 5, 6, "    x = 2\n\ty"),
        _rec("b.py", 3, 3, "z"),
    ]
    assert film_service.city("r") == {"files": [
        {"p": "a.py", "n": 6, "L": [[0, 10], [4, 8], [0, 0], [0, 0], [4, 5], [4, 1]]},
        {"p": "b.py", "n": 3, "L": [[0, 0], [0, 0], [0, 1]]},
    ]}


def test_the_city_from_chunks_ends_at_the_last_line_of_any_chunk(stored):
    stored.records = [
        _rec("a.py", 1, 9, "class A:\n    ... [lines 2-8: inner definition, indexed separately]\n    pass"),
        _rec("a.py", 2, 8, "    def f(self):\n        return 1"),      # a member inside the class chunk
        _rec("a.py", 9, 10, "x\n"),                                   # the last line is blank
    ]
    row = film_service.city("r")["files"][0]
    assert row["n"] == 10 and len(row["L"]) == 10 and row["L"][9] == [0, 0]
    assert row["L"][0] == [0, 8] and row["L"][1] == [4, 12]


def test_the_city_from_chunks_keeps_at_most_20000_lines(stored, monkeypatch):
    monkeypatch.setattr(film, "MAX_LINES", 3)
    stored.records = [_rec("a.py", 1, 6, "a\nb\nc\nd\ne\nf")]
    assert film_service.city("r")["files"][0]["L"] == [[0, 1], [0, 0], [0, 1], [0, 0], [0, 1], [0, 0]]


def test_a_repo_without_chunks_has_an_empty_city_that_is_not_kept(stored):
    assert film_service.city("r") == {"files": []}
    assert film_service._cities == {}


def test_the_city_of_the_last_five_repos_is_kept_until_the_repo_is_indexed_again_or_deleted(stored):
    stored.records = [_rec("a.py", 1, 1, "x")]
    for number in range(6):
        film_service.city("r%d" % number)
    assert list(film_service._cities) == ["r1", "r2", "r3", "r4", "r5"]
    loads = stored.loads
    film_service.city("r5")
    assert stored.loads == loads                                    # from memory
    film_service.finish("r5")                                       # a re-index ends: its code may have changed
    stored.records = [_rec("a.py", 1, 2, "x\ny")]
    assert film_service.city("r5")["files"][0]["n"] == 2
    film_service.forget("r4")                                       # a repo is deleted or re-indexed from the start
    assert "r4" not in film_service._cities
