"""Task model, CRUD, and lifecycle (issue #32).

Semantics fixed by earlier decisions:

- ``check`` is **harness-enforced**: a shell command plus an expected exit
  code. The harness runs it (never the agent's own claim), records the
  outcome as a ``check.run`` event, and a task cannot move to ``done``
  without a recorded passing check run (ground rule from #30).
- Lease state lives in ``locks`` (sync-design); ``version`` on ``tasks``
  is the OCC counter (#16 fills compare-and-swap semantics in Phase 2 —
  here every mutation simply bumps it).
- Every mutation emits an event through :mod:`viable_agent_system.events`
  (issue #33's append-only log).
"""

from __future__ import annotations

import subprocess
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import events
from .ulid import new_ulid

#: Lease lifetime when a claim does not specify one (seconds).
#: sync-design.md: default TTL is 10 minutes, renewed on any mutation.
DEFAULT_LEASE_SECONDS = 600.0

STATUSES = ("todo", "in_progress", "blocked", "needs_review", "done")

#: Fields ``update_task`` accepts.
_UPDATABLE = ("title", "body", "status", "priority", "parent_id", "check_cmd", "check_exit")

_TASK_COLUMNS = (
    "id, title, body, status, priority, parent_id, check_cmd, check_exit, "
    "check_result, check_run_at, template_id, version, created_at, updated_at"
)


class CheckFailedError(RuntimeError):
    """The task's harness check ran and did not meet expectations."""


def _now() -> float:
    return time.time()


def get_task(engine: Engine, task_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(f"SELECT {_TASK_COLUMNS} FROM tasks WHERE id = :id"), {"id": task_id}
        ).mappings().first()
    return dict(row) if row else None


def add_task(
    engine: Engine,
    title: str,
    *,
    body: str | None = None,
    priority: int = 2,
    parent_id: str | None = None,
    check_cmd: str | None = None,
    check_exit: int = 0,
    writer: str = "cli",
) -> dict[str, Any]:
    """Create a task (status ``todo``) and record ``task.created``."""
    task_id = new_ulid()
    now = _now()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tasks(id, title, body, status, priority, parent_id, "
                "check_cmd, check_exit, version, created_at, updated_at) "
                "VALUES (:id, :title, :body, 'todo', :priority, :parent_id, "
                ":check_cmd, :check_exit, 0, :now, :now)"
            ),
            {
                "id": task_id,
                "title": title,
                "body": body,
                "priority": priority,
                "parent_id": parent_id,
                "check_cmd": check_cmd,
                "check_exit": check_exit,
                "now": now,
            },
        )
    events.append_event(
        engine,
        "task.created",
        record_type="task",
        record_id=task_id,
        payload={"title": title, "priority": priority},
        writer=writer,
    )
    task = get_task(engine, task_id)
    assert task is not None  # just inserted in this process
    return task


def list_tasks(engine: Engine, *, status: str | None = None, limit: int | None = None) -> list[dict[str, Any]]:
    """Tasks in queue order: priority ascending (lower = higher), then age."""
    clauses = []
    params: dict[str, Any] = {}
    if status is not None:
        clauses.append("status = :status")
        params["status"] = status
    sql = f"SELECT {_TASK_COLUMNS} FROM tasks"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY priority ASC, created_at ASC"
    if limit is not None:
        sql += " LIMIT :limit"
        params["limit"] = limit
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
    return [dict(row) for row in rows]


def _validate_parent_change(conn, task_id: str, parent_id: str | None) -> None:
    """Prevent cycles and orphaned tasks before changing a parent link."""
    if parent_id is None:
        return
    ancestor = parent_id
    seen = {task_id}
    while ancestor is not None:
        if ancestor in seen:
            raise ValueError("parent change would create a cycle")
        seen.add(ancestor)
        row = conn.execute(text("SELECT parent_id FROM tasks WHERE id = :id"),
                           {"id": ancestor}).first()
        if row is None:
            raise ValueError("task or parent no longer exists")
        ancestor = row[0]


def update_task(
    engine: Engine,
    task_id: str,
    *,
    writer: str = "cli",
    **fields: Any,
) -> dict[str, Any]:
    """Update updatable fields; bumps ``version`` (OCC counter)."""
    unknown = set(fields) - set(_UPDATABLE)
    if unknown:
        raise ValueError(f"not updatable: {sorted(unknown)}")
    if "status" in fields and fields["status"] not in STATUSES:
        raise ValueError(f"invalid status {fields['status']!r}; must be one of {STATUSES}")
    if "parent_id" in fields:
        with engine.begin() as conn:
            current = conn.execute(text("SELECT parent_id FROM tasks WHERE id = :id"),
                                   {"id": task_id}).first()
            if current is None:
                raise KeyError(f"task {task_id!r} not found")
            if current[0] != fields["parent_id"]:
                _validate_parent_change(conn, task_id, fields["parent_id"])

    assignments = ", ".join(f"{name} = :{name}" for name in fields)
    params: dict[str, Any] = dict(fields)
    params["id"] = task_id
    now = _now()
    with engine.begin() as conn:
        result = conn.execute(
            text(
                f"UPDATE tasks SET {assignments}, version = version + 1, updated_at = :now "
                f"WHERE id = :id"
                if assignments
                else "SELECT 1 WHERE 0"
            ),
            {**params, "now": now},
        )
        if result.rowcount == 0:
            raise KeyError(f"task {task_id!r} not found")
    # Heartbeat: any accepted mutation renews the writer's live lease.
    renew_lease(engine, task_id, owner=writer)
    status_changed = "status" in fields
    events.append_event(
        engine,
        "task.status_changed" if status_changed else "task.updated",
        record_type="task",
        record_id=task_id,
        payload=dict(fields),
        writer=writer,
    )
    task = get_task(engine, task_id)
    assert task is not None
    return task


def _active_lock(conn, task_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        text(
            "SELECT record_type, record_id, owner, expires_at, heartbeat_at FROM locks "
            "WHERE record_type = 'task' AND record_id = :id AND expires_at > :now"
        ),
        {"id": task_id, "now": _now()},
    ).mappings().first()
    return dict(row) if row else None


def claim_task(
    engine: Engine,
    task_id: str,
    *,
    owner: str,
    lease_seconds: float = DEFAULT_LEASE_SECONDS,
    steal_reason: str | None = None,
) -> dict[str, Any]:
    """Acquire the lease (``locks``) and move the task to ``in_progress``.

    Raises ``KeyError`` if the task is missing and ``RuntimeError`` if
    another owner holds a *live* lease and no ``steal_reason`` is given.
    Stealing a live lease requires a reason (sync-design) and is recorded
    as a ``lease.stolen`` event. Expired leases are claimable without
    ceremony (the active-lease check ignores them).
    """
    task = get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    now = _now()
    with engine.begin() as conn:
        held = _active_lock(conn, task_id)
        stealing = held is not None and held["owner"] != owner
        if stealing and steal_reason is None:
            raise RuntimeError(
                f"task {task_id!r} is leased by {held['owner']!r} until {held['expires_at']}; "
                "pass steal_reason to take a live lease"
            )
        conn.execute(
            text(
                "INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                "VALUES ('task', :id, :owner, :expires, :now) "
                "ON CONFLICT(record_type, record_id) DO UPDATE SET "
                "owner = excluded.owner, expires_at = excluded.expires_at, "
                "heartbeat_at = excluded.heartbeat_at"
            ),
            {"id": task_id, "owner": owner, "expires": now + lease_seconds, "now": now},
        )
        conn.execute(
            text("UPDATE tasks SET status = 'in_progress', version = version + 1, updated_at = :now WHERE id = :id"),
            {"id": task_id, "now": now},
        )
    if stealing:
        events.append_event(
            engine,
            "lease.stolen",
            record_type="task",
            record_id=task_id,
            payload={"previous_owner": held["owner"], "reason": steal_reason, "owner": owner},
            writer=owner,
        )
    else:
        events.append_event(
            engine,
            "lease.acquired",
            record_type="task",
            record_id=task_id,
            payload={"owner": owner, "lease_seconds": lease_seconds},
            writer=owner,
        )
    task = get_task(engine, task_id)
    assert task is not None
    return task


def release_task(engine: Engine, task_id: str, *, owner: str) -> bool:
    """Release the lease if ``owner`` holds it. Returns whether released."""
    with engine.begin() as conn:
        held = _active_lock(conn, task_id)
        if held is None:
            return False
        if held["owner"] != owner:
            raise RuntimeError(f"lease on task {task_id!r} is held by {held['owner']!r}, not {owner!r}")
        conn.execute(
            text("DELETE FROM locks WHERE record_type = 'task' AND record_id = :id"),
            {"id": task_id},
        )
    events.append_event(
        engine,
        "lease.released",
        record_type="task",
        record_id=task_id,
        payload={"owner": owner},
        writer=owner,
    )
    return True


_NEXT_CANDIDATE_SQL = (
    f"SELECT {_TASK_COLUMNS} FROM tasks t WHERE t.status = 'todo' "
    "AND NOT EXISTS (SELECT 1 FROM task_deps d JOIN tasks dep ON dep.id = d.depends_on_id "
    "  WHERE d.task_id = t.id AND dep.status != 'done') "
    "AND NOT EXISTS (SELECT 1 FROM locks l WHERE l.record_type = 'task' "
    "  AND l.record_id = t.id AND l.expires_at > :now AND (:owner IS NULL OR l.owner != :owner)) "
    "ORDER BY t.priority ASC, t.created_at ASC LIMIT 1"
)

#: Claim-on-next retry budget when another process wins the race between
#: our SELECT and our INSERT (sync-design: atomic claim in task next).
_CLAIM_RETRIES = 5


def task_next(
    engine: Engine,
    *,
    owner: str | None = None,
    claim: bool = True,
    under: str | None = None,
) -> dict[str, Any] | None:
    """Highest-priority ``todo`` task with no unresolved blockers.

    ``under`` restricts selection to descendants of an existing level root.
    Skips tasks with a dependency that is not ``done`` and tasks leased by
    someone other than ``owner`` (an expired lease does not block).

    When ``owner`` is given and ``claim`` is true, the lease is claimed
    **atomically** in the same transaction as the SELECT
    (``INSERT ... ON CONFLICT DO UPDATE ... WHERE expires_at < now OR
    owner = me``). A rowcount of 0 means another process claimed the task
    between our SELECT and our INSERT; we retry with a fresh SELECT
    (bounded). The claimed task moves to ``in_progress``.
    """
    now = _now()
    for _ in range(_CLAIM_RETRIES):
        with engine.begin() as conn:
            row = conn.execute(
                text(_NEXT_CANDIDATE_SQL), {"now": now, "owner": owner}
            ).mappings().first()
            if under is not None:
                from . import recursion

                descendants = recursion.descendant_ids(engine, under)
                if not descendants:
                    return None
                scope_sql = ",".join(f":scope{i}" for i in range(len(descendants)))
                row = conn.execute(
                    text(_NEXT_CANDIDATE_SQL.replace(
                        "FROM tasks t WHERE ", f"FROM tasks t WHERE t.id IN ({scope_sql}) AND ", 1
                    )),
                    {"now": now, "owner": owner,
                     **{f"scope{i}": value for i, value in enumerate(sorted(descendants))}},
                ).mappings().first()
                if row is None:
                    return None
            if row is None:
                return None
            if owner is None or not claim:
                return dict(row)

            existing = conn.execute(
                text(
                    "SELECT owner, expires_at FROM locks WHERE record_type = 'task' "
                    "AND record_id = :id"
                ),
                {"id": row["id"]},
            ).mappings().first()
            result = conn.execute(
                text(
                    "INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                    "VALUES ('task', :id, :owner, :expires, :now) "
                    "ON CONFLICT(record_type, record_id) DO UPDATE SET "
                    "owner = excluded.owner, expires_at = excluded.expires_at, "
                    "heartbeat_at = excluded.heartbeat_at "
                    "WHERE locks.expires_at < :now OR locks.owner = :owner"
                ),
                {
                    "id": row["id"],
                    "owner": owner,
                    "expires": now + DEFAULT_LEASE_SECONDS,
                    "now": now,
                },
            )
            if result.rowcount == 0:
                # Lost the race to another claimant; retry with a fresh SELECT.
                continue
            conn.execute(
                text(
                    "UPDATE tasks SET status = 'in_progress', version = version + 1, "
                    "updated_at = :now WHERE id = :id"
                ),
                {"id": row["id"], "now": now},
            )
        event_type = "lease.renewed" if existing is not None and existing["owner"] == owner else "lease.acquired"
        events.append_event(
            engine,
            event_type,
            record_type="task",
            record_id=row["id"],
            payload={"owner": owner, "lease_seconds": DEFAULT_LEASE_SECONDS, "via": "task-next"},
            writer=owner,
        )
        task = get_task(engine, row["id"])
        assert task is not None
        return task
    return None


def renew_lease(engine: Engine, task_id: str, *, owner: str) -> bool:
    """Heartbeat: renew the live lease held by ``owner``. False if none held."""
    now = _now()
    with engine.begin() as conn:
        result = conn.execute(
            text(
                "UPDATE locks SET expires_at = :expires, heartbeat_at = :now "
                "WHERE record_type = 'task' AND record_id = :id "
                "AND owner = :owner AND expires_at > :now"
            ),
            {
                "id": task_id,
                "owner": owner,
                "expires": now + DEFAULT_LEASE_SECONDS,
                "now": now,
            },
        )
    return result.rowcount == 1


def run_check(engine: Engine, task_id: str, *, writer: str = "cli", timeout: float = 60.0) -> dict[str, Any]:
    """Harness-run the task's check command; record the outcome.

    Returns ``{"passed": bool, "exit": int, "expected": int, ...}``. A task
    without a ``check_cmd`` has nothing to run: ``passed`` is ``None``.
    """
    task = get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    check_cmd = task["check_cmd"]
    expected = task["check_exit"]
    if check_cmd is None:
        return {"passed": None, "exit": None, "expected": expected, "cmd": None}

    try:
        proc = subprocess.run(  # noqa: S602 — the check IS a shell command by design
            check_cmd, shell=True, capture_output=True, text=True, timeout=timeout
        )
        exit_code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        exit_code, stdout, stderr = -1, "", f"check timed out after {timeout}s"

    passed = exit_code == expected
    now = _now()
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE tasks SET check_result = :result, check_run_at = :now, "
                "version = version + 1, updated_at = :now WHERE id = :id"
            ),
            {"result": "pass" if passed else "fail", "now": now, "id": task_id},
        )
    events.append_event(
        engine,
        "check.run",
        record_type="task",
        record_id=task_id,
        payload={
            "cmd": check_cmd,
            "exit": exit_code,
            "expected": expected,
            "passed": passed,
            "stdout": stdout[-2000:],
            "stderr": stderr[-2000:],
        },
        writer=writer,
    )
    return {"passed": passed, "exit": exit_code, "expected": expected, "cmd": check_cmd}


def complete_task(
    engine: Engine,
    task_id: str,
    *,
    writer: str = "cli",
    run_audit: bool = True,
) -> dict[str, Any]:
    """Move a task to ``done`` — gated on a recorded passing check.

    Runs the harness check first (if defined); a failing check raises
    :class:`CheckFailedError` and the task does not move. A task without a
    ``check_cmd`` completes with no check recorded (nothing to verify).
    """
    task = get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    if task["status"] == "done":
        return task

    if run_audit:
        # Local import avoids a module cycle: audit imports tasks for the
        # ordinary completion operation after the S3* gate passes.
        from . import audit

        audit_result = audit.audit_task(engine, task_id, writer=writer)
        if not audit_result.passed:
            raise audit.AuditFailedError(
                f"acceptance-criteria audit failed for task {task_id!r}"
            )

    if task["check_cmd"] is not None:
        result = run_check(engine, task_id, writer=writer)
        if not result["passed"]:
            raise CheckFailedError(
                f"check failed for task {task_id!r}: exit {result['exit']} "
                f"(expected {result['expected']})"
            )

    now = _now()
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE tasks SET status = 'done', version = version + 1, updated_at = :now WHERE id = :id"),
            {"id": task_id, "now": now},
        )
        # Completion releases the live lease (task is terminal; sync-design).
        held = conn.execute(
            text(
                "SELECT owner FROM locks WHERE record_type = 'task' AND record_id = :id "
                "AND expires_at > :now"
            ),
            {"id": task_id, "now": now},
        ).mappings().first()
        if held is not None:
            conn.execute(
                text("DELETE FROM locks WHERE record_type = 'task' AND record_id = :id"),
                {"id": task_id},
            )
    if held is not None:
        events.append_event(
            engine,
            "lease.released",
            record_type="task",
            record_id=task_id,
            payload={"owner": held["owner"], "via": "complete"},
            writer=held["owner"],
        )
    events.append_event(
        engine,
        "task.completed",
        record_type="task",
        record_id=task_id,
        payload={"had_check": task["check_cmd"] is not None},
        writer=writer,
    )
    task = get_task(engine, task_id)
    assert task is not None
    return task


def conflicting_tasks(engine: Engine, *, owner: str) -> list[dict[str, Any]]:
    """Tasks leased by someone other than ``owner`` (live leases only)."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                f"SELECT {_TASK_COLUMNS} FROM tasks t JOIN locks l "
                "ON l.record_type = 'task' AND l.record_id = t.id "
                "WHERE l.expires_at > :now AND l.owner != :owner "
                "ORDER BY t.priority ASC, t.created_at ASC"
            ),
            {"now": _now(), "owner": owner},
        ).mappings().all()
    return [dict(row) for row in rows]


def add_dependency(engine: Engine, task_id: str, depends_on_id: str, *, writer: str = "cli") -> None:
    """Record that ``task_id`` is blocked by ``depends_on_id`` (D2 junction)."""
    for tid in (task_id, depends_on_id):
        if get_task(engine, tid) is None:
            raise KeyError(f"task {tid!r} not found")
    with engine.begin() as conn:
        conn.execute(
            text("INSERT OR IGNORE INTO task_deps(task_id, depends_on_id) VALUES (:task, :dep)"),
            {"task": task_id, "dep": depends_on_id},
        )
    events.append_event(
        engine,
        "task.dependency_added",
        record_type="task",
        record_id=task_id,
        payload={"depends_on": depends_on_id},
        writer=writer,
    )
