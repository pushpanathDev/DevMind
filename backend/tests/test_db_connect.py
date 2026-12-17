"""Database connects must be bounded and retried.

The Supabase host is IPv6-only and the route drops some attempts (measured:
1 of 3 attempts timed out, the next two connected in 0.3 s). With no connect
timeout the app hung at "Waiting for application startup."
"""

import pytest

import app.db as db


class _Dialect:
    def __init__(self, failures):
        self.failures, self.calls = failures, 0

    def connect(self, *cargs, **cparams):
        self.calls += 1
        if self.calls <= self.failures:
            raise OSError("connection timeout expired")
        return "connection"


def test_postgres_connects_have_a_timeout():
    assert db._connect_args_for("postgresql+psycopg://u:p@host:5432/db") == {"connect_timeout": 10}
    assert db._connect_args_for("sqlite:///x.db") == {}


def test_transient_connect_failure_is_retried(monkeypatch):
    monkeypatch.setattr(db.time, "sleep", lambda s: None)
    dialect = _Dialect(failures=1)
    assert db._connect_with_retry(dialect, None, (), {}) == "connection"
    assert dialect.calls == 2


def test_gives_up_after_the_last_attempt(monkeypatch):
    monkeypatch.setattr(db.time, "sleep", lambda s: None)
    dialect = _Dialect(failures=99)
    with pytest.raises(OSError):
        db._connect_with_retry(dialect, None, (), {})
    assert dialect.calls == db._CONNECT_ATTEMPTS
