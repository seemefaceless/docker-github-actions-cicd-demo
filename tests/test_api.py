from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore

ITEM = {"sku": "MUG-001", "name": "Harbor Lane mug", "quantity": 24}


def client():
    return TestClient(create_app(MemoryStore()))


def test_health_and_ready():
    with client() as c:
        assert c.get("/health").json()["status"] == "ok"
        assert c.get("/ready").json() == {"status": "ready", "store": "memory"}


def test_create_and_get_item():
    with client() as c:
        r = c.post("/items", json=ITEM)
        assert r.status_code == 201
        assert r.json() == ITEM
        assert c.get("/items/MUG-001").json() == ITEM
        assert c.get("/items").json() == [ITEM]


def test_duplicate_sku_conflicts():
    with client() as c:
        assert c.post("/items", json=ITEM).status_code == 201
        assert c.post("/items", json=ITEM).status_code == 409


def test_unknown_sku_is_404():
    with client() as c:
        assert c.get("/items/NOPE").status_code == 404
        assert c.delete("/items/NOPE").status_code == 404
        assert c.post("/items/NOPE/adjust", json={"delta": 1}).status_code == 404


def test_adjust_up_down_and_floor_at_zero():
    with client() as c:
        c.post("/items", json=ITEM)
        assert c.post("/items/MUG-001/adjust", json={"delta": -4}).json()["quantity"] == 20
        assert c.post("/items/MUG-001/adjust", json={"delta": 5}).json()["quantity"] == 25
        too_much = c.post("/items/MUG-001/adjust", json={"delta": -26})
        assert too_much.status_code == 409
        assert c.get("/items/MUG-001").json()["quantity"] == 25


def test_delete_item():
    with client() as c:
        c.post("/items", json=ITEM)
        assert c.delete("/items/MUG-001").status_code == 204
        assert c.get("/items/MUG-001").status_code == 404


def test_validation_rejects_bad_input():
    with client() as c:
        for bad in (
            {"sku": "has space", "name": "x", "quantity": 1},
            {"sku": "OK-1", "name": "", "quantity": 1},
            {"sku": "OK-1", "name": "x", "quantity": -1},
            {"sku": "OK-1", "name": "x"},
        ):
            assert c.post("/items", json=bad).status_code == 422, bad


def test_ready_reports_503_when_the_store_fails():
    class Broken(MemoryStore):
        kind = "broken"

        def ping(self):
            raise RuntimeError("down")

    with TestClient(create_app(Broken())) as c:
        r = c.get("/ready")
        assert r.status_code == 503
        assert r.json() == {"status": "unavailable", "store": "broken"}
        assert c.get("/health").status_code == 200
