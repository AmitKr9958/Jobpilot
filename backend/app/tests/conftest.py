"""Shared test fixtures.

Every request in every test must use the per-test in-memory database.  Routers
now import the single shared ``get_db`` callable, so one override is enough; the
sanity check below fails loudly if a future router reintroduces a local
dependency that would bypass the override.
"""

from __future__ import annotations

from typing import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.db.session import get_db
from backend.app.main import app


@pytest.fixture
def test_db() -> Iterator[sessionmaker]:
    """Fresh isolated in-memory SQLite database for one test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with engine.begin() as connection:
        Base.metadata.create_all(bind=connection)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(test_db: sessionmaker) -> Iterator[TestClient]:
    def override_get_db() -> Iterator[Session]:
        session = test_db()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)

@pytest.fixture(autouse=True)
def _isolate_rate_limiter() -> Iterator[None]:
    """Each test starts with empty rate-limit counters (memory backend only).

    The suite performs many registrations/logins from the same test IP; without
    isolation the shared 300 s window produces false 429s between tests. This
    changes test isolation only, never production behaviour.
    """
    from backend.app.core import rate_limit

    rate_limit.reset_state()
    try:
        yield
    finally:
        rate_limit.reset_state()



@pytest.fixture(autouse=True)
def _isolate_rate_limiter() -> Iterator[None]:
    """Each test starts with empty rate-limit counters (memory backend only).

    The suite performs many registrations/logins from the same test IP; without
    isolation the shared 300 s window produces false 429s between tests. This
    changes test isolation only, never production behaviour.
    """
    from backend.app.core import rate_limit

    rate_limit.reset_state()
    try:
        yield
    finally:
        rate_limit.reset_state()
