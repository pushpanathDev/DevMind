"""Shared domain dataclasses used across ingestion and retrieval."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


def classify_chunk_type(file_path: str, language: str, kind: str = "") -> str:
    """Classify indexed material for retrieval prioritisation."""
    path = file_path.replace("\\", "/").lower()
    filename = path.rsplit("/", 1)[-1]
    if kind == "docstring":   # a window of a long docstring (chunker._label_docstring_windows)
        return "documentation"
    if any(part in path.split("/") for part in ("generated", "gen", "dist", "build", "coverage")):
        return "generated"
    if filename.endswith((".min.js", ".min.css", ".bundle.js", ".map")):
        return "generated"
    if (
        filename.startswith(("test_", "test.", "spec.", "spec_"))
        or any(marker in filename for marker in (".test.", ".spec.", ".cy."))
        or "/cypress/" in path
    ):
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


@dataclass
class Chunk:
    """A single AST-aware (or fallback line-window) unit of code."""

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

    def to_record(self) -> dict:
        return asdict(self)


@dataclass
class RetrievedChunk:
    """A chunk returned from retrieval, carrying scoring provenance."""

    id: str
    file_path: str
    start_line: int
    end_line: int
    language: str
    symbol: str
    kind: str
    code: str
    score: float = 0.0
    rrf_score: float | None = None
    reranker_score: float | None = None
    sources: list[str] = field(default_factory=list)  # e.g. ["dense", "bm25"]
    chunk_type: str = ""

    @classmethod
    def from_record(cls, rec: dict, score: float = 0.0, source: str = "") -> "RetrievedChunk":
        return cls(
            id=rec["id"],
            file_path=rec["file_path"],
            start_line=rec["start_line"],
            end_line=rec["end_line"],
            language=rec.get("language", ""),
            symbol=rec.get("symbol", ""),
            kind=rec.get("kind", ""),
            code=rec.get("code", ""),
            score=score,
            sources=[source] if source else [],
            chunk_type=rec.get("chunk_type") or classify_chunk_type(
                rec["file_path"], rec.get("language", ""), rec.get("kind", "")
            ),
        )

    def citation(self) -> dict:
        return {
            "file": self.file_path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "symbol": self.symbol,
        }
