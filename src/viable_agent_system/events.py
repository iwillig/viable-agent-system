"""Append-only event log access layer (issue #33).

The ``events`` table (migration 0002) is the audit spine: one row per
mutation, ordered by ``seq`` (the logical clock, D4). This module is the
only sanctioned write path — there is no update/delete code path by design,
and the D5 triggers make any mutation attempt abort at the database level.

``prev_hash`` (the hash chain, issue #34) is filled here at append time:
``"genesis"`` for the first event, otherwise the SHA-256 of the previous
event's canonical serialization. #34 builds ``vas verify`` on top of this
same chain rule, so the two issues share one definition.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid as uuid_module
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

#: Chain value for the first event in a database.
GENESIS_HASH = "genesis"

#: Canonical column order for hashing (must match _canonical's expectations).
_EVENT_COLUMNS = (
    "uuid",
    "seq",
    "type",
    "record_type",
    "record_id",
    "payload",
    "source",
    "writer",
    "created_at",
    "prev_hash",
)


def _canonical(row: dict[str, Any]) -> str:
    """Deterministic serialization of an event row for hashing."""
    return json.dumps(
        {col: row[col] for col in _EVENT_COLUMNS},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def canonical_hash(row: dict[str, Any]) -> str:
    """SHA-256 of an event's canonical serialization (the chain rule)."""
    return hashlib.sha256(_canonical(row).encode("utf-8")).hexdigest()


def head_hash(conn) -> str:
    """The prev_hash value the next event must carry."""
    row = conn.execute(
        text(
            "SELECT uuid, seq, type, record_type, record_id, payload, "
            "source, writer, created_at, prev_hash FROM events ORDER BY seq DESC LIMIT 1"
        )
    ).mappings().first()
    if row is None:
        return GENESIS_HASH
    return canonical_hash(dict(row))


def append_event(
    engine: Engine,
    type: str,
    *,
    record_type: str | None = None,
    record_id: str | None = None,
    payload: Any = None,
    source: str = "local",
    writer: str = "cli",
    created_at: float | None = None,
) -> dict[str, Any]:
    """Append one event. Returns the stored row as a dict.

    ``uuid``, ``seq``, ``prev_hash``, and ``created_at`` are filled here;
    callers supply the meaning (``type``, links, ``payload``).
    """
    event_uuid = str(uuid_module.uuid4())
    ts = time.time() if created_at is None else created_at
    payload_json = json.dumps(payload, sort_keys=True, default=str) if payload is not None else None

    with engine.begin() as conn:
        prev = head_hash(conn)
        conn.execute(
            text(
                "INSERT INTO events(uuid, type, record_type, record_id, payload, "
                "source, writer, created_at, prev_hash) "
                "VALUES (:uuid, :type, :record_type, :record_id, :payload, "
                ":source, :writer, :created_at, :prev_hash)"
            ),
            {
                "uuid": event_uuid,
                "type": type,
                "record_type": record_type,
                "record_id": record_id,
                "payload": payload_json,
                "source": source,
                "writer": writer,
                "created_at": ts,
                "prev_hash": prev,
            },
        )
        row = conn.execute(
            text(
                "SELECT uuid, seq, type, record_type, record_id, payload, "
                "source, writer, created_at, prev_hash FROM events WHERE uuid = :uuid"
            ),
            {"uuid": event_uuid},
        ).mappings().one()
    return dict(row)


def verify_chain(engine: Engine) -> list[str]:
    """Walk the hash chain; return a list of problems (empty = intact).

    Each event's ``prev_hash`` must equal the canonical hash of its
    predecessor (``"genesis"`` for the first). Because every link is
    recomputed, a tampered row (UPDATE) or a removed row (DELETE) breaks
    the link at the *next* event and is reported there. Returns human-
    readable problem descriptions; issue #34's ``vas verify`` CLI wraps it.
    """
    with engine.connect() as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                text(
                    "SELECT uuid, seq, type, record_type, record_id, payload, "
                    "source, writer, created_at, prev_hash FROM events ORDER BY seq ASC"
                )
            ).mappings().all()
        ]

    problems: list[str] = []
    prev_row: dict[str, Any] | None = None
    for row in rows:
        expected = GENESIS_HASH if prev_row is None else canonical_hash(prev_row)
        if row["prev_hash"] != expected:
            problems.append(
                f"seq {row['seq']} ({row['uuid']}): prev_hash mismatch — "
                f"expected {expected}, stored {row['prev_hash']}"
            )
        prev_row = row
    return problems


def read_events(
    engine: Engine,
    *,
    record_type: str | None = None,
    record_id: str | None = None,
    since_seq: int = 0,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Read events in logical-clock order (ascending ``seq``)."""
    clauses = ["seq > :since_seq"]
    params: dict[str, Any] = {"since_seq": since_seq}
    if record_type is not None:
        clauses.append("record_type = :record_type")
        params["record_type"] = record_type
    if record_id is not None:
        clauses.append("record_id = :record_id")
        params["record_id"] = record_id
    sql = (
        "SELECT uuid, seq, type, record_type, record_id, payload, "
        "source, writer, created_at, prev_hash FROM events "
        f"WHERE {' AND '.join(clauses)} ORDER BY seq ASC"
    )
    if limit is not None:
        sql += " LIMIT :limit"
        params["limit"] = limit
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
    return [dict(row) for row in rows]
