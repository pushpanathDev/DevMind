"""Query rewriting for retrieval: follow-up questions and long multi-part questions."""

from __future__ import annotations

import logging

logger = logging.getLogger("devmind.retrieval.query_rewriter")

# ─── Chat follow-ups ──────────────────────────────────────────────────────────
# "Which agent uses it?" can't be searched as is: "it" is in the history. The
# helper model rewrites the follow-up into a standalone question for retrieval;
# the answer step still gets the original question and the history.

_STANDALONE_PROMPT = """\
Rewrite the user's last question so it can be understood without the
conversation: replace words like "it", "that", "this function" with the code
names they refer to. Keep the meaning. Output only the rewritten question.

Conversation:
{history}

Last question: {question}

Rewritten question:"""
_STANDALONE_TIMEOUT_S = 15


def standalone_question(question: str, history: list[dict] | None) -> str:
    """The question rewritten to stand alone, for searching. Never raises."""
    if not history:
        return question
    previous = ""   # the last question of the user
    for turn in reversed(history):
        if turn.get("role") == "user":
            previous = turn["content"]
            break
    fallback = f"{previous} {question}".strip()
    lines = []
    for turn in history[-4:]:
        lines.append(f"{turn['role']}: {turn['content']}")
    try:
        from ..llm.groq_client import helper_chat

        text = helper_chat(
            [{"role": "user", "content": _STANDALONE_PROMPT.format(
                history="\n".join(lines), question=question,
            )}],
            300,
            temperature=0.0,
            timeout=_STANDALONE_TIMEOUT_S,
        ).strip().strip('"')
        if text and len(text) <= 500 and "\n" not in text:
            logger.debug("Follow-up rewritten: %.80s -> %.120s", question, text)
            return text
    except Exception as exc:  # noqa: BLE001 — fall back to plain context
        logger.warning("Follow-up rewrite failed; searching with the previous question added: %s", exc)
    return fallback


# ─── Long multi-part questions ────────────────────────────────────────────────
# 2026-10-30: a 120-word question asking to trace compile -> loop -> node ->
# state update -> checkpoint -> resume was searched as one query; the hits were
# a mix (StateGraph schema, ExecutionInfo, BaseStore.get) and no stage had its
# code. One short search per part finds each part.

_DECOMPOSE_PROMPT = """\
Split this question about a code repository into {min_n} to {max_n} short search
queries, one for each step, stage or part it asks about, in the order asked.
Write each query as a plain description of what that code does, 4 to 10 words,
e.g. "compile the graph into a runnable object" or "main loop that runs each
step". Use a function, class or file name only if the question itself gives it;
never invent one. No "search for", no quotes. Do not answer the question.

Question: {question}

Reply with JSON only: {{"queries": ["...", "..."]}}"""
_DECOMPOSE_TIMEOUT_S = 15
_DECOMPOSE_MIN = 3
_DECOMPOSE_MAX = 6


def decompose(question: str) -> list[str]:
    """Short search queries, one per part of a long question; [] if the split failed."""
    import json

    try:
        from ..llm.groq_client import helper_chat

        text = helper_chat(
            [{"role": "user", "content": _DECOMPOSE_PROMPT.format(
                question=question, min_n=_DECOMPOSE_MIN, max_n=_DECOMPOSE_MAX,
            )}],
            600,
            temperature=0.0,
            timeout=_DECOMPOSE_TIMEOUT_S,
        )
        start = text.find("{")
        end = text.rfind("}")
        if start < 0:
            return []
        reply = json.loads(text[start:end + 1])
        queries = []
        for query in reply.get("queries", []):
            if isinstance(query, str) and 2 <= len(query.strip()) <= 200 and query.strip() not in queries:
                queries.append(query.strip())
        queries = queries[:_DECOMPOSE_MAX]
        if len(queries) >= 2:
            logger.info("Question split into %d searches: %s", len(queries), queries)
            return queries
    except Exception as exc:  # noqa: BLE001 — the question is searched whole
        logger.warning("Question split failed; searching it whole: %s", exc)
    return []
