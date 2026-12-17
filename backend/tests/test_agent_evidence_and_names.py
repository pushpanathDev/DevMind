"""Symbol lookup ranking."""

from app.services import symbol_lookup


def test_symbol_lookup_prefers_the_main_package_over_the_sdk(monkeypatch):
    rec = lambda path: {"id": path, "file_path": path, "start_line": 1, "end_line": 9, "language": "python",
                        "symbol": "Send", "kind": "class", "code": "class Send: ...", "chunk_type": "code"}
    monkeypatch.setattr(symbol_lookup, "_load_records",
                        lambda repo_id: [rec("libs/sdk-py/langgraph_sdk/schema.py"), rec("libs/langgraph/langgraph/types.py")])
    assert symbol_lookup.lookup("r", "Send", k=2)[0].chunk.file_path == "libs/langgraph/langgraph/types.py"
