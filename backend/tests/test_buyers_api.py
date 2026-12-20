"""The buyers list used by pickers."""

from dealdesk.clock import SIM_START
from dealdesk.models import Broker, Buyer


def test_buyers_by_name_without_merged_records(db, client):
    nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
    db.add(nigel)
    db.flush()
    ben, ava, old = (
        Buyer(
            display_name=name, company=company, created_by_broker_id=nigel.id, created_at=SIM_START
        )
        for name, company in (
            ("Ben Okafor", None),
            ("Ava Lindqvist", "Northfold Capital"),
            ("Ava L", None),
        )
    )
    db.add_all([ben, ava, old])
    db.flush()
    old.merged_into_id = ava.id
    db.flush()

    assert client.get("/api/buyers").json() == [
        {"id": ava.id, "name": "Ava Lindqvist", "company": "Northfold Capital"},
        {"id": ben.id, "name": "Ben Okafor", "company": None},
    ]


def test_no_buyers_yet(client):
    assert client.get("/api/buyers").json() == []
