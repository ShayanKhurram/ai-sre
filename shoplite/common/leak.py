"""Optional steady memory growth, controlled by LEAK_MB_PER_MIN (default 0).

Deliberately logs nothing: the only symptoms should be the ones a real leak has.
"""

from __future__ import annotations

import asyncio

_retained: list[bytes] = []

TICK_SECONDS = 1.0


def chunk_bytes(mb_per_min: float, seconds: float = TICK_SECONDS) -> int:
    return int(mb_per_min * 1024 * 1024 * seconds / 60)


async def leak_forever(mb_per_min: float) -> None:
    size = chunk_bytes(mb_per_min)
    while size > 0:
        # Non-zero bytes force the pages to be committed so resident memory grows.
        _retained.append(b"\x01" * size)
        await asyncio.sleep(TICK_SECONDS)
