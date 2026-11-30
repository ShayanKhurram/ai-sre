"""Public API: browse, cart, checkout. Proxies to inventory and orders."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from shoplite.common.config import env_float, env_str
from shoplite.common.metrics import DEPENDENCY_DURATION
from shoplite.common.web import create_app, forward_headers
from shoplite.gateway.ratelimit import RateLimiter

SERVICE = "gateway"
log = logging.getLogger(SERVICE)


class CartItem(BaseModel):
    sku: str = Field(max_length=40)
    quantity: int = Field(ge=1, le=10)


class CheckoutRequest(BaseModel):
    cart_id: str = Field(max_length=64)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    timeout = env_float("UPSTREAM_TIMEOUT_S", 10)
    async with (
        # No keep-alive to orders: a Service balances connections, not requests, so reused
        # connections would pin traffic to old pods and defeat autoscaling.
        httpx.AsyncClient(
            base_url=env_str("ORDERS_URL", "http://orders:8000"),
            timeout=timeout,
            limits=httpx.Limits(max_keepalive_connections=0),
        ) as orders,
        httpx.AsyncClient(
            base_url=env_str("INVENTORY_URL", "http://inventory:8000"), timeout=timeout
        ) as inventory,
    ):
        app.state.clients = {"orders": orders, "inventory": inventory}
        yield


app = create_app(SERVICE, lifespan)
limiter = RateLimiter(env_float("RATE_LIMIT_RPS", 300), env_float("RATE_LIMIT_BURST", 600))


@app.middleware("http")
async def rate_limit(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if request.url.path.startswith("/api/"):
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
    return await call_next(request)


async def proxy(request: Request, upstream: str, method: str, path: str, **kwargs: Any) -> Response:
    client: httpx.AsyncClient = request.app.state.clients[upstream]
    started = time.perf_counter()
    outcome = "error"
    try:
        result = await client.request(method, path, headers=forward_headers(), **kwargs)
        outcome = "error" if result.status_code >= 500 else "ok"
    except httpx.TimeoutException:
        log.error("upstream %s timed out", upstream, extra={"upstream": upstream})
        return JSONResponse({"detail": f"{upstream} timed out"}, status_code=504)
    except httpx.TransportError as exc:
        log.error("upstream %s unreachable: %s", upstream, exc, extra={"upstream": upstream})
        return JSONResponse({"detail": f"{upstream} unavailable"}, status_code=503)
    finally:
        DEPENDENCY_DURATION.labels(SERVICE, upstream, outcome).observe(
            time.perf_counter() - started
        )
    if result.status_code >= 500:
        log.error(
            "upstream %s returned HTTP %s",
            upstream,
            result.status_code,
            extra={"upstream": upstream},
        )
        # 503 passes through; any other upstream failure is a bad gateway.
        status = 503 if result.status_code == 503 else 502
        return JSONResponse({"detail": f"{upstream} error"}, status_code=status)
    return Response(
        result.content,
        status_code=result.status_code,
        media_type=result.headers.get("content-type"),
    )


@app.get("/api/products")
async def list_products(request: Request) -> Response:
    return await proxy(request, "inventory", "GET", "/items")


@app.get("/api/products/{sku}")
async def get_product(sku: str, request: Request) -> Response:
    return await proxy(request, "inventory", "GET", f"/items/{quote(sku, safe='')}")


@app.post("/api/cart/{cart_id}/items")
async def add_to_cart(cart_id: str, item: CartItem, request: Request) -> Response:
    path = f"/carts/{quote(cart_id, safe='')}/items"
    return await proxy(request, "orders", "POST", path, json=item.model_dump())


@app.get("/api/cart/{cart_id}")
async def get_cart(cart_id: str, request: Request) -> Response:
    return await proxy(request, "orders", "GET", f"/carts/{quote(cart_id, safe='')}")


@app.post("/api/checkout")
async def checkout(body: CheckoutRequest, request: Request) -> Response:
    return await proxy(request, "orders", "POST", "/checkout", json=body.model_dump())


@app.get("/api/orders/{order_id}")
async def get_order(order_id: int, request: Request) -> Response:
    return await proxy(request, "orders", "GET", f"/orders/{order_id}")
