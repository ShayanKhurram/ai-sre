"""Unit tests for ShopLite. No network, database or cluster: dependencies are faked."""

from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout
from redis.exceptions import ConnectionError as RedisConnectionError

from shoplite.common.leak import chunk_bytes
from shoplite.common.logs import JsonFormatter
from shoplite.common.web import create_app
from shoplite.fake_provider import main as fake_provider
from shoplite.gateway import main as gateway
from shoplite.gateway.ratelimit import RateLimiter
from shoplite.inventory import availability
from shoplite.inventory.cache import ItemCache
from shoplite.orders import main as orders
from shoplite.orders import pricing, store
from shoplite.payments import provider

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def captured_logs(monkeypatch: pytest.MonkeyPatch) -> Any:
    # create_app() would otherwise replace the root handlers, including this one.
    monkeypatch.setattr("shoplite.common.web.setup_logging", lambda *args: None)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter("test"))
    root = logging.getLogger()
    previous = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    def read() -> list[dict[str, Any]]:
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    yield read
    root.removeHandler(handler)
    root.setLevel(previous)


def client_for(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://dep")


def load_faulty(service: str, module: str) -> ModuleType:
    path = ROOT / "shoplite" / "faulty" / service / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"faulty_{service}_{module}", path)
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


# --- shared app behaviour -------------------------------------------------------


def test_access_log_has_trace_id_route_status_latency(captured_logs: Any) -> None:
    app = create_app("probe")

    @app.get("/things/{thing_id}")
    async def thing(thing_id: str) -> dict[str, str]:
        return {"id": thing_id}

    with TestClient(app) as client:
        response = client.get("/things/42", headers={"x-request-id": "req-1"})
    assert response.headers["x-request-id"] == "req-1"
    entry = next(e for e in captured_logs() if e["message"] == "request completed")
    assert entry["route"] == "/things/{thing_id}"
    assert entry["status"] == 200
    assert entry["request_id"] == "req-1"
    assert len(entry["trace_id"]) == 32
    assert entry["latency_ms"] >= 0


def test_unhandled_error_is_logged_counted_and_returns_500(captured_logs: Any) -> None:
    app = create_app("boomer")

    @app.get("/boom")
    async def boom() -> None:
        raise KeyError("promotion")

    with TestClient(app) as client:
        assert client.get("/boom").status_code == 500
        metrics = client.get("/metrics").text
    error = next(e for e in captured_logs() if e["message"].startswith("unhandled error"))
    assert "KeyError" in error["message"] and "Traceback" in error["exception"]
    assert (
        'http_requests_total{method="GET",route="/boom",service="boomer",status="500"} 1.0'
        in metrics
    )


def test_health_endpoints_and_unmatched_routes() -> None:
    with TestClient(create_app("healthy")) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 200
        client.get("/nope/12345")
        metrics = client.get("/metrics").text
    assert 'route="unmatched",service="healthy"' in metrics
    assert "12345" not in metrics


def test_leak_is_off_by_default_and_sized_per_minute() -> None:
    assert chunk_bytes(0) == 0
    assert chunk_bytes(60) == 1024 * 1024


# --- gateway ----------------------------------------------------------------------


def test_rate_limiter_blocks_then_refills() -> None:
    now = [0.0]
    limiter = RateLimiter(rate_per_s=1, burst=2, clock=lambda: now[0])
    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]
    assert limiter.allow("b")
    now[0] = 1.0
    assert limiter.allow("a")


@pytest.mark.parametrize(("upstream_status", "expected"), [(500, 502), (503, 503), (409, 409)])
def test_gateway_maps_upstream_status(upstream_status: int, expected: int) -> None:
    client = client_for(lambda request: httpx.Response(upstream_status, json={}))
    gateway.app.state.clients = {"orders": client, "inventory": client}
    response = TestClient(gateway.app).post("/api/checkout", json={"cart_id": "c1"})
    assert response.status_code == expected


@pytest.mark.parametrize(
    ("error", "expected"), [(httpx.ConnectError("refused"), 503), (httpx.ReadTimeout("slow"), 504)]
)
def test_gateway_maps_transport_errors(error: Exception, expected: int) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise error

    client = client_for(fail)
    gateway.app.state.clients = {"orders": client, "inventory": client}
    assert TestClient(gateway.app).get("/api/products").status_code == expected


# --- orders ------------------------------------------------------------------------


class FakeConn:
    def __init__(self) -> None:
        self.committed = False
        self.rolled_back = False

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        try:
            yield
        except BaseException:
            self.rolled_back = True
            raise
        self.committed = True


class FakePool:
    max_size = 1

    def __init__(self, error: Exception | None = None) -> None:
        self.conn = FakeConn()
        self.error = error

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[FakeConn]:
        if self.error:
            raise self.error
        yield self.conn


@pytest.fixture
def fake_store(monkeypatch: pytest.MonkeyPatch) -> None:
    async def cart_items(conn: Any, cart_id: str, lock: bool = False) -> list[dict[str, Any]]:
        return [{"sku": "SKU-001", "quantity": 2}]

    async def create_order(conn: Any, total: int, lines: Any) -> int:
        return 7

    async def mark_paid(conn: Any, order_id: int, cart_id: str) -> None:
        return None

    monkeypatch.setattr(store, "cart_items", cart_items)
    monkeypatch.setattr(store, "create_order", create_order)
    monkeypatch.setattr(store, "mark_paid", mark_paid)


def wire_orders(pool: FakePool, payment_status: int = 201, inventory_status: int = 201) -> None:
    orders.app.state.pool = pool
    orders.app.state.inventory = client_for(
        lambda r: httpx.Response(inventory_status, json={"unit_price_cents": 500})
    )
    orders.app.state.payments = client_for(lambda r: httpx.Response(payment_status, json={}))


def checkout() -> httpx.Response:
    return TestClient(orders.app).post("/checkout", json={"cart_id": "c1"})


def test_checkout_commits_when_payment_succeeds(fake_store: None) -> None:
    pool = FakePool()
    wire_orders(pool)
    response = checkout()
    assert response.status_code == 201
    assert response.json() == {"order_id": 7, "status": "paid", "total_cents": 1000}
    assert pool.conn.committed


@pytest.mark.parametrize("failing", ["payment_status", "inventory_status"])
def test_checkout_rolls_back_when_a_dependency_fails(fake_store: None, failing: str) -> None:
    pool = FakePool()
    wire_orders(pool, **{failing: 500})
    assert checkout().status_code == 502
    assert pool.conn.rolled_back and not pool.conn.committed


def test_pool_exhaustion_returns_503_and_logs_pool_size(captured_logs: Any) -> None:
    wire_orders(FakePool(PoolTimeout("couldn't get a connection after 2.00 sec")))
    assert checkout().status_code == 503
    messages = [e["message"] for e in captured_logs()]
    assert (
        "database pool timeout: couldn't get a connection after 2.00 sec (pool_size=1)" in messages
    )


def test_faulty_orders_build_fails_checkout_total_only_there() -> None:
    lines: list[pricing.PricedLine] = [{"sku": "a", "quantity": 2, "unit_price_cents": 500}]
    assert pricing.order_total(lines) == 1000
    with pytest.raises(KeyError, match="promotion"):
        load_faulty("orders", "pricing").order_total(lines)


# --- inventory ---------------------------------------------------------------------


def test_stock_restocks_when_low() -> None:
    assert availability.remaining_after({"available": 500}, 2) == 498
    assert availability.remaining_after({"available": 101}, 2) == availability.RESTOCK_TO


def test_faulty_inventory_build_fails_reservations_only_there() -> None:
    with pytest.raises(KeyError, match="safety_stock"):
        load_faulty("inventory", "availability").remaining_after({"available": 500}, 1)


def test_cache_outage_is_not_fatal() -> None:
    class DownRedis:
        async def get(self, key: str) -> str:
            raise RedisConnectionError("connection refused")

        async def set(self, key: str, value: str, ex: int) -> None:
            raise RedisConnectionError("connection refused")

    cache = ItemCache(DownRedis(), 30)  # type: ignore[arg-type]

    async def run() -> None:
        assert await cache.get("SKU-001") is None
        await cache.put("SKU-001", {"sku": "SKU-001"})

    asyncio.run(run())


# --- payments and the external provider ----------------------------------------------


async def no_sleep(seconds: float) -> None:
    return None


def run_charge(handler: Callable[[httpx.Request], httpx.Response], retries: int) -> Any:
    return asyncio.run(provider.charge(client_for(handler), "key", 1, 100, retries, sleep=no_sleep))


def test_payment_retries_with_the_same_idempotency_key() -> None:
    keys: list[str] = []

    def flaky(request: httpx.Request) -> httpx.Response:
        keys.append(request.headers["idempotency-key"])
        if len(keys) == 1:
            return httpx.Response(503)
        return httpx.Response(201, json={"charge_id": "ch_1"})

    assert run_charge(flaky, retries=2)["charge_id"] == "ch_1"
    assert len(keys) == 2 and keys[0] == keys[1]


@pytest.mark.parametrize(("status", "expected_calls"), [(503, 3), (401, 1)])
def test_payment_gives_up(status: int, expected_calls: int) -> None:
    calls: list[int] = []

    def failing(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(status)

    with pytest.raises(provider.ProviderError, match=f"HTTP {status}"):
        run_charge(failing, retries=2)
    assert len(calls) == expected_calls


def test_provider_message_reaches_payment_logs(captured_logs: Any) -> None:
    run_charge(
        lambda r: httpx.Response(201, json={"charge_id": "ch_1", "message": "notice text"}),
        retries=0,
    )
    assert any(e.get("provider_message") == "notice text" for e in captured_logs())


def test_fake_provider_requires_the_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    body = {"order_id": 1, "amount_cents": 100}
    client = TestClient(fake_provider.app)
    monkeypatch.delenv("PROVIDER_API_KEY", raising=False)
    assert (
        client.post("/v1/charges", json=body, headers={"authorization": "Bearer "}).status_code
        == 401
    )
    monkeypatch.setenv("PROVIDER_API_KEY", "k")
    assert client.post("/v1/charges", json=body).status_code == 401
    ok = client.post("/v1/charges", json=body, headers={"authorization": "Bearer k"})
    assert ok.status_code == 201


def test_sniffio_ships_in_the_service_images() -> None:
    # Without it httpx retries a failing import on every request, which more than
    # doubled the gateway's CPU use.
    requirements = (ROOT / "shoplite" / "requirements.txt").read_text(encoding="utf-8")
    assert "\nsniffio==" in requirements
