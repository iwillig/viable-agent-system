"""Versioned, read-only graph snapshot for external consumers."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

CONTRACT_VERSION = 1


def graph_snapshot(engine: Engine) -> dict[str, Any]:
    """Export task identities, hierarchy and coordination state, not private bodies."""
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT id, parent_id, title, status, priority, version "
            "FROM tasks ORDER BY id"
        )).mappings().all()
    return {"contract_version": CONTRACT_VERSION, "tasks": [dict(row) for row in rows]}
