"""Tests never touch the real database unless marked with @pytest.mark.db."""

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool, StaticPool

import app.db as db


def pytest_configure(config):
    config.addinivalue_line("markers", "db: test uses a real database (throwaway schema)")


def _blocked(*args, **kwargs):
    raise RuntimeError("test touched the real database; patch it or mark the test with @pytest.mark.db")


@pytest.fixture(autouse=True)


def block_database(request, monkeypatch):
    if request.node.get_closest_marker("db") is None:
        monkeypatch.setattr(db._engine.pool, "connect", _blocked)


@pytest.fixture
def memory_db():
    """The app on an empty in-memory database."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    db.Base.metadata.create_all(engine)
    db.SessionLocal.configure(bind=engine)
    yield
    db.SessionLocal.configure(bind=db._engine)
    engine.dispose()


@pytest.fixture
def schema():
    # Own engine without the app's retry listener: one connect attempt.
    admin = create_engine(db._database_url, poolclass=NullPool, connect_args=db._connect_args_for(db._database_url))
    try:
        conn = admin.connect()
    except Exception as exc:
        pytest.skip(f"database not reachable: {type(exc).__name__}")
    conn.close()

    name = "test_" + uuid.uuid4().hex[:8]
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{name}"'))
    try:
        test_engine = db._engine.execution_options(schema_translate_map={None: name})
        db.Base.metadata.create_all(test_engine)
        db.SessionLocal.configure(bind=test_engine)
        yield name
    finally:
        db.SessionLocal.configure(bind=db._engine)
        db._engine.dispose()
        assert name.startswith("test_")
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{name}" CASCADE'))
        admin.dispose()
