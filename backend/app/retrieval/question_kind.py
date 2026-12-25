"""Question classification: overview, flow, deep and backend-intent questions."""

from __future__ import annotations

import re


_BACKEND_INTENT_SIGNALS = (
    "backend", "server startup", "server start", "entry point", "main entry",
    "request handling", "route handler", "api handler", "controller",
    "middleware", "endpoint", "http request", "app startup", "application startup",
    "database connection", "server configuration", "fastapi", "express", "flask",
)


def is_backend_implementation_question(question: str) -> bool:
    q = question.lower()
    return any(signal in q for signal in _BACKEND_INTENT_SIGNALS)


# ─── Overview-question detection ─────────────────────────────────────────────

_OVERVIEW_SIGNALS = {
    "what is", "what does", "what are", "what can",
    "explain", "describe", "overview", "summarize", "summary",
    "purpose", "use of", "used for", "tell me about",
    "how does this", "how does the", "how does it",
    "introduction", "architecture", "design", "structure",
    "why was", "who uses", "what problem",
    "features", "capabilities", "getting started",
}


# Detailed or code-specific questions are searched with the question itself:
# expanding them into generic sub-queries ("project purpose description
# overview README features") buries the code they ask about.
_SPECIFIC_MAX_WORDS = 25
_CODE_TOKEN_RE = re.compile(
    r"`[^`]+`"                       # `inline code`
    r"|\b\w+\(\)"                    # call()
    r"|\b[a-z0-9]+_[a-z0-9_]+\b"     # snake_case
    r"|\b[A-Z][a-z0-9]+[A-Z]\w*\b"   # CamelCase
    r"|\b\w+\.\w+\b"                 # dotted.name / file.py
    r"|\w/\w"                        # path/segment
)


def _is_specific_question(question: str) -> bool:
    return len(question.split()) > _SPECIFIC_MAX_WORDS or bool(_CODE_TOKEN_RE.search(question))


def _signal_re(signals) -> re.Pattern:
    """Whole-word match: "use of" must not match "because of", "chain" not "LangChain"."""
    escaped = []
    for signal in signals:
        escaped.append(re.escape(signal))
    return re.compile(r"\b(?:" + "|".join(escaped) + r")\b")


_OVERVIEW_RE = _signal_re(_OVERVIEW_SIGNALS)
# The overview path searches with generic "purpose / entry point / architecture"
# queries. Only questions about the repo as a whole should get it; "what is X
# used for?" is a question about X.
_REPO_LEVEL_RE = re.compile(
    r"\b(?:this|the)\s+(?:repo|repository|project|codebase|code base|library)\b"
    r"|\barchitecture\b|\boverview\b|\bgetting started\b|\bhigh[- ]level\b"
    r"|\bmain (?:packages|modules|components|parts)\b"
)


# A question made only of these words plus the repo name asks about the whole repo.
_WHOLE_REPO_WORDS = {
    "what", "is", "are", "does", "do", "did", "explain", "describe", "introduce",
    "summarize", "summarise", "tell", "me", "about", "used", "for", "give", "an", "a",
    "the", "overview", "of", "exactly", "briefly", "simply", "in", "short", "please",
    "can", "you", "how", "it", "works", "work", "and", "why", "use", "who", "makes", "made",
}


def _repo_name_re(repo_name: str) -> re.Pattern:
    """The repo name as a whole word; "-", "_" and spaces are interchangeable."""
    words = []
    for word in re.split(r"[-_\s]+", repo_name.split("/")[-1].strip()):
        if word:
            words.append(re.escape(word))
    return re.compile(r"(?<![a-z0-9])" + r"[-_\s]*".join(words) + r"(?![a-z0-9])", re.IGNORECASE)


def is_overview_question(question: str, repo_name: str | None = None) -> bool:
    if repo_name and repo_name.strip():
        # The name itself (LangGraph) must not count as a code token.
        rest, count = _repo_name_re(repo_name).subn(" ", question)
        if count > 0:
            words = []
            for word in re.split(r"[^a-z]+", rest.lower()):
                if word:
                    words.append(word)
            if set(words) <= _WHOLE_REPO_WORDS:   # no other word is left
                return True
            question = rest
    q = question.lower()
    return (
        bool(_OVERVIEW_RE.search(q) or q.startswith("overview"))
        and bool(_REPO_LEVEL_RE.search(q))
        and not _is_specific_question(question)
    )


_FLOW_SIGNALS = ("trace", "path", "flow", "chain", "entry point")
_FLOW_RE = _signal_re(_FLOW_SIGNALS)


def is_flow_question(question: str) -> bool:
    q = question.lower()
    return bool(_FLOW_RE.search(q)) or bool(re.search(r"\bfrom\b.+\bto\b", q))


# ─── Deep/algorithmic question detection ─────────────────────────────────────

_DEEP_SIGNALS = {
    "algorithm", "shortest path", "pathfinding", "a*", "a star",
    "dijkstra", "bfs", "dfs", "traversal", "graph search",
    "dynamic programming", "recursion", "heuristic",
    "hidden", "hiddenly", "internally", "under the hood", "behind the scenes",
    "deep dive", "implementation detail",
    "data structure", "priority queue", "heap", "tree", "trie",
    "sorting", "caching", "memoization", "optimization",
    "logic", "core logic", "business logic", "workflow",
}
_DEEP_RE = re.compile(_signal_re(_DEEP_SIGNALS).pattern + r"|\bhow is\b.+\bimplemented\b")


def is_deep_question(question: str) -> bool:
    """Implementation-detail questions: a wider search and a longer answer."""
    q = question.lower()
    return bool(_DEEP_RE.search(q)) and not _is_specific_question(question)
