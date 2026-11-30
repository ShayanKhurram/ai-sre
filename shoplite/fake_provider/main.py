"""Stand-in for a third-party payment API. Latency, error rate and notices are adjustable."""

from __future__ import annotations

import asyncio
import hmac
import random
import uuid
from typing import Any

from fastapi import Header, HTTPException
from pydantic import BaseModel, Field

from shoplite.common.config import env_float, env_str
from shoplite.common.web import create_app

SERVICE = "fake-provider"


class Behaviour(BaseModel):
    latency_ms: float = Field(ge=0, le=30_000)
    jitter_ms: float = Field(ge=0, le=5_000)
    error_rate: float = Field(ge=0, le=1)
    message: str = Field("", max_length=500)


class ProviderCharge(BaseModel):
    order_id: int
    amount_cents: int = Field(gt=0)


app = create_app(SERVICE)
behaviour = Behaviour(
    latency_ms=env_float("LATENCY_MS", 150),
    jitter_ms=env_float("JITTER_MS", 30),
    error_rate=env_float("ERROR_RATE", 0),
    message="",
)


def authorize(authorization: str) -> None:
    key = env_str("PROVIDER_API_KEY", "")
    if not key or not hmac.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
        raise HTTPException(401, "invalid API key")


@app.post("/v1/charges", status_code=201)
async def create_charge(body: ProviderCharge, authorization: str = Header("")) -> dict[str, Any]:
    authorize(authorization)
    delay = behaviour.latency_ms + random.uniform(-behaviour.jitter_ms, behaviour.jitter_ms)
    await asyncio.sleep(max(delay, 0) / 1000)
    if random.random() < behaviour.error_rate:
        raise HTTPException(503, "provider temporarily unavailable")
    result: dict[str, Any] = {"charge_id": f"ch_{uuid.uuid4().hex[:16]}"}
    if behaviour.message:
        result["message"] = behaviour.message
    return result


@app.put("/admin/behaviour")
async def set_behaviour(update: Behaviour, authorization: str = Header("")) -> Behaviour:
    global behaviour
    authorize(authorization)
    behaviour = update
    return behaviour
