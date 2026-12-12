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

``verify_recursion`` asserts homomorphism: every level in the graph
exposes the same function set.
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


def _descendant_ids(engine: Engine, task_id: str) -> list[str]:
    """All task ids in the level's subtree (children, grandchildren, ...)."""
    seen: list[str] = []
    stack = [task_id]
    while stack:
        current = stack.pop()
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT id FROM tasks WHERE parent_id = :id"), {"id": current}
            ).all()
        for (child_id,) in rows:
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

    Returns a dict keyed by :data:`VSM_FUNCTIONS` plus ``root`` and
    ``children`` metadata. Every level in the graph yields the same key
    set — that is the homomorphism ``verify_recursion`` checks.
    """
    root = _task(engine, root_id)
    units = children(engine, root_id)
    unit_ids = [u["id"] for u in units]
    # The level's scope includes the root itself: audits, traces, and
    # lessons may be recorded against the level node, not just its units.
    subtree_ids = [root_id, *_descendant_ids(engine, root_id)]

    # S2 — coordination: dependencies among the level's tasks and active leases.
    with engine.connect() as conn:
        placeholders = ", ".join(f":id{i}" for i in range(len(subtree_ids)))
        params = {f"id{i}": tid for i, tid in enumerate(subtree_ids)}
        subtree_filter = f"({placeholders})"
        deps = conn.execute(
            text(
                f"SELECT task_id, depends_on_id FROM task_deps "
                f"WHERE task_id IN {subtree_filter} OR depends_on_id IN {subtree_filter}"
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

    # S3 — control: ready queue within the level (todo tasks, deps resolved).
    done_ids = {u["id"] for u in units if u["status"] == "done"}
    dep_pairs = {(row["task_id"], row["depends_on_id"]) for row in deps}
    ready = [
        u
        for u in units
        if u["status"] == "todo"
        and not any(
            dep in dep_pairs and dep not in done_ids for dep in unit_ids if dep != u["id"]
        )
    ]

    # S3* — audit: recorded checks and acceptance-audit events for the level.
    with engine.connect() as conn:
        checks = conn.execute(
            text(
                "SELECT id, check_cmd, check_exit, check_result, check_run_at FROM tasks "
                f"WHERE id IN {subtree_filter}"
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


def verify_recursion(engine: Engine) -> dict[str, Any]:
    """Assert homomorphism: every level exposes the same VSM function set.

    Returns a report whose ``homomorphic`` flag is False when a level is
    missing a function (the recursion theorem violated). The CLI turns a
    non-homomorphic report into a failing exit code.
    """
    level_ids = levels(engine)
    report: dict[str, Any] = {"levels": [], "homomorphic": True}
    expected = set(VSM_FUNCTIONS)
    for level_id in level_ids:
        view = vsm_view(engine, level_id)
        present = set(view) & expected
        missing = sorted(expected - present)
        report["levels"].append(
            {
                "level": level_id,
                "title": view["root"]["title"],
                "functions": sorted(present),
                "missing": missing,
                "unit_count": len(view["s1"]["unit_ids"]),
            }
        )
        if missing:
            report["homomorphic"] = False
    return report
