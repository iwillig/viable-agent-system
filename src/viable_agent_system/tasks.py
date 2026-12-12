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

from sqlalchemy import and_, delete, exists, insert, or_, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import aliased

from . import events
from .models import Lock, Task, TaskDep
from .ulid import new_ulid

#: Lease lifetime when a claim does not specify one (seconds).
#: sync-design.md: default TTL is 10 minutes, renewed on any mutation.
DEFAULT_LEASE_SECONDS = 600.0

STATUSES = ("todo", "in_progress", "blocked", "needs_review", "done")

#: Fields ``update_task`` accepts.
_UPDATABLE = ("title", "body", "status", "priority", "parent_id", "check_cmd", "check_exit")


class CheckFailedError(RuntimeError):
    """The task's harness check ran and did not meet expectations."""


def _now() -> float:
    return time.time()


def get_task(engine: Engine, task_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            select(Task).where(Task.id == task_id)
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
            insert(Task).values(
                id=task_id,
                title=title,
                body=body,
                status="todo",
                priority=priority,
                parent_id=parent_id,
                check_cmd=check_cmd,
                check_exit=check_exit,
                version=0,
                created_at=now,
                updated_at=now,
            )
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
    stmt = select(Task)
    if status is not None:
        stmt = stmt.where(Task.status == status)
    stmt = stmt.order_by(Task.priority.asc(), Task.created_at.asc())
    if limit is not None:
        stmt = stmt.limit(limit)
    with engine.connect() as conn:
        rows = conn.execute(stmt).mappings().all()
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
        row = conn.execute(select(Task.parent_id).where(Task.id == ancestor)).first()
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
            current = conn.execute(
                select(Task.parent_id).where(Task.id == task_id)
            ).first()
            if current is None:
                raise KeyError(f"task {task_id!r} not found")
            if current[0] != fields["parent_id"]:
                _validate_parent_change(conn, task_id, fields["parent_id"])

    now = _now()
    values: dict[str, Any] = {**fields, "version": Task.version + 1, "updated_at": now}
    with engine.begin() as conn:
        result = conn.execute(
            update(Task).where(Task.id == task_id).values(**values)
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
        select(Lock).where(
            Lock.record_type == "task",
            Lock.record_id == task_id,
            Lock.expires_at > _now(),
        )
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
        ins = sqlite_insert(Lock).values(
            record_type="task",
            record_id=task_id,
            owner=owner,
            expires_at=now + lease_seconds,
            heartbeat_at=now,
        )
        conn.execute(
            ins.on_conflict_do_update(
                index_elements=["record_type", "record_id"],
                set_={
                    "owner": ins.excluded.owner,
                    "expires_at": ins.excluded.expires_at,
                    "heartbeat_at": ins.excluded.heartbeat_at,
                },
            )
        )
        conn.execute(
            update(Task)
            .where(Task.id == task_id)
            .values(status="in_progress", version=Task.version + 1, updated_at=now)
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
            delete(Lock).where(Lock.record_type == "task", Lock.record_id == task_id)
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


def _next_candidate(owner: str | None, now: float, task_ids: list[str] | None = None):
    """The ``task_next`` selection as a typed statement.

    Highest-priority ``todo`` task with no unresolved dependency and no
    lease held by someone other than ``owner`` (an expired lease does not
    block; with ``owner=None`` any live lease blocks). ``task_ids``
    restricts selection to a subtree (the ``under`` option).
    """
    t = aliased(Task)
    blocker = aliased(Task)
    lock_cond = [
        Lock.record_type == "task",
        Lock.record_id == t.id,
        Lock.expires_at > now,
    ]
    if owner is not None:
        lock_cond.append(Lock.owner != owner)
    stmt = (
        select(t)
        .where(
            t.status == "todo",
            ~exists().where(
                TaskDep.task_id == t.id,
                blocker.id == TaskDep.depends_on_id,
                blocker.status != "done",
            ),
            ~exists().where(*lock_cond),
        )
        .order_by(t.priority.asc(), t.created_at.asc())
        .limit(1)
    )
    if task_ids is not None:
        stmt = stmt.where(t.id.in_(task_ids))
    return stmt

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
            row = conn.execute(_next_candidate(owner, now)).mappings().first()
            if under is not None:
                from . import recursion

                descendants = recursion.descendant_ids(engine, under)
                if not descendants:
                    return None
                row = conn.execute(
                    _next_candidate(owner, now, task_ids=sorted(descendants))
                ).mappings().first()
                if row is None:
                    return None
            if row is None:
                return None
            if owner is None or not claim:
                return dict(row)

            existing = conn.execute(
                select(Lock.owner, Lock.expires_at).where(
                    Lock.record_type == "task", Lock.record_id == row["id"]
                )
            ).mappings().first()
            ins = sqlite_insert(Lock).values(
                record_type="task",
                record_id=row["id"],
                owner=owner,
                expires_at=now + DEFAULT_LEASE_SECONDS,
                heartbeat_at=now,
            )
            result = conn.execute(
                ins.on_conflict_do_update(
                    index_elements=["record_type", "record_id"],
                    set_={
                        "owner": ins.excluded.owner,
                        "expires_at": ins.excluded.expires_at,
                        "heartbeat_at": ins.excluded.heartbeat_at,
                    },
                    # Atomic claim: only take the lease when it is expired
                    # or already ours (sync-design).
                    where=or_(Lock.expires_at < now, Lock.owner == owner),
                )
            )
            if result.rowcount == 0:
                # Lost the race to another claimant; retry with a fresh SELECT.
                continue
            conn.execute(
                update(Task)
                .where(Task.id == row["id"])
                .values(status="in_progress", version=Task.version + 1, updated_at=now)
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
            update(Lock)
            .where(
                Lock.record_type == "task",
                Lock.record_id == task_id,
                Lock.owner == owner,
                Lock.expires_at > now,
            )
            .values(expires_at=now + DEFAULT_LEASE_SECONDS, heartbeat_at=now)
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
            update(Task)
            .where(Task.id == task_id)
            .values(
                check_result="pass" if passed else "fail",
                check_run_at=now,
                version=Task.version + 1,
                updated_at=now,
            )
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
            update(Task)
            .where(Task.id == task_id)
            .values(status="done", version=Task.version + 1, updated_at=now)
        )
        # Completion releases the live lease (task is terminal; sync-design).
        held = conn.execute(
            select(Lock.owner).where(
                Lock.record_type == "task",
                Lock.record_id == task_id,
                Lock.expires_at > now,
            )
        ).mappings().first()
        if held is not None:
            conn.execute(
                delete(Lock).where(Lock.record_type == "task", Lock.record_id == task_id)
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
            select(Task)
            .join(Lock, and_(Lock.record_type == "task", Lock.record_id == Task.id))
            .where(Lock.expires_at > _now(), Lock.owner != owner)
            .order_by(Task.priority.asc(), Task.created_at.asc())
        ).mappings().all()
    return [dict(row) for row in rows]


def add_dependency(engine: Engine, task_id: str, depends_on_id: str, *, writer: str = "cli") -> None:
    """Record that ``task_id`` is blocked by ``depends_on_id`` (D2 junction)."""
    for tid in (task_id, depends_on_id):
        if get_task(engine, tid) is None:
            raise KeyError(f"task {tid!r} not found")
    with engine.begin() as conn:
        conn.execute(
            sqlite_insert(TaskDep)
            .values(task_id=task_id, depends_on_id=depends_on_id)
            .on_conflict_do_nothing()
        )
    events.append_event(
        engine,
        "task.dependency_added",
        record_type="task",
        record_id=task_id,
        payload={"depends_on": depends_on_id},
        writer=writer,
    )
