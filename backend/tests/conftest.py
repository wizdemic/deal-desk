"""Shared pytest fixtures: point the app at the dealdesk_test database."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from dealdesk.config import get_settings
from dealdesk.db import get_session
from dealdesk.main import app


@pytest.fixture(scope="session")
def test_engine() -> Iterator[Engine]:
    engine = create_engine(get_settings().test_database_url, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture
def db(test_engine: Engine) -> Iterator[Session]:
    """A session inside a transaction that is rolled back after the test.

    Nothing a test writes is ever committed, so the test database stays empty.
    """
    connection = test_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """Calls the API in-process, using the rolled-back `db` session for every request.

    Endpoints that commit only commit a savepoint, so nothing reaches the test database.
    """
    app.dependency_overrides[get_session] = lambda: db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
