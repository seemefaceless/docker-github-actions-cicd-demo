"""Storage backends for the inventory API.

`MemoryStore` needs nothing and powers local runs and most tests.
`PostgresStore` is used when DATABASE_URL is set (docker compose, CI integration tests).
Both implement the same small interface so the API code does not care which one it gets.
"""

from __future__ import annotations

import threading
from typing import Protocol


class NotFound(Exception):
    """The SKU does not exist."""


class Conflict(Exception):
    """The SKU already exists."""


class InsufficientStock(Exception):
    """An adjustment would take the quantity below zero."""


Item = dict  # {"sku": str, "name": str, "quantity": int}


class Store(Protocol):
    kind: str

    def ping(self) -> None: ...
    def list_items(self) -> list[Item]: ...
    def get_item(self, sku: str) -> Item: ...
    def create_item(self, sku: str, name: str, quantity: int) -> Item: ...
    def adjust_quantity(self, sku: str, delta: int) -> Item: ...
    def delete_item(self, sku: str) -> None: ...
    def close(self) -> None: ...


class MemoryStore:
    kind = "memory"

    def __init__(self) -> None:
        self._items: dict[str, Item] = {}
        self._lock = threading.Lock()

    def ping(self) -> None:
        return None

    def list_items(self) -> list[Item]:
        with self._lock:
            return [dict(v) for _, v in sorted(self._items.items())]

    def get_item(self, sku: str) -> Item:
        with self._lock:
            if sku not in self._items:
                raise NotFound(sku)
            return dict(self._items[sku])

    def create_item(self, sku: str, name: str, quantity: int) -> Item:
        with self._lock:
            if sku in self._items:
                raise Conflict(sku)
            self._items[sku] = {"sku": sku, "name": name, "quantity": quantity}
            return dict(self._items[sku])

    def adjust_quantity(self, sku: str, delta: int) -> Item:
        with self._lock:
            if sku not in self._items:
                raise NotFound(sku)
            new_quantity = self._items[sku]["quantity"] + delta
            if new_quantity < 0:
                raise InsufficientStock(sku)
            self._items[sku]["quantity"] = new_quantity
            return dict(self._items[sku])

    def delete_item(self, sku: str) -> None:
        with self._lock:
            if self._items.pop(sku, None) is None:
                raise NotFound(sku)

    def close(self) -> None:
        return None


SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    sku        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    quantity   INTEGER NOT NULL CHECK (quantity >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class PostgresStore:
    kind = "postgres"

    def __init__(self, dsn: str) -> None:
        # Imported here so the in-memory path works without a database driver installed.
        from psycopg_pool import ConnectionPool

        self._pool = ConnectionPool(dsn, min_size=1, max_size=5, open=False, kwargs={"autocommit": True})
        self._pool.open(wait=True, timeout=30)
        with self._pool.connection() as conn:
            conn.execute(SCHEMA)

    def ping(self) -> None:
        with self._pool.connection() as conn:
            conn.execute("SELECT 1")

    def list_items(self) -> list[Item]:
        with self._pool.connection() as conn:
            rows = conn.execute("SELECT sku, name, quantity FROM items ORDER BY sku").fetchall()
        return [{"sku": r[0], "name": r[1], "quantity": r[2]} for r in rows]

    def get_item(self, sku: str) -> Item:
        with self._pool.connection() as conn:
            row = conn.execute("SELECT sku, name, quantity FROM items WHERE sku = %s", (sku,)).fetchone()
        if row is None:
            raise NotFound(sku)
        return {"sku": row[0], "name": row[1], "quantity": row[2]}

    def create_item(self, sku: str, name: str, quantity: int) -> Item:
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO items (sku, name, quantity) VALUES (%s, %s, %s) "
                "ON CONFLICT (sku) DO NOTHING RETURNING sku, name, quantity",
                (sku, name, quantity),
            ).fetchone()
        if row is None:
            raise Conflict(sku)
        return {"sku": row[0], "name": row[1], "quantity": row[2]}

    def adjust_quantity(self, sku: str, delta: int) -> Item:
        # One atomic UPDATE: the CHECK-equivalent condition lives in the WHERE clause, so concurrent
        # adjustments cannot take stock below zero.
        with self._pool.connection() as conn:
            row = conn.execute(
                "UPDATE items SET quantity = quantity + %s WHERE sku = %s AND quantity + %s >= 0 "
                "RETURNING sku, name, quantity",
                (delta, sku, delta),
            ).fetchone()
            if row is None:
                exists = conn.execute("SELECT 1 FROM items WHERE sku = %s", (sku,)).fetchone()
                raise InsufficientStock(sku) if exists else NotFound(sku)
        return {"sku": row[0], "name": row[1], "quantity": row[2]}

    def delete_item(self, sku: str) -> None:
        with self._pool.connection() as conn:
            cur = conn.execute("DELETE FROM items WHERE sku = %s", (sku,))
            if cur.rowcount == 0:
                raise NotFound(sku)

    def close(self) -> None:
        self._pool.close()


def make_store(database_url: str | None) -> Store:
    return PostgresStore(database_url) if database_url else MemoryStore()
