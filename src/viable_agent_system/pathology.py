"""VSM pathology views and algedonic escalation (Phase 4.2, #46).

The views are deterministic read models over the local graph:

- **S2 overload:** more than three tasks are ``in_progress``.
- **S4 starvation:** a completed task has no ``reflection`` trace.

``scan_after_event`` is the algedonic seam. Callers invoke it after a
threshold-relevant event; it emits an ``algedonic.alert`` event only when a
finding exists. This keeps escalation event-triggered rather than a silent
polling loop while leaving the views available for a dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import events, traces
from . import recursion as graph


def _subtree_filter(engine, level_id):
    """Return (SQL predicate, parameters) for an explicit task scope."""
    ids = graph.descendant_ids(engine, level_id)
    if not ids:
        return " AND 0", {}
    return (" AND (" + " OR ".join(f"t.id = :level_task{i}" for i in range(len(ids))) + ")"), \
        {f"level_task{i}": value for i, value in enumerate(ids)}

OVERLOAD_LIMIT = 3


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    message: str
    task_ids: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "message": self.message,
            "task_ids": list(self.task_ids),
        }


def overloaded_tasks(engine: Engine, *, level_id: str | None = None) -> list[dict[str, Any]]:
    """Return all in-progress tasks when S2 overload is present."""
    predicate, params = ("", {})
    if level_id is not None:
        predicate, params = _subtree_filter(engine, level_id)
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT t.id, t.title, t.status, t.priority, t.version FROM tasks t "
            "WHERE t.status = 'in_progress'" + predicate + " ORDER BY t.priority ASC, t.created_at ASC"
        ), params).mappings().all()
    return [dict(row) for row in rows]


def starved_tasks(engine: Engine, *, level_id: str | None = None) -> list[dict[str, Any]]:
    """Completed tasks lacking a reflection trace (S4 starvation)."""
    predicate, params = ("", {})
    if level_id is not None:
        predicate, params = _subtree_filter(engine, level_id)
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT t.id, t.title, t.status, t.priority, t.version FROM tasks t "
            "WHERE t.status = 'done' AND NOT EXISTS ("
            "SELECT 1 FROM traces tr WHERE tr.task_id = t.id AND tr.type = 'reflection')"
            + predicate + " ORDER BY t.updated_at ASC, t.id ASC"
        ), params).mappings().all()
    return [dict(row) for row in rows]


def scan(engine: Engine, *, level_id: str | None = None) -> list[Finding]:
    """Compute current pathology findings without emitting events."""
    findings: list[Finding] = []
    overloaded = overloaded_tasks(engine, level_id=level_id)
    if len(overloaded) > OVERLOAD_LIMIT:
        ids = tuple(task["id"] for task in overloaded)
        findings.append(
            Finding(
                "s2_overload",
                "high",
                f"{len(overloaded)} tasks are in progress"
                + ("" if level_id is None else f" within level {level_id}")
                + f"; limit is {OVERLOAD_LIMIT}",
                ids,
            )
        )
    starved = starved_tasks(engine, level_id=level_id)
    for task in starved:
        findings.append(
            Finding(
                "s4_starvation",
                "medium",
                f"completed task {task['id']} has no reflection",
                (task["id"],),
            )
        )
    return findings


def scan_after_event(
    engine: Engine,
    event_type: str,
    *,
    writer: str = "system",
) -> list[Finding]:
    """Run pathology views only after threshold-relevant events.

    Returns findings and records one ``algedonic.alert`` event per scan
    containing the complete finding set. Unrelated event types do not scan,
    which is the observable event-triggered behavior.
    """
    triggers = {
        "task.status_changed",
        "task.completed",
        "trace.added",
        "task.created",
        "lease.acquired",
        "lease.released",
    }
    if event_type not in triggers:
        return []
    findings = scan(engine)
    if findings:
        events.append_event(
            engine,
            "algedonic.alert",
            source="system",
            writer=writer,
            payload={"trigger": event_type, "findings": [finding.as_dict() for finding in findings]},
        )
    return findings
