"""The /health endpoint reports API and database status."""

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from dealdesk.db import get_session
from dealdesk.main import app


def test_health_ok_when_database_reachable(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


class _UnreachableDatabaseSession:
    """Stands in for a session whose database connection fails."""

    def execute(self, *args: object, **kwargs: object) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_health_returns_503_when_database_unreachable(client: TestClient) -> None:
    app.dependency_overrides[get_session] = lambda: _UnreachableDatabaseSession()

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"detail": "database unreachable"}
