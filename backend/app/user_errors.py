"""Turn exceptions into short messages a user can act on.

Raw exception text (status codes, JSON bodies, stack details) belongs in the
logs, not in the chat window. Callers log the exception, then send
friendly_error(exc) to the client.
"""

from __future__ import annotations


class UserFacingError(RuntimeError):
    """An error whose message is already written for the user."""


def _status(exc: BaseException) -> int | None:
    return getattr(exc, "status_code", None)


def _is_timeout(exc: BaseException) -> bool:
    return (
        isinstance(exc, TimeoutError)
        or "timeout" in type(exc).__name__.lower()
        or "timed out" in str(exc).lower()
    )


def is_rate_limit(exc: BaseException) -> bool:
    """True for a 429 of an API and for groq_client.PoolExhaustedError, which has the same status code."""
    return _status(exc) == 429 or "429" in str(exc)


def _is_too_large(exc: BaseException) -> bool:
    return _status(exc) == 413 or "Request too large" in str(exc)


def _is_connection(exc: BaseException) -> bool:
    return isinstance(exc, ConnectionError) or "connection" in str(exc).lower()


def friendly_error(exc: BaseException, doing: str = "answering") -> str:
    """A complete sentence to show the user. doing: what the app was busy with."""
    if isinstance(exc, UserFacingError):
        return str(exc)
    if _is_too_large(exc):
        return "The request was too large for the AI service. Try a narrower question."
    if is_rate_limit(exc):
        return "The AI service is rate-limited right now. Please try again in a minute."
    if _is_timeout(exc):
        return "A service took too long to respond. Please try again in a minute."
    if _is_connection(exc):
        return "Couldn't reach a required service. Please try again in a minute."
    return f"Something went wrong while {doing}. Please try again."
