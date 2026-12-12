"""Lessons store and confidence operations (Phase 3.2, issue #42).

Lessons are durable institutional memory. They are not lease-locked: adding
or retiring a lesson does not contend with task edits. Confidence is bounded
in ``[0, 1]`` and active injection is performed by the Phase 3 harness.
Every accepted mutation emits an audit event.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from sqlalchemy import insert, or_, select, update
from sqlalchemy.engine import Engine

from . import events
from .models import Lesson, Task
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
            task_exists = conn.execute(
                select(Task.id).where(Task.id == source_task_id)
            ).first()
            if task_exists is None:
                raise KeyError(f"task {source_task_id!r} not found")
        conn.execute(
            insert(Lesson).values(
                id=lesson_id,
                content=content,
                confidence=confidence,
                status="active",
                source_task_id=source_task_id,
                tags=json.dumps(tags or []),
                created_at=now,
                updated_at=now,
                reinforced_at=now,
            )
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
            select(Lesson).where(Lesson.id == lesson_id)
        ).mappings().first()
    return dict(row) if row else None


def list_lessons(
    engine: Engine,
    *,
    task_id: str | None = None,
    within_level: str | None = None,
    active_only: bool = True,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """List lessons by confidence; task_id retains task/global semantics.

    ``within_level`` selects active lessons sourced in a subtree. It does
    not grant write access or change a lesson's source task.
    """
    conditions = []
    if active_only:
        conditions.append(Lesson.status == "active")
    if within_level is not None:
        if task_id is not None:
            raise ValueError("use task_id or within_level, not both")
        from .recursion import descendant_ids

        ids = descendant_ids(engine, within_level)
        if not ids:
            return []
        conditions.append(Lesson.source_task_id.in_(ids))
    elif task_id is not None:
        conditions.append(
            or_(Lesson.source_task_id.is_(None), Lesson.source_task_id == task_id)
        )
    stmt = select(Lesson)
    if conditions:
        stmt = stmt.where(*conditions)
    stmt = stmt.order_by(
        Lesson.confidence.desc(), Lesson.created_at.asc(), Lesson.id.asc()
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    with engine.connect() as conn:
        rows = conn.execute(stmt).mappings().all()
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
            update(Lesson)
            .where(Lesson.id == lesson_id)
            .values(confidence=confidence, updated_at=now, reinforced_at=now)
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


def reinforce_lesson(
    engine: Engine,
    lesson_id: str,
    *,
    amount: float = 0.1,
    writer: str = "cli",
    now: float | None = None,
) -> dict[str, Any]:
    """Raise confidence and reset the decay anchor.

    Reinforcement is bounded at 1.0 and records the old/new scores so the
    event log explains why a lesson became more influential.
    """
    if amount <= 0:
        raise ValueError("reinforcement amount must be positive")
    current = get_lesson(engine, lesson_id)
    if current is None:
        raise KeyError(f"lesson {lesson_id!r} not found")
    timestamp = time.time() if now is None else now
    updated_confidence = min(1.0, current["confidence"] + amount)
    with engine.begin() as conn:
        conn.execute(
            update(Lesson)
            .where(Lesson.id == lesson_id)
            .values(confidence=updated_confidence, updated_at=timestamp, reinforced_at=timestamp)
        )
    events.append_event(
        engine,
        "lesson.reinforced",
        record_type="lesson",
        record_id=lesson_id,
        payload={
            "previous_confidence": current["confidence"],
            "confidence": updated_confidence,
            "amount": amount,
        },
        writer=writer,
    )
    result = get_lesson(engine, lesson_id)
    assert result is not None
    return result


def apply_decay(
    engine: Engine,
    *,
    decay_rate: float = 0.1,
    now: float | None = None,
    writer: str = "system",
) -> int:
    """Apply ``confidence * exp(-rate * elapsed_days)`` to active lessons.

    Decay advances the anchor to the scheduler timestamp after applying one
    interval. This makes repeated runs at the same clock idempotent while
    preserving the intended interval-by-interval Ebbinghaus approximation;
    reinforcement resets the anchor explicitly. Returns the number of
    lessons whose confidence changed. A rate of zero is rejected to avoid
    silently claiming that decay ran while changing nothing.
    """
    if decay_rate <= 0:
        raise ValueError("decay_rate must be positive")
    timestamp = time.time() if now is None else now
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                Lesson.id,
                Lesson.confidence,
                Lesson.created_at,
                Lesson.reinforced_at,
            ).where(Lesson.status == "active")
        ).mappings().all()
    changed = 0
    for row in rows:
        anchor = row["reinforced_at"] or row["created_at"]
        elapsed_days = max(0.0, (timestamp - anchor) / 86400.0)
        target = row["confidence"] * math.exp(-decay_rate * elapsed_days)
        if target >= row["confidence"] - 1e-12:
            continue
        with engine.begin() as conn:
            conn.execute(
                update(Lesson)
                .where(Lesson.id == row["id"])
                .values(confidence=target, updated_at=timestamp, reinforced_at=timestamp)
            )
        events.append_event(
            engine,
            "lesson.decayed",
            record_type="lesson",
            record_id=row["id"],
            payload={"previous_confidence": row["confidence"], "confidence": target},
            writer=writer,
        )
        changed += 1
    return changed


def retire_lesson(engine: Engine, lesson_id: str, *, writer: str = "cli") -> None:
    """Retire a lesson from injection without deleting its history."""
    now = time.time()
    with engine.begin() as conn:
        result = conn.execute(
            update(Lesson)
            .where(Lesson.id == lesson_id)
            .values(status="retired", updated_at=now)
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
