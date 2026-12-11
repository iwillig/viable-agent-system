"""ULID generation (D1, issue #31): 26-char Crockford base32, sortable.

Layout: 48-bit millisecond timestamp (10 chars) + 80-bit randomness
(16 chars). Hand-rolled to avoid a dependency; because every ULID is the
same length with a fixed-width encoding, lexicographic order equals
chronological order.
"""

from __future__ import annotations

import os
import time

#: Crockford base32 alphabet (excludes I, L, O, U to avoid ambiguity).
_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode(value: int, width: int) -> str:
    chars: list[str] = []
    for _ in range(width):
        chars.append(_B32[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid(timestamp_ms: int | None = None) -> str:
    """A new sortable ULID. ``timestamp_ms`` defaults to now (ms)."""
    ts = time.time_ns() // 1_000_000 if timestamp_ms is None else timestamp_ms
    rand = int.from_bytes(os.urandom(10), "big")
    return _encode(ts, 10) + _encode(rand, 16)


def ulid_timestamp_ms(ulid: str) -> int:
    """Decode the millisecond timestamp from a ULID (for tests/debug)."""
    value = 0
    for char in ulid[:10]:
        value = (value << 5) | _B32.index(char)
    return value
