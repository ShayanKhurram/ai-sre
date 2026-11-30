"""Create and list orders. Depends on Postgres, inventory and payments."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import psycopg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field

from shoplite.common.config import env_float, env_int, env_str
from shoplite.common.db import create_pool, report_pool_stats
from shoplite.common.metrics import DEPENDENCY_DURATION
from shoplite.common.web import background, create_app, forward_headers
from shoplite.orders import pricing, store

SERVICE = "orders"
log = logging.getLogger(SERVICE)


class CartItem(BaseModel):
    sku: str = Field(max_length=40)
    quantity: int = Field(ge=1, le=10)


class CheckoutRequest(BaseModel):
    cart_id: str = Field(max_length=64)


async def prune_forever(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(300)
        try:
            async with app.state.pool.connection() as conn:
                await store.prune(conn, env_int("ORDER_RETENTION_MINUTES", 30))
        except (psycopg.Error, PoolTimeout) as exc:
            log.warning("order cleanup skipped: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = create_pool(SERVICE, default_size=20)
    # Do not block startup on the database; the pool keeps retrying in the background.
    await pool.open(wait=False)
    timeout = env_float("UPSTREAM_TIMEOUT_S", 8)
    async with (
        httpx.AsyncClient(
            base_url=env_str("INVENTORY_URL", "http://inventory:8000"), timeout=timeout
        ) as inventory,
        httpx.AsyncClient(
            base_url=env_str("PAYMENTS_URL", "http://payments:8000"), timeout=timeout
        ) as payments,
    ):
        app.state.pool = pool
        app.state.inventory = inventory
        app.state.payments = payments
        tasks = [background(report_pool_stats(SERVICE, pool)), background(prune_forever(app))]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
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


async def call(client: httpx.AsyncClient, dependency: str, path: str, body: dict[str, Any]) -> Any:
    started = time.perf_counter()
    outcome = "error"
    try:
        response = await client.post(path, json=body, headers=forward_headers())
        outcome = "error" if response.status_code >= 500 else "ok"
    except httpx.TransportError as exc:
        log.error(
            "%s request failed: %s: %s",
            dependency,
            type(exc).__name__,
            exc,
            extra={"upstream": dependency},
        )
        raise HTTPException(502, f"{dependency} unavailable") from exc
    finally:
        DEPENDENCY_DURATION.labels(SERVICE, dependency, outcome).observe(
            time.perf_counter() - started
        )
    if response.status_code >= 400:
        log.error(
            "%s returned HTTP %s",
            dependency,
            response.status_code,
            extra={"upstream": dependency},
        )
        if response.status_code in (404, 409):
            raise HTTPException(response.status_code, f"{dependency} rejected the request")
        raise HTTPException(502, f"{dependency} error")
    return response.json()


@app.post("/carts/{cart_id}/items", status_code=201)
async def add_item(cart_id: str, item: CartItem, request: Request) -> dict[str, Any]:
    async with request.app.state.pool.connection() as conn:
        await store.add_cart_item(conn, cart_id, item.sku, item.quantity)
    return {"cart_id": cart_id, "sku": item.sku, "quantity": item.quantity}


@app.get("/carts/{cart_id}")
async def get_cart(cart_id: str, request: Request) -> dict[str, Any]:
    async with request.app.state.pool.connection() as conn:
        items = await store.cart_items(conn, cart_id)
    return {"cart_id": cart_id, "items": items}


@app.post("/checkout", status_code=201)
async def checkout(body: CheckoutRequest, request: Request) -> dict[str, Any]:
    state = request.app.state
    # The connection and its transaction stay open across the downstream calls, so a
    # failed payment rolls the order back. This makes checkout sensitive to pool size.
    async with state.pool.connection() as conn, conn.transaction():
        items = await store.cart_items(conn, body.cart_id, lock=True)
        if not items:
            raise HTTPException(400, "cart is empty")
        lines: list[pricing.PricedLine] = []
        for item in items:
            reserved = await call(
                state.inventory,
                "inventory",
                "/reservations",
                {"sku": item["sku"], "quantity": item["quantity"]},
            )
            lines.append(
                {
                    "sku": item["sku"],
                    "quantity": item["quantity"],
                    "unit_price_cents": reserved["unit_price_cents"],
                }
            )
        total = pricing.order_total(lines)
        order_id = await store.create_order(conn, total, lines)
        await call(
            state.payments, "payments", "/charges", {"order_id": order_id, "amount_cents": total}
        )
        await store.mark_paid(conn, order_id, body.cart_id)
    log.info("order paid", extra={"order_id": order_id})
    return {"order_id": order_id, "status": "paid", "total_cents": total}


@app.get("/orders/{order_id}")
async def read_order(order_id: int, request: Request) -> dict[str, Any]:
    async with request.app.state.pool.connection() as conn:
        order = await store.get_order(conn, order_id)
    if order is None:
        raise HTTPException(404, "order not found")
    return order


@app.get("/orders")
async def read_orders(
    request: Request, limit: int = Query(20, ge=1, le=100)
) -> list[dict[str, Any]]:
    async with request.app.state.pool.connection() as conn:
        return await store.list_orders(conn, limit)
