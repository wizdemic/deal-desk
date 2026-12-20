"""The brokers API and the X-Broker-Id header that stands in for login."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dealdesk.models import Broker


@pytest.fixture
def brokers(db: Session) -> list[Broker]:
    rows = [
        Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!"),
        Broker(name="Alex Tan", email="alex@dealdesk.test", password_hash="!"),
    ]
    db.add_all(rows)
    db.flush()
    return rows


def test_list_brokers_in_the_order_they_were_added(client: TestClient, brokers) -> None:
    response = client.get("/api/brokers")

    assert response.status_code == 200
    assert response.json() == [{"id": b.id, "name": b.name, "email": b.email} for b in brokers]


def test_me_is_the_broker_in_the_header(client: TestClient, brokers) -> None:
    alex = brokers[1]

    response = client.get("/api/brokers/me", headers={"X-Broker-Id": str(alex.id)})

    assert response.status_code == 200
    assert response.json()["name"] == "Alex Tan"


def test_me_without_a_header_asks_for_a_broker(client: TestClient, brokers) -> None:
    response = client.get("/api/brokers/me")

    assert response.status_code == 401
    assert "X-Broker-Id" in response.json()["detail"]


def test_me_with_an_unknown_broker_is_refused(client: TestClient, brokers) -> None:
    unknown = max(b.id for b in brokers) + 1

    response = client.get("/api/brokers/me", headers={"X-Broker-Id": str(unknown)})

    assert response.status_code == 401


def test_me_with_a_non_number_is_invalid(client: TestClient, brokers) -> None:
    response = client.get("/api/brokers/me", headers={"X-Broker-Id": "nigel"})

    assert response.status_code == 422
