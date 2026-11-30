"""Client for the external payment provider, with a timeout and bounded retries."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from shoplite.common.metrics import DEPENDENCY_DURATION

log = logging.getLogger("payments")
DEPENDENCY = "payment-provider"


class ProviderError(RuntimeError):
    pass


async def charge(
    client: httpx.AsyncClient,
    api_key: str,
    order_id: int,
    amount_cents: int,
    retries: int,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, Any]:
    # One idempotency key for all attempts, so a retry cannot charge twice.
    headers = {"authorization": f"Bearer {api_key}", "idempotency-key": uuid.uuid4().hex}
    body = {"order_id": order_id, "amount_cents": amount_cents}
    attempts = retries + 1
    failure = ""
    for attempt in range(1, attempts + 1):
        started = time.perf_counter()
        outcome = "error"
        try:
            response = await client.post("/v1/charges", json=body, headers=headers)
            if response.status_code < 400:
                outcome = "ok"
                result: dict[str, Any] = response.json()
                if result.get("message"):
                    log.info(
                        "payment provider message: %s",
                        result["message"],
                        extra={"provider_message": result["message"], "order_id": order_id},
                    )
                return result
            failure = f"HTTP {response.status_code}"
            if response.status_code < 500:
                break
        except httpx.TimeoutException:
            failure = "timeout"
        except httpx.TransportError as exc:
            failure = f"{type(exc).__name__}: {exc}"
        finally:
            DEPENDENCY_DURATION.labels("payments", DEPENDENCY, outcome).observe(
                time.perf_counter() - started
            )
        log.warning(
            "payment provider attempt %s/%s failed: %s",
            attempt,
            attempts,
            failure,
            extra={"attempt": attempt, "order_id": order_id, "upstream": DEPENDENCY},
        )
        if attempt < attempts:
            await sleep(0.1 * 2 ** (attempt - 1))
    raise ProviderError(failure)
