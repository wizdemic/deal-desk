"""The clock API: read the clock, advance it, and refuse to go backwards."""

from fastapi.testclient import TestClient

from dealdesk.clock import SIM_START, week_start


def test_read_clock_starts_at_week_zero(client: TestClient) -> None:
    response = client.get("/api/clock")

    assert response.status_code == 200
    assert response.json()["current_week"] == 0
    assert response.json()["sim_now"] == SIM_START.isoformat().replace("+00:00", "Z")


def test_advance_moves_the_clock_and_is_remembered(client: TestClient) -> None:
    response = client.post("/api/clock/advance", json={"week": 3})

    assert response.status_code == 200
    assert response.json()["current_week"] == 3
    assert client.get("/api/clock").json()["current_week"] == 3
    assert response.json()["sim_now"].startswith(week_start(4).date().isoformat())
    assert response.json()["released"] == {}  # no scripted timeline in this test


def test_advancing_backwards_is_a_conflict(client: TestClient) -> None:
    client.post("/api/clock/advance", json={"week": 3})

    response = client.post("/api/clock/advance", json={"week": 2})

    assert response.status_code == 409
    assert "only moves forward" in response.json()["detail"]


def test_week_must_be_at_least_one(client: TestClient) -> None:
    response = client.post("/api/clock/advance", json={"week": 0})

    assert response.status_code == 422
