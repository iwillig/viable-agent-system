"""Versioned, read-only graph snapshot for external consumers."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine

from .models import Task

CONTRACT_VERSION = 1


def graph_snapshot(engine: Engine) -> dict[str, Any]:
    """Export task identities, hierarchy and coordination state, not private bodies."""
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                Task.id,
                Task.parent_id,
                Task.title,
                Task.status,
                Task.priority,
                Task.version,
            ).order_by(Task.id.asc())
        ).mappings().all()
    return {"contract_version": CONTRACT_VERSION, "tasks": [dict(row) for row in rows]}
