"""Stock levels and reservations. Depends on Postgres, with a Redis cache."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from shoplite.common.config import env_float, env_int, env_str
from shoplite.common.db import create_pool, report_pool_stats
from shoplite.common.web import background, create_app
from shoplite.inventory import availability
from shoplite.inventory.cache import ItemCache

SERVICE = "inventory"
log = logging.getLogger(SERVICE)


class Reservation(BaseModel):
    sku: str = Field(max_length=40)
    quantity: int = Field(ge=1, le=10)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = create_pool(SERVICE, default_size=10)
    await pool.open(wait=False)
    timeout = env_float("REDIS_TIMEOUT_MS", 500) / 1000
    redis = Redis(
        host=env_str("REDIS_HOST", "redis"),
        port=env_int("REDIS_PORT", 6379),
        socket_timeout=timeout,
        socket_connect_timeout=timeout,
        retry=Retry(NoBackoff(), 0),
        decode_responses=True,
    )
    app.state.pool = pool
    app.state.cache = ItemCache(redis, env_int("CACHE_TTL_S", 30))
    stats = background(report_pool_stats(SERVICE, pool))
    try:
        yield
    finally:
        stats.cancel()
        await redis.aclose()
        await pool.close()


app = create_app(SERVICE, lifespan)


@app.exception_handler(PoolTimeout)
async def pool_timeout(request: Request, exc: PoolTimeout) -> JSONResponse:
    size = request.app.state.pool.max_size
    log.error("database pool timeout: %s (pool_size=%s)", exc, size, extra={"pool_size": size})
    return JSONResponse({"detail": "database unavailable"}, status_code=503)


@app.exception_handler(psycopg.OperationalError)
async def database_error(request: Request, exc: psycopg.OperationalError) -> JSONResponse:
    log.error("database error: %s", exc)
    return JSONResponse({"detail": "database unavailable"}, status_code=503)


@app.get("/items")
async def list_items(request: Request) -> list[dict[str, Any]]:
    async with request.app.state.pool.connection() as conn:
        cursor = await conn.execute("SELECT sku, name, price_cents FROM stock ORDER BY sku")
        rows: list[dict[str, Any]] = await cursor.fetchall()
    return rows


@app.get("/items/{sku}")
async def get_item(sku: str, request: Request) -> dict[str, Any]:
    cache: ItemCache = request.app.state.cache
    cached = await cache.get(sku)
    if cached is not None:
        return cached
    async with request.app.state.pool.connection() as conn:
        cursor = await conn.execute(
            "SELECT sku, name, price_cents, available FROM stock WHERE sku = %s", (sku,)
        )
        item: dict[str, Any] | None = await cursor.fetchone()
    if item is None:
        raise HTTPException(404, "unknown sku")
    await cache.put(sku, item)
    return item


@app.post("/reservations", status_code=201)
async def reserve(body: Reservation, request: Request) -> dict[str, Any]:
    async with request.app.state.pool.connection() as conn, conn.transaction():
        cursor = await conn.execute(
            "SELECT sku, price_cents, available FROM stock WHERE sku = %s FOR UPDATE",
            (body.sku,),
        )
        item = await cursor.fetchone()
        if item is None:
            raise HTTPException(404, "unknown sku")
        remaining = availability.remaining_after(item, body.quantity)
        await conn.execute("UPDATE stock SET available = %s WHERE sku = %s", (remaining, body.sku))
    return {"sku": body.sku, "quantity": body.quantity, "unit_price_cents": item["price_cents"]}
