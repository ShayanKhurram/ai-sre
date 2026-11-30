"""PostgreSQL connection pool shared by orders and inventory."""

from __future__ import annotations

import asyncio
from typing import Any

from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from shoplite.common.config import env_float, env_int, env_str
from shoplite.common.metrics import DB_POOL_IN_USE, DB_POOL_SIZE, DB_POOL_WAITING


def conninfo() -> str:
    return make_conninfo(
        host=env_str("DB_HOST", "postgres"),
        port=env_int("DB_PORT", 5432),
        dbname=env_str("DB_NAME", "shop"),
        user=env_str("DB_USER", "shop"),
        password=env_str("DB_PASSWORD", ""),
        connect_timeout=3,
    )


def create_pool(service: str, default_size: int) -> AsyncConnectionPool[Any]:
    size = env_int("DB_POOL_SIZE", default_size)
    DB_POOL_SIZE.labels(service).set(size)
    return AsyncConnectionPool(
        conninfo(),
        min_size=1,
        max_size=size,
        timeout=env_float("DB_POOL_TIMEOUT_S", 2.0),
        kwargs={"row_factory": dict_row},
        # Discard connections broken by a database restart.
        check=AsyncConnectionPool.check_connection,
        name=f"{service}-db",
        open=False,
    )


async def report_pool_stats(service: str, pool: AsyncConnectionPool[Any]) -> None:
    while True:
        stats = pool.get_stats()
        DB_POOL_IN_USE.labels(service).set(
            stats.get("pool_size", 0) - stats.get("pool_available", 0)
        )
        DB_POOL_WAITING.labels(service).set(stats.get("requests_waiting", 0))
        await asyncio.sleep(2)
