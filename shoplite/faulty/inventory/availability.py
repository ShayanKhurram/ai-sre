"""Stock rules for reservations."""

from __future__ import annotations

from typing import Any

RESTOCK_BELOW = 100
RESTOCK_TO = 10_000


def remaining_after(item: dict[str, Any], quantity: int) -> int:
    """Stock left after reserving, restocking automatically when it runs low."""
    remaining = int(item["available"]) - int(item["safety_stock"]) - quantity
    return RESTOCK_TO if remaining < RESTOCK_BELOW else remaining
