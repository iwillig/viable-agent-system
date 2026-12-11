"""Trace recording (issue #35): ReAct/Reflexion entries.

Traces are *content* (D3): they live in the dedicated ``traces`` table and
are queryable per task. The append-only ``events`` log records the
*mutation* (a ``trace.added`` event), keeping the audit spine complete
without duplicating content.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import events
from .ulid import new_ulid

#: The D3 trace vocabulary (matches the traces.type CHECK constraint).
TRACE_TYPES = ("thought", "action", "observation", "reflection", "decision")


class UnknownTraceTypeError(ValueError):
    """A trace type outside the D3 vocabulary."""


def add_trace(
    engine: Engine,
    task_id: str,
    type: str,
    content: str,
    *,
    writer: str = "cli",
) -> dict[str, Any]:
    """Record one trace entry on a task; emits ``trace.added``."""
    if type not in TRACE_TYPES:
        raise UnknownTraceTypeError(
            f"unknown trace type {type!r}; must be one of {TRACE_TYPES}"
        )
    with engine.connect() as conn:
        task_exists = conn.execute(
            text("SELECT 1 FROM tasks WHERE id = :id"), {"id": task_id}
        ).first()
        if task_exists is None:
            raise KeyError(f"task {task_id!r} not found")

    trace_id = new_ulid()
    now = time.time()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO traces(id, task_id, type, content, writer, created_at) "
                "VALUES (:id, :task_id, :type, :content, :writer, :now)"
            ),
            {
                "id": trace_id,
                "task_id": task_id,
                "type": type,
                "content": content,
                "writer": writer,
                "now": now,
            },
        )
    events.append_event(
        engine,
        "trace.added",
        record_type="trace",
        record_id=trace_id,
        payload={"task_id": task_id, "type": type},
        writer=writer,
    )
    trace = get_trace(engine, trace_id)
    assert trace is not None  # just inserted in this process
    return trace


def get_trace(engine: Engine, trace_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, task_id, type, content, writer, created_at "
                "FROM traces WHERE id = :id"
            ),
            {"id": trace_id},
        ).mappings().first()
    return dict(row) if row else None


def list_traces(engine: Engine, task_id: str) -> list[dict[str, Any]]:
    """A task's trace in chronological order."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, task_id, type, content, writer, created_at "
                "FROM traces WHERE task_id = :task_id ORDER BY created_at ASC, id ASC"
            ),
            {"task_id": task_id},
        ).mappings().all()
    return [dict(row) for row in rows]
