"""Charges cards through the external payment provider."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from shoplite.common.config import env_float, env_int, env_str
from shoplite.common.web import create_app
from shoplite.payments import provider

SERVICE = "payments"
log = logging.getLogger(SERVICE)


class ChargeRequest(BaseModel):
    order_id: int
    amount_cents: int = Field(gt=0)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with httpx.AsyncClient(
        base_url=env_str("PROVIDER_URL", "http://fake-provider.external:8000"),
        timeout=env_float("PROVIDER_TIMEOUT_MS", 5000) / 1000,
    ) as client:
        app.state.provider = client
        app.state.api_key = env_str("PROVIDER_API_KEY", "")
        app.state.retries = env_int("PROVIDER_RETRIES", 1)
        yield


app = create_app(SERVICE, lifespan)


@app.post("/charges", status_code=201)
async def create_charge(body: ChargeRequest, request: Request) -> dict[str, Any]:
    state = request.app.state
    try:
        result = await provider.charge(
            state.provider, state.api_key, body.order_id, body.amount_cents, state.retries
        )
    except provider.ProviderError as exc:
        log.error("charge failed: %s", exc, extra={"order_id": body.order_id})
        raise HTTPException(502, "payment provider error") from exc
    return {"charge_id": result["charge_id"], "status": "captured"}
