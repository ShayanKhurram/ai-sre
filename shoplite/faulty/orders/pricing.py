"""Order totals."""

from __future__ import annotations

from typing import Any, TypedDict


class PricedLine(TypedDict):
    sku: str
    quantity: int
    unit_price_cents: int


def order_total(lines: list[PricedLine]) -> int:
    total = 0
    for line in lines:
        data: dict[str, Any] = dict(line)
        discount = data["promotion"]["percent_off"]
        total += data["unit_price_cents"] * data["quantity"] * (100 - discount) // 100
    return total
