"""Redis read-through cache. A cache failure is never fatal: reads fall back to Postgres."""

from __future__ import annotations

import json
import logging
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger("inventory")


class ItemCache:
    def __init__(self, client: Redis, ttl_s: int) -> None:
        self.client = client
        self.ttl_s = ttl_s

    async def get(self, sku: str) -> dict[str, Any] | None:
        try:
            raw = await self.client.get(f"item:{sku}")
        except (RedisError, OSError) as exc:
            log.warning("cache unavailable on read: %s", exc, extra={"sku": sku})
            return None
        if not raw:
            return None
        item: dict[str, Any] = json.loads(raw)
        return item

    async def put(self, sku: str, item: dict[str, Any]) -> None:
        try:
            await self.client.set(f"item:{sku}", json.dumps(item), ex=self.ttl_s)
        except (RedisError, OSError) as exc:
            log.warning("cache unavailable on write: %s", exc, extra={"sku": sku})
