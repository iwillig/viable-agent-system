"""Homomorphic recursion (Phase 6.1, issue #50).

Beer's recursion theorem requires the same five VSM systems to be
identifiable at every level (docs/design.md §Recursion;
docs/vsm-research.md §Implications). In VAS a level is any task that has
children: the level's S1 is its child tasks, and the whole level is S1 of
its parent. Recursion is therefore a *derived view* over the existing
task graph — no new state, no second store.

The five functions at a level rooted at task ``R``:

- **S1 — doing the work:** the level's child tasks (its units of work).
- **S2 — coordination:** dependencies among them plus active leases.
- **S3 — control:** the priority-ordered ready queue within the level.
- **S3\\* — audit:** recorded checks and acceptance audits for the level.
- **S4 — intelligence:** traces and lessons scoped to the level's tasks.
- **S5 — policy:** the templates and check gates that govern the level.

``verify_hierarchy`` checks parent links for cycles and missing parents.
Neither the view nor this structural check proves VSM viability.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

#: The VSM functions every level must expose (S3* counted with S3's key
#: set would hide it; audit is a distinct function per design.md).
VSM_FUNCTIONS = ("s1", "s2", "s3", "s3_audit", "s4", "s5")


class LevelNotFoundError(KeyError):
    """No task with the given id exists."""


def _task(engine: Engine, task_id: str) -> dict[str, Any]:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM tasks WHERE id = :id"), {"id": task_id}
        ).mappings().first()
    if row is None:
        raise LevelNotFoundError(f"task {task_id!r} not found")
    return dict(row)


def children(engine: Engine, task_id: str) -> list[dict[str, Any]]:
    """Direct child tasks of ``task_id`` in queue order."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT * FROM tasks WHERE parent_id = :id "
                "ORDER BY priority ASC, created_at ASC, id ASC"
            ),
            {"id": task_id},
        ).mappings().all()
    return [dict(row) for row in rows]


def descendant_ids(engine: Engine, task_id: str) -> list[str]:
    """All task ids in the level's subtree (children, grandchildren, ...)."""
    _task(engine, task_id)
    seen: list[str] = []
    visited = {task_id}
    stack = [task_id]
    while stack:
        current = stack.pop()
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT id FROM tasks WHERE parent_id = :id"), {"id": current}
            ).all()
        for (child_id,) in rows:
            if child_id not in visited:
                visited.add(child_id)
                seen.append(child_id)
                stack.append(child_id)
    return seen


def levels(engine: Engine) -> list[str]:
    """Every task that is itself a viable system: root tasks and any task
    with children, in discovery order (roots first, then by creation)."""
    with engine.connect() as conn:
        root_rows = conn.execute(
            text("SELECT id FROM tasks WHERE parent_id IS NULL ORDER BY created_at ASC, id ASC")
        ).all()
        nested_rows = conn.execute(
            text(
                "SELECT DISTINCT parent_id FROM tasks WHERE parent_id IS NOT NULL "
                "ORDER BY parent_id ASC"
            )
        ).all()
    roots = [row[0] for row in root_rows]
    nested = {row[0] for row in nested_rows}
    # A root with children is both a root and a level; keep order stable.
    ordered = list(roots)
    ordered.extend(sorted(nested - set(roots)))
    return ordered


def vsm_view(engine: Engine, root_id: str) -> dict[str, Any]:
    """The five VSM functions at the level rooted at ``root_id``.

    Returns VSM-inspired projections plus ``root`` and ``children``.
    S1 and S3 contain direct children; S2 dependencies originating in the
    subtree may point outside it. S2 leases, S3* and S4 cover the subtree;
    S5 reflects the direct children's policy. This view does not establish
    that the level is a viable system.
    """
    root = _task(engine, root_id)
    units = children(engine, root_id)
    unit_ids = [u["id"] for u in units]
    # The level's scope includes the root itself: audits, traces, and
    # lessons may be recorded against the level node, not just its units.
    subtree_ids = [root_id, *descendant_ids(engine, root_id)]

    # S2 — coordination: dependencies among the level's tasks and active leases.
    with engine.connect() as conn:
        placeholders = ", ".join(f":id{i}" for i in range(len(subtree_ids)))
        params = {f"id{i}": tid for i, tid in enumerate(subtree_ids)}
        subtree_filter = f"({placeholders})"
        deps = conn.execute(
            text(
                f"SELECT task_id, depends_on_id FROM task_deps "
                f"WHERE task_id IN {subtree_filter}"
            ),
            params,
        ).mappings().all()
        leases = conn.execute(
            text(
                "SELECT record_id, owner, expires_at FROM locks "
                "WHERE record_type = 'task' AND expires_at > :now "
                f"AND record_id IN {subtree_filter}"
            ),
            {**params, "now": time.time()},
        ).mappings().all()

    # Match task_next's owner-independent eligibility without claiming a lease.
    # Dependencies may be anywhere in the graph, not just among siblings.
    with engine.connect() as conn:
        ready_rows = conn.execute(
            text(
                "SELECT t.* FROM tasks t WHERE t.parent_id = :root AND t.status = 'todo' "
                "AND NOT EXISTS (SELECT 1 FROM task_deps d "
                "JOIN tasks blocker ON blocker.id = d.depends_on_id "
                "WHERE d.task_id = t.id AND blocker.status != 'done') "
                "AND NOT EXISTS (SELECT 1 FROM locks l WHERE l.record_type = 'task' "
                "AND l.record_id = t.id AND l.expires_at > :now) "
                "ORDER BY t.priority, t.created_at, t.id"
            ),
            {"root": root_id, "now": time.time()},
        ).mappings().all()
    ready = [dict(row) for row in ready_rows]

    # S3* — audit: recorded checks and acceptance-audit events for the level.
    with engine.connect() as conn:
        checks = conn.execute(
            text(
                "SELECT id, check_cmd, check_exit, check_result, check_run_at FROM tasks "
                f"WHERE id IN {subtree_filter} AND check_run_at IS NOT NULL"
            ),
            params,
        ).mappings().all()

    from . import events as events_mod

    audit_events = [
        event
        for event in events_mod.read_events(engine, record_type="task")
        if event["record_id"] in set(subtree_ids)
        and event["type"] in ("audit.passed", "audit.failed", "task.completed")
    ]

    # S4 — intelligence: traces and lessons scoped to the level's tasks.
    from . import lessons as lessons_mod
    from . import traces as traces_mod

    task_traces: list[dict[str, Any]] = []
    for tid in subtree_ids:
        task_traces.extend(traces_mod.list_traces(engine, tid))
    level_lessons = [
        lesson
        for lesson in lessons_mod.list_lessons(engine, active_only=False)
        if lesson.get("source_task_id") in set(subtree_ids)
    ]

    # S5 — policy: templates and check gates governing the level.
    template_ids = sorted({u["template_id"] for u in units if u.get("template_id")})
    with engine.connect() as conn:
        templates = []
        for template_id in template_ids:
            row = conn.execute(
                text("SELECT id, name, projection_granularity FROM template_plans WHERE id = :id"),
                {"id": template_id},
            ).mappings().first()
            if row is not None:
                templates.append(dict(row))
    policy_gates = sorted({u["check_cmd"] for u in units if u.get("check_cmd")})

    return {
        "root": root,
        "children": units,
        "s1": {"units": units, "unit_ids": unit_ids},
        "s2": {
            "dependencies": [dict(row) for row in deps],
            "leases": [dict(row) for row in leases],
        },
        "s3": {"ready": ready, "queue": units},
        "s3_audit": {
            "checks": [dict(row) for row in checks],
            "audit_events": audit_events,
        },
        "s4": {"traces": task_traces, "lessons": level_lessons},
        "s5": {"templates": templates, "check_gates": policy_gates},
    }


def run_level(engine: Engine, level_id: str, *, owner: str, claim: bool = True,
              lease_seconds: float = 600.0) -> dict[str, Any] | None:
    """Select and optionally claim an eligible direct child of a level root.

    The root is not itself a unit. Scheduling a unit does not consume its
    descendants; use that unit's own level to schedule its children.
    """
    from .tasks import claim_task

    if not owner:
        raise ValueError("owner must identify the worker")
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    _task(engine, level_id)
    if level_id in descendant_ids(engine, level_id):
        raise ValueError("cannot schedule work for a descendant of the level root")
    candidates = vsm_view(engine, level_id)["s3"]["ready"]
    if not candidates:
        return None
    if not claim:
        return candidates[0]
    claimed = claim_task(engine, candidates[0]["id"], owner=owner,
                         lease_seconds=lease_seconds)
    current = _task(engine, claimed["id"])
    if current["parent_id"] != level_id:
        raise LevelScopeChangedError("task membership changed during scheduling")
    return current


class LevelScopeChangedError(RuntimeError):
    """A candidate changed level or lease eligibility before claiming."""


def verify_hierarchy(engine: Engine) -> dict[str, Any]:
    """Report missing parents and cycles in the task hierarchy, not VSM viability."""
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, parent_id FROM tasks ORDER BY id")).all()
    parents = {row[0]: row[1] for row in rows}
    orphans = sorted(task_id for task_id, parent in parents.items()
                     if parent is not None and parent not in parents)
    cycles: set[tuple[str, ...]] = set()
    for task_id in parents:
        path: list[str] = []
        positions: dict[str, int] = {}
        current = task_id
        while current is not None and current in parents:
            if current in positions:
                cycles.add(tuple(sorted(path[positions[current]:])))
                break
            positions[current] = len(path)
            path.append(current)
            current = parents[current]
    return {"valid": not orphans and not cycles, "orphans": orphans,
            "cycles": [list(cycle) for cycle in sorted(cycles)]}
