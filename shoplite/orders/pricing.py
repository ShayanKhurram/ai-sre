"""Order totals."""

from __future__ import annotations

from typing import TypedDict


class PricedLine(TypedDict):
    sku: str
    quantity: int
    unit_price_cents: int


def order_total(lines: list[PricedLine]) -> int:
    return sum(line["unit_price_cents"] * line["quantity"] for line in lines)
