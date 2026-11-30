"""Application factory shared by every service."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry import trace
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from shoplite.common.config import env_float, env_str
from shoplite.common.leak import leak_forever
from shoplite.common.logs import request_id_var, setup_logging
from shoplite.common.metrics import HTTP_DURATION, HTTP_REQUESTS
from shoplite.common.telemetry import instrument_app, setup_tracing

REQUEST_ID_HEADER = "x-request-id"
_QUIET_PATHS = {"/healthz", "/readyz", "/metrics"}

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]
log = logging.getLogger("shoplite")


def background(coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
    return asyncio.create_task(coro)


def create_app(service: str, lifespan: Lifespan | None = None) -> FastAPI:
    version = env_str("APP_VERSION", "dev")
    setup_logging(service, env_str("LOG_LEVEL", "INFO"))
    setup_tracing(service, version)

    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        leak = background(leak_forever(env_float("LEAK_MB_PER_MIN", 0)))
        app.state.ready = False
        try:
            if lifespan is None:
                app.state.ready = True
                log.info("service started", extra={"version": version})
                yield
            else:
                async with lifespan(app):
                    app.state.ready = True
                    log.info("service started", extra={"version": version})
                    yield
        finally:
            app.state.ready = False
            leak.cancel()

    app = FastAPI(title=service, version=version, lifespan=_lifespan)

    @app.middleware("http")
    async def observe(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception as exc:
                trace.get_current_span().record_exception(exc)
                log.exception("unhandled error: %s: %s", type(exc).__name__, exc)
                response = JSONResponse({"detail": "internal server error"}, status_code=500)
            elapsed = time.perf_counter() - started
            if request.url.path not in _QUIET_PATHS:
                matched = request.scope.get("route")
                # The route template keeps metric label cardinality bounded.
                route = getattr(matched, "path", "unmatched")
                status = response.status_code
                HTTP_REQUESTS.labels(service, route, request.method, str(status)).inc()
                HTTP_DURATION.labels(service, route, request.method).observe(elapsed)
                log.log(
                    logging.ERROR if status >= 500 else logging.INFO,
                    "request completed",
                    extra={
                        "route": route,
                        "method": request.method,
                        "status": status,
                        "latency_ms": round(elapsed * 1000, 1),
                    },
                )
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            request_id_var.reset(token)

    # Readiness covers this process only. Failing it when a dependency is down would
    # remove every pod from the Service and hide the real error.
    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> Response:
        if not getattr(app.state, "ready", False):
            return JSONResponse({"status": "starting"}, status_code=503)
        return JSONResponse({"status": "ready"})

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    instrument_app(app)
    return app


def forward_headers() -> dict[str, str]:
    request_id = request_id_var.get()
    return {REQUEST_ID_HEADER: request_id} if request_id else {}
