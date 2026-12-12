"""Facts store (Phase 3.2, issue #42).

Facts are scoped durable context: ``global`` applies everywhere and
``plan`` applies only to a task's plan. They are append-only content and do
not acquire task leases. The harness injects applicable facts under its
explicit cap; mutations are still recorded in the event log.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import and_, case, insert, or_, select
from sqlalchemy.engine import Engine

from . import events
from .models import Fact, Task
from .ulid import new_ulid

FACT_SCOPES = ("plan", "global")


def add_fact(
    engine: Engine,
    content: str,
    *,
    scope: str = "global",
    task_id: str | None = None,
    writer: str = "cli",
) -> dict[str, Any]:
    """Record a fact and emit ``fact.created``."""
    if not content.strip():
        raise ValueError("fact content must not be empty")
    if scope not in FACT_SCOPES:
        raise ValueError(f"scope must be one of {FACT_SCOPES}")
    if scope == "plan" and task_id is None:
        raise ValueError("plan facts require task_id")
    if scope == "global" and task_id is not None:
        raise ValueError("global facts cannot have task_id")
    fact_id = new_ulid()
    now = time.time()
    with engine.begin() as conn:
        if task_id is not None:
            task_exists = conn.execute(
                select(Task.id).where(Task.id == task_id)
            ).first()
            if task_exists is None:
                raise KeyError(f"task {task_id!r} not found")
        conn.execute(
            insert(Fact).values(
                id=fact_id,
                scope=scope,
                content=content,
                task_id=task_id,
                writer=writer,
                created_at=now,
            )
        )
    events.append_event(
        engine,
        "fact.created",
        record_type="fact",
        record_id=fact_id,
        payload={"scope": scope, "task_id": task_id},
        writer=writer,
    )
    result = get_fact(engine, fact_id)
    assert result is not None
    return result


def get_fact(engine: Engine, fact_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            select(Fact).where(Fact.id == fact_id)
        ).mappings().first()
    return dict(row) if row else None


def list_facts(engine: Engine, *, task_id: str | None = None) -> list[dict[str, Any]]:
    """List global facts and, when provided, facts scoped to ``task_id``."""
    if task_id is not None:
        scope_filter = or_(
            Fact.scope == "global",
            and_(Fact.scope == "plan", Fact.task_id == task_id),
        )
    else:
        scope_filter = Fact.scope == "global"
    with engine.connect() as conn:
        rows = conn.execute(
            select(Fact)
            .where(scope_filter)
            .order_by(
                case((Fact.scope == "plan", 0), else_=1).asc(),
                Fact.created_at.asc(),
                Fact.id.asc(),
            )
        ).mappings().all()
    return [dict(row) for row in rows]
