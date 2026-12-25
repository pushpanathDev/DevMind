"""Shared domain dataclasses used across ingestion and retrieval."""

from __future__ import annotations

from dataclasses import dataclass, field


_GENERATED_DIRS = {"generated", "gen", "dist", "build", "coverage"}
# Folders with tests, docs and examples: their code does not count as the main code of a repo.
NOT_SOURCE_DIRS = {
    "test", "tests", "__tests__", "doc", "docs", "docs_src",
    "example", "examples", "sample", "samples", "tutorial", "tutorials",
}
_TEST_MARKERS = (".test.", ".spec.", ".cy.")


def classify_chunk_type(file_path: str, language: str, kind: str = "") -> str:
    """What a file or chunk is: code, test, documentation, ... The search ranks by this type."""
    path = file_path.replace("\\", "/").lower()
    filename = path.rsplit("/", 1)[-1]
    if kind == "docstring":   # a window of a long docstring (chunker._label_docstring_windows)
        return "documentation"
    if _GENERATED_DIRS & set(path.split("/")):
        return "generated"
    if filename.endswith((".min.js", ".min.css", ".bundle.js", ".map")):
        return "generated"
    if filename.startswith(("test_", "test.", "spec.", "spec_")) or "/cypress/" in path:
        return "test"
    for marker in _TEST_MARKERS:
        if marker in filename:
            return "test"
    if language in {"markdown", "rst", "text"}:
        return "documentation"
    if language in {"html", "css", "scss", "sass", "less", "vue", "svelte"}:
        return "frontend"
    if language in {"toml", "json", "yaml", "xml"} or filename in {
        "package.json", "pyproject.toml", "cargo.toml", "go.mod", "makefile",
    }:
        return "config"
    return "code"


def symbol_base(symbol: str) -> str:
    """'StateGraph.compile:1177-1236' -> 'StateGraph.compile'."""
    return symbol.split(":")[0]


def bare_name(symbol: str) -> str:
    """'StateGraph.compile:1177-1236' -> 'compile'."""
    return symbol_base(symbol).split(".")[-1]


@dataclass
class Chunk:
    """One piece of a file: a function, a class, a section, or a window of lines."""

    id: str
    repo_id: str
    file_path: str  # relative to repo root
    start_line: int
    end_line: int
    language: str
    symbol: str
    kind: str  # function | class | method | arrow_function | block (fallback)
    code: str
    chunk_type: str = ""

    def __post_init__(self) -> None:
        if not self.chunk_type:
            self.chunk_type = classify_chunk_type(self.file_path, self.language, self.kind)


@dataclass
class RetrievedChunk:
    """A chunk found by a search, with its score and where it came from."""

    id: str
    file_path: str
    start_line: int
    end_line: int
    language: str
    symbol: str
    kind: str
    code: str
    score: float = 0.0
    reranker_score: float | None = None
    sources: list[str] = field(default_factory=list)  # e.g. ["dense", "bm25"]
    chunk_type: str = ""

    @classmethod
    def from_record(cls, record: dict, score: float = 0.0, source: str = "") -> "RetrievedChunk":
        return cls(
            id=record["id"],
            file_path=record["file_path"],
            start_line=record["start_line"],
            end_line=record["end_line"],
            language=record.get("language", ""),
            symbol=record.get("symbol", ""),
            kind=record.get("kind", ""),
            code=record.get("code", ""),
            score=score,
            sources=[source] if source else [],
            chunk_type=record.get("chunk_type") or classify_chunk_type(
                record["file_path"], record.get("language", ""), record.get("kind", "")
            ),
        )

    def citation(self) -> dict:
        return {
            "file": self.file_path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "symbol": self.symbol,
        }
