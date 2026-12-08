"""Integration tests against a real PostgreSQL. Skipped unless DATABASE_URL is set.

CI provides a postgres service container. Locally:
    DATABASE_URL=postgresql://user:pass@localhost:5432/dbname pytest tests/test_postgres.py
"""

import os
import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import Conflict, InsufficientStock, NotFound, PostgresStore

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL not set")


@pytest.fixture()
def store():
    s = PostgresStore(DSN)
    yield s
    s.close()


@pytest.fixture()
def sku():
    return f"T-{uuid.uuid4().hex[:12]}"


def test_crud_round_trip(store, sku):
    assert store.create_item(sku, "Test item", 10) == {"sku": sku, "name": "Test item", "quantity": 10}
    assert store.get_item(sku)["quantity"] == 10
    assert store.adjust_quantity(sku, -3)["quantity"] == 7
    assert any(i["sku"] == sku for i in store.list_items())
    store.delete_item(sku)
    with pytest.raises(NotFound):
        store.get_item(sku)


def test_conflict_and_not_found(store, sku):
    store.create_item(sku, "Test item", 1)
    with pytest.raises(Conflict):
        store.create_item(sku, "Again", 1)
    with pytest.raises(InsufficientStock):
        store.adjust_quantity(sku, -2)
    with pytest.raises(NotFound):
        store.adjust_quantity(f"{sku}-missing", 1)
    store.delete_item(sku)


def test_concurrent_adjustments_never_go_below_zero(store, sku):
    store.create_item(sku, "Contended", 10)
    results = []

    def take_one():
        try:
            store.adjust_quantity(sku, -1)
            results.append("ok")
        except InsufficientStock:
            results.append("insufficient")

    threads = [threading.Thread(target=take_one) for _ in range(25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count("ok") == 10
    assert results.count("insufficient") == 15
    assert store.get_item(sku)["quantity"] == 0
    store.delete_item(sku)


def test_api_uses_postgres_when_configured(sku):
    with TestClient(create_app(PostgresStore(DSN))) as c:
        assert c.get("/ready").json() == {"status": "ready", "store": "postgres"}
        assert c.post("/items", json={"sku": sku, "name": "Via API", "quantity": 2}).status_code == 201
        assert c.delete(f"/items/{sku}").status_code == 204
