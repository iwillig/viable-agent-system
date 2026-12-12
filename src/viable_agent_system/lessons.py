"""Lessons store and confidence operations (Phase 3.2, issue #42).

Lessons are durable institutional memory. They are not lease-locked: adding
or retiring a lesson does not contend with task edits. Confidence is bounded
in ``[0, 1]`` and active injection is performed by the Phase 3 harness.
Every accepted mutation emits an audit event.
"""

from __future__ import annotations

import json
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import events
from .ulid import new_ulid


def _validate_confidence(confidence: float) -> float:
    if not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1")
    return float(confidence)


def add_lesson(
    engine: Engine,
    content: str,
    *,
    confidence: float = 0.5,
    source_task_id: str | None = None,
    tags: list[str] | None = None,
    writer: str = "cli",
) -> dict[str, Any]:
    """Record an active lesson and emit ``lesson.created``."""
    if not content.strip():
        raise ValueError("lesson content must not be empty")
    confidence = _validate_confidence(confidence)
    lesson_id = new_ulid()
    now = time.time()
    with engine.begin() as conn:
        if source_task_id is not None:
            exists = conn.execute(
                text("SELECT 1 FROM tasks WHERE id = :id"), {"id": source_task_id}
            ).first()
            if exists is None:
                raise KeyError(f"task {source_task_id!r} not found")
        conn.execute(
            text(
                "INSERT INTO lessons(id, content, confidence, status, source_task_id, tags, created_at, updated_at) "
                "VALUES (:id, :content, :confidence, 'active', :task, :tags, :now, :now)"
            ),
            {
                "id": lesson_id,
                "content": content,
                "confidence": confidence,
                "task": source_task_id,
                "tags": json.dumps(tags or []),
                "now": now,
            },
        )
    events.append_event(
        engine,
        "lesson.created",
        record_type="lesson",
        record_id=lesson_id,
        payload={"confidence": confidence, "source_task_id": source_task_id},
        writer=writer,
    )
    result = get_lesson(engine, lesson_id)
    assert result is not None
    return result


def get_lesson(engine: Engine, lesson_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, content, confidence, status, source_task_id, tags, created_at, updated_at "
                "FROM lessons WHERE id = :id"
            ),
            {"id": lesson_id},
        ).mappings().first()
    return dict(row) if row else None


def list_lessons(
    engine: Engine,
    *,
    task_id: str | None = None,
    active_only: bool = True,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """List lessons, prioritizing confidence and optionally task scope."""
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if active_only:
        clauses.append("status = 'active'")
    if task_id is not None:
        clauses.append("(source_task_id IS NULL OR source_task_id = :task_id)")
        params["task_id"] = task_id
    sql = "SELECT id, content, confidence, status, source_task_id, tags, created_at, updated_at FROM lessons"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY confidence DESC, created_at ASC, id ASC"
    if limit is not None:
        sql += " LIMIT :limit"
        params["limit"] = limit
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
    return [dict(row) for row in rows]


def update_confidence(
    engine: Engine,
    lesson_id: str,
    confidence: float,
    *,
    writer: str = "cli",
) -> dict[str, Any]:
    """Set confidence and emit ``lesson.confidence_updated``."""
    confidence = _validate_confidence(confidence)
    now = time.time()
    with engine.begin() as conn:
        result = conn.execute(
            text(
                "UPDATE lessons SET confidence = :confidence, updated_at = :now "
                "WHERE id = :id"
            ),
            {"confidence": confidence, "now": now, "id": lesson_id},
        )
        if result.rowcount == 0:
            raise KeyError(f"lesson {lesson_id!r} not found")
    events.append_event(
        engine,
        "lesson.confidence_updated",
        record_type="lesson",
        record_id=lesson_id,
        payload={"confidence": confidence},
        writer=writer,
    )
    result = get_lesson(engine, lesson_id)
    assert result is not None
    return result


def retire_lesson(engine: Engine, lesson_id: str, *, writer: str = "cli") -> None:
    """Retire a lesson from injection without deleting its history."""
    now = time.time()
    with engine.begin() as conn:
        result = conn.execute(
            text("UPDATE lessons SET status = 'retired', updated_at = :now WHERE id = :id"),
            {"now": now, "id": lesson_id},
        )
        if result.rowcount == 0:
            raise KeyError(f"lesson {lesson_id!r} not found")
    events.append_event(
        engine,
        "lesson.retired",
        record_type="lesson",
        record_id=lesson_id,
        payload={},
        writer=writer,
    )
