"""Sync engine (issue #67): version-gated push, inbound fold, conflicts.

Implements the algorithm in docs/sync-design.md §Sync algorithm against
any remote that satisfies the :class:`RemoteClient` protocol — GitHub is
one adapter (#68), a fake remote is the test double. The key property:
**a push only happens when we can prove the remote has not moved since we
last read it** (``snapshot.updated_at == last_remote_etag``). Nobody is
ever silently overwritten; the worst case is a rejected push and a record
marked ``needs_review``.

One documented addition to the design: a record in ``needs_review`` is
**frozen** — sync returns ``"noop"`` for it until a human resolves it.
Without the freeze, the conflict path's own version bump would push
``needs_review`` back out to the remote on the next pass.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

from . import events, tasks
from .models import Appendix, Fact, Lesson, Lock, SyncState, Task, TaskDep, Trace

#: Contended fields projected to / folded from the remote.
PROJECTED_FIELDS = ("status", "title", "priority")


@dataclass(frozen=True)
class RemoteChange:
    """One remote mutation, identified by a stable id for dedup."""

    id: str
    kind: str
    at: str = ""
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RemoteSnapshot:
    """The remote's view of one record at fetch time."""

    remote_id: int
    updated_at: str  # etag token (GitHub: updated_at)
    fields: dict[str, Any] = field(default_factory=dict)
    changes: tuple[RemoteChange, ...] = ()


class RemoteClient(Protocol):
    """The boundary the sync engine talks to. GitHub (#68) and the test
    fake both implement this; nothing here imports either."""

    def fetch(self, remote_id: int, *, since: str | None) -> RemoteSnapshot: ...

    def push(self, remote_id: int, fields: dict[str, Any], *, version: int) -> str:
        """Apply ``fields`` remotely; return the new etag token."""
        ...

    def create(self, fields: dict[str, Any]) -> RemoteSnapshot: ...

    def close(self, remote_id: int) -> None: ...

    def list_remote(self) -> list[RemoteSnapshot]: ...


# --- sync_state bookkeeping -------------------------------------------------------


def get_sync_state(engine: Engine, task_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            select(SyncState).where(
                SyncState.record_type == "task",
                SyncState.record_id == task_id,
            )
        ).mappings().first()
    return dict(row) if row else None


def upsert_sync_state(
    engine: Engine,
    task_id: str,
    *,
    remote_id: int | None = None,
    last_synced_version: int | None = None,
    last_remote_etag: str | None = None,
) -> None:
    with engine.begin() as conn:
        ins = sqlite_insert(SyncState).values(
            record_type="task",
            record_id=task_id,
            remote_id=remote_id,
            last_synced_version=last_synced_version,
            last_remote_etag=last_remote_etag,
        )
        conn.execute(
            ins.on_conflict_do_update(
                index_elements=["record_type", "record_id"],
                set_={
                    "remote_id": func.coalesce(ins.excluded.remote_id, SyncState.remote_id),
                    "last_synced_version": func.coalesce(
                        ins.excluded.last_synced_version, SyncState.last_synced_version
                    ),
                    "last_remote_etag": func.coalesce(
                        ins.excluded.last_remote_etag, SyncState.last_remote_etag
                    ),
                },
            )
        )


def all_sync_state(engine: Engine) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(SyncState).where(SyncState.record_type == "task")
        ).mappings().all()
    return [dict(row) for row in rows]


# --- inbound dedup -------------------------------------------------------------------


def _logged_change_ids(engine: Engine, task_id: str) -> set[str]:
    ids: set[str] = set()
    for event in events.read_events(engine, record_type="task", record_id=task_id):
        if event["type"] == "remote.change" and event["payload"]:
            payload = json.loads(event["payload"])
            change_id = payload.get("remote_change_id")
            if change_id is not None:
                ids.add(change_id)
    return ids


def _log_remote_changes(
    engine: Engine, task_id: str, changes: tuple[RemoteChange, ...], logged: set[str]
) -> int:
    """Record unseen remote changes as ``source=github`` events; dedup by id."""
    recorded = 0
    for change in changes:
        if change.id in logged:
            continue
        events.append_event(
            engine,
            "remote.change",
            record_type="task",
            record_id=task_id,
            payload={
                "remote_change_id": change.id,
                "kind": change.kind,
                "at": change.at,
                **change.payload,
            },
            source="github",
            writer="github",
        )
        recorded += 1
    return recorded


# --- the algorithm ---------------------------------------------------------------------


def _project_fields(task: dict[str, Any]) -> dict[str, Any]:
    return {name: task[name] for name in PROJECTED_FIELDS}


def _foldable(engine: Engine, task_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    task = tasks.get_task(engine, task_id)
    assert task is not None
    return {
        name: value
        for name, value in fields.items()
        if name in tasks._UPDATABLE and name in task and task[name] != value
    }


def sync_record(engine: Engine, client: RemoteClient, task_id: str) -> str:
    """Run one sync pass for a record.

    Returns the outcome: ``"created"`` (projected to remote), ``"pushed"``
    (local changes went out), ``"imported"`` (remote changes folded in),
    ``"conflict"`` (both sides changed → ``needs_review``), or ``"noop"``.
    """
    task = tasks.get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    if task["status"] == "needs_review":
        return "noop"  # frozen until a human resolves it

    state = get_sync_state(engine, task_id)
    if state is None or state["remote_id"] is None:
        snapshot = client.create(_project_fields(task))
        upsert_sync_state(
            engine,
            task_id,
            remote_id=snapshot.remote_id,
            last_synced_version=task["version"],
            last_remote_etag=snapshot.updated_at,
        )
        events.append_event(
            engine,
            "sync.created",
            record_type="task",
            record_id=task_id,
            payload={"remote_id": snapshot.remote_id},
            writer="sync",
        )
        return "created"

    snapshot = client.fetch(state["remote_id"], since=state["last_remote_etag"])
    logged = _logged_change_ids(engine, task_id)
    new_changes = tuple(change for change in snapshot.changes if change.id not in logged)
    local_changed = task["version"] > (state["last_synced_version"] or 0)
    remote_moved = snapshot.updated_at != state["last_remote_etag"] or bool(new_changes)

    # Pre-#123 ingest stored closed issues as untouched todo records while
    # saving the correct remote etag. Repair only that initial baseline;
    # local edits and richer statuses must retain normal sync semantics.
    repair_legacy_status = (
        not remote_moved
        and task["status"] == "todo"
        and task["version"] == 0
        and state["last_synced_version"] == 0
        and snapshot.fields.get("status") == "done"
    )

    if not remote_moved and not repair_legacy_status:
        if local_changed:
            token = client.push(state["remote_id"], _project_fields(task), version=task["version"])
            upsert_sync_state(
                engine,
                task_id,
                last_synced_version=task["version"],
                last_remote_etag=token,
            )
            events.append_event(
                engine,
                "sync.pushed",
                record_type="task",
                record_id=task_id,
                payload={"version": task["version"], "remote_id": state["remote_id"]},
                writer="sync",
            )
            return "pushed"
        return "noop"

    if local_changed:
        # Both sides changed: reject the push, record inbound edits as
        # events, bump the local version, mark needs_review. No overwrite.
        _log_remote_changes(engine, task_id, new_changes, logged)
        tasks.update_task(engine, task_id, status="needs_review", writer="sync")
        upsert_sync_state(engine, task_id, last_remote_etag=snapshot.updated_at)
        events.append_event(
            engine,
            "sync.rejected",
            record_type="task",
            record_id=task_id,
            payload={
                "reason": "both sides changed",
                "remote_etag": snapshot.updated_at,
                "local_version": task["version"],
            },
            writer="sync",
        )
        return "conflict"

    # Remote-only: fold the remote's field view into the record.
    _log_remote_changes(engine, task_id, new_changes, logged)
    fields = {"status": "done"} if repair_legacy_status else snapshot.fields
    folded = _foldable(engine, task_id, fields)
    if folded:
        tasks.update_task(engine, task_id, writer="sync", **folded)
    current = tasks.get_task(engine, task_id)
    assert current is not None
    upsert_sync_state(
        engine,
        task_id,
        last_synced_version=current["version"],
        last_remote_etag=snapshot.updated_at,
    )
    if new_changes or folded:
        events.append_event(
            engine,
            "sync.imported",
            record_type="task",
            record_id=task_id,
            payload={
                "folded": sorted(folded),
                "changes": [change.id for change in new_changes],
            },
            writer="sync",
        )
        return "imported"
    return "noop"


def ingest_new_remote(engine: Engine, client: RemoteClient) -> list[str]:
    """Remote-only issues become new local records via ``sync_state.remote_id``."""
    known = {
        row["remote_id"] for row in all_sync_state(engine) if row["remote_id"] is not None
    }
    created: list[str] = []
    for snapshot in client.list_remote():
        if snapshot.remote_id in known:
            continue
        fields = snapshot.fields
        task = tasks.add_task(
            engine,
            fields.get("title", f"remote #{snapshot.remote_id}"),
            body=fields.get("body"),
            priority=fields.get("priority", 2),
            writer="sync",
        )
        # The remote's view of the record is authoritative for status on a
        # fresh ingest: a closed remote issue must not land as ``todo``
        # (#123). add_task has no status parameter, so fold it in after.
        status = fields.get("status")
        if status in tasks.STATUSES and status != "todo":
            task = tasks.update_task(engine, task["id"], status=status, writer="sync")
        upsert_sync_state(
            engine,
            task["id"],
            remote_id=snapshot.remote_id,
            last_synced_version=task["version"],
            last_remote_etag=snapshot.updated_at,
        )
        events.append_event(
            engine,
            "sync.ingested_new",
            record_type="task",
            record_id=task["id"],
            payload={"remote_id": snapshot.remote_id},
            source="github",
            writer="sync",
        )
        created.append(task["id"])
    return created


def sync_all(engine: Engine, client: RemoteClient) -> dict[str, int]:
    """One full pass: ingest new remote records, then sync every local task.

    A per-record failure is contained, not fatal: it is counted as
    ``error`` and recorded in the event log so the pass survives one bad
    record and reports the rest (#123). Without containment a single
    rejected remote call aborts the whole pass, and records later in the
    list never reconcile.
    """
    outcomes: dict[str, int] = {}

    def run(task_id: str) -> None:
        try:
            outcome = sync_record(engine, client, task_id)
        except Exception as exc:
            outcomes["error"] = outcomes.get("error", 0) + 1
            events.append_event(
                engine,
                "sync.record_failed",
                record_type="task",
                record_id=task_id,
                payload={"error": str(exc)},
                writer="sync",
            )
            return
        outcomes[outcome] = outcomes.get(outcome, 0) + 1

    for task_id in ingest_new_remote(engine, client):
        outcomes["ingested"] = outcomes.get("ingested", 0) + 1
        run(task_id)
    for row in tasks.list_tasks(engine):
        run(row["id"])
    return outcomes


def delete_task(engine: Engine, client: RemoteClient, task_id: str, *, writer: str = "cli") -> dict[str, Any]:
    """Delete a local task; close the remote record; record a tombstone.

    Nothing is destroyed on either side: the remote issue is closed (not
    deleted) and a ``task.deleted`` tombstone event keeps the local audit
    trail intact.
    """
    task = tasks.get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    state = get_sync_state(engine, task_id)
    remote_id = state["remote_id"] if state else None

    with engine.begin() as conn:
        conn.execute(delete(TaskDep).where(TaskDep.task_id == task_id))
        conn.execute(delete(TaskDep).where(TaskDep.depends_on_id == task_id))
        conn.execute(delete(Trace).where(Trace.task_id == task_id))
        conn.execute(delete(Lesson).where(Lesson.source_task_id == task_id))
        conn.execute(delete(Fact).where(Fact.task_id == task_id))
        conn.execute(delete(Appendix).where(Appendix.task_id == task_id))
        conn.execute(
            delete(Lock).where(Lock.record_type == "task", Lock.record_id == task_id)
        )
        conn.execute(delete(Task).where(Task.id == task_id))

    if remote_id is not None:
        client.close(remote_id)
        events.append_event(
            engine,
            "sync.closed_remote",
            record_type="task",
            record_id=task_id,
            payload={"remote_id": remote_id},
            writer="sync",
        )
    events.append_event(
        engine,
        "task.deleted",
        record_type="task",
        record_id=task_id,
        payload={"tombstone": True, "title": task["title"], "remote_id": remote_id},
        writer=writer,
    )
    return {"task_id": task_id, "tombstone": True, "remote_closed": remote_id is not None}


def review_tasks(engine: Engine) -> list[dict[str, Any]]:
    """Records marked ``needs_review`` — the conflict surface."""
    return tasks.list_tasks(engine, status="needs_review")
