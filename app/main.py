"""Harbor Lane Inventory: a small demo API (fictional business) used to show Docker and CI/CD."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .store import Conflict, InsufficientStock, NotFound, Store, make_store

SKU_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"

VERSION = os.environ.get("APP_VERSION", "dev")


class ItemIn(BaseModel):
    sku: str = Field(pattern=SKU_PATTERN, examples=["MUG-001"])
    name: str = Field(min_length=1, max_length=120, examples=["Harbor Lane mug"])
    quantity: int = Field(ge=0, le=1_000_000, examples=[24])


class Adjustment(BaseModel):
    delta: int = Field(ge=-1_000_000, le=1_000_000, examples=[-3])


def create_app(store: Store | None = None) -> FastAPI:
    """App factory. Tests inject a store; production builds one from DATABASE_URL."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.store = store or make_store(os.environ.get("DATABASE_URL"))
        try:
            yield
        finally:
            app.state.store.close()

    app = FastAPI(
        title="Harbor Lane Inventory (demo)",
        description="Fictional inventory API. No real business or data.",
        version=VERSION,
        lifespan=lifespan,
    )

    def db(request: Request) -> Store:
        return request.app.state.store

    @app.get("/health", tags=["ops"])
    def health():
        """Liveness: the process is up. Does not touch the database."""
        return {"status": "ok", "version": VERSION}

    @app.get("/ready", tags=["ops"])
    def ready(request: Request):
        """Readiness: the storage backend answers."""
        s = db(request)
        try:
            s.ping()
        except Exception:
            return JSONResponse({"status": "unavailable", "store": s.kind}, status_code=503)
        return {"status": "ready", "store": s.kind}

    @app.get("/items", tags=["items"])
    def list_items(request: Request):
        return db(request).list_items()

    @app.post("/items", status_code=201, tags=["items"])
    def create_item(item: ItemIn, request: Request):
        try:
            return db(request).create_item(item.sku, item.name, item.quantity)
        except Conflict:
            raise HTTPException(status_code=409, detail="sku already exists") from None

    @app.get("/items/{sku}", tags=["items"])
    def get_item(sku: str, request: Request):
        try:
            return db(request).get_item(sku)
        except NotFound:
            raise HTTPException(status_code=404, detail="sku not found") from None

    @app.post("/items/{sku}/adjust", tags=["items"])
    def adjust(sku: str, adj: Adjustment, request: Request):
        try:
            return db(request).adjust_quantity(sku, adj.delta)
        except NotFound:
            raise HTTPException(status_code=404, detail="sku not found") from None
        except InsufficientStock:
            raise HTTPException(status_code=409, detail="not enough stock") from None

    @app.delete("/items/{sku}", status_code=204, tags=["items"])
    def delete_item(sku: str, request: Request):
        try:
            db(request).delete_item(sku)
        except NotFound:
            raise HTTPException(status_code=404, detail="sku not found") from None

    return app


app = create_app()
