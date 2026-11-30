"""SQL used by the orders service."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from shoplite.orders.pricing import PricedLine

Conn = AsyncConnection[Any]


async def add_cart_item(conn: Conn, cart_id: str, sku: str, quantity: int) -> None:
    await conn.execute(
        "INSERT INTO cart_items (cart_id, sku, quantity) VALUES (%s, %s, %s) "
        "ON CONFLICT (cart_id, sku) DO UPDATE SET quantity = EXCLUDED.quantity",
        (cart_id, sku, quantity),
    )


async def cart_items(conn: Conn, cart_id: str, lock: bool = False) -> list[dict[str, Any]]:
    query = "SELECT sku, quantity FROM cart_items WHERE cart_id = %s ORDER BY sku"
    if lock:
        query += " FOR UPDATE"
    cursor = await conn.execute(query, (cart_id,))
    return await cursor.fetchall()


async def create_order(conn: Conn, total_cents: int, lines: list[PricedLine]) -> int:
    cursor = await conn.execute(
        "INSERT INTO orders (status, total_cents) VALUES ('pending', %s) RETURNING id",
        (total_cents,),
    )
    row = await cursor.fetchone()
    assert row is not None
    order_id = int(row["id"])
    for line in lines:
        await conn.execute(
            "INSERT INTO order_items (order_id, sku, quantity, unit_price_cents) "
            "VALUES (%s, %s, %s, %s)",
            (order_id, line["sku"], line["quantity"], line["unit_price_cents"]),
        )
    return order_id


async def mark_paid(conn: Conn, order_id: int, cart_id: str) -> None:
    await conn.execute("UPDATE orders SET status = 'paid' WHERE id = %s", (order_id,))
    await conn.execute("DELETE FROM cart_items WHERE cart_id = %s", (cart_id,))


async def get_order(conn: Conn, order_id: int) -> dict[str, Any] | None:
    cursor = await conn.execute(
        "SELECT id, status, total_cents, created_at FROM orders WHERE id = %s", (order_id,)
    )
    return await cursor.fetchone()


async def list_orders(conn: Conn, limit: int) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        "SELECT id, status, total_cents, created_at FROM orders ORDER BY id DESC LIMIT %s",
        (limit,),
    )
    return await cursor.fetchall()


async def prune(conn: Conn, retention_minutes: int) -> None:
    """Keep the tables small: orders arrive around the clock."""
    await conn.execute(
        "DELETE FROM orders WHERE created_at < now() - make_interval(mins => %s)",
        (retention_minutes,),
    )
    await conn.execute(
        "DELETE FROM cart_items WHERE created_at < now() - make_interval(mins => %s)",
        (retention_minutes,),
    )
