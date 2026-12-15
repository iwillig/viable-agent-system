"""MCP server over stdio (issues #11, #118, #120).

Speaks newline-delimited JSON-RPC on stdin/stdout as the MCP stdio
transport requires. Read tools first, per the approved surface (#118);
mutations land in the follow-up issue. Every tool is a thin wrapper over
the same module APIs the CLI and TUI use, so the MCP surface cannot drift
from them. Tool exceptions become MCP tool errors; nothing prints on
stdout (the stdout-purity property is the guard).
"""

from __future__ import annotations

import threading
from typing import Any

import anyio
from mcp.server import MCPServer

from . import __version__
from . import db, evidence, events, lessons, pathology, recursion, schema_view, tasks, traces
from .paths import resolve

server = MCPServer(
    "viable-agent-system",
    version=__version__,
    instructions=(
        "VAS read surface: task queue, event log, pathology alerts, VSM "
        "health, database schema, and lessons."
    ),
)


# Serialises first-access migration across the server's concurrent tool
# calls: alembic's EnvironmentContext keeps global state, so two in-process
# upgrades racing on a fresh database can leave a stale version stamp with
# the schema ahead, bricking every later call (issue #129).
_migrate_lock = threading.Lock()


def _engine():
    """Resolve the database like the CLI does (flag > VAS_DB > config).

    Migrates on first access (lazy migrate-on-first-access, as the CLI
    does), so tools work against a fresh database without `vas init`
    first (issue #129). The migration runs under a lock so concurrent
    first calls serialise instead of racing.
    """
    resolved = resolve()
    resolved.db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = db.make_engine(resolved.db_path)
    with _migrate_lock:
        db.ensure_migrated(engine)
    return engine


@server.tool(name="vas_task_list", description="List tasks, optionally filtered by status.")
def vas_task_list(status: str | None = None, limit: int | None = None) -> dict[str, Any]:
    if status is not None and status not in tasks.STATUSES:
        raise ValueError(f"status must be one of {tasks.STATUSES}")
    return {"tasks": tasks.list_tasks(_engine(), status=status, limit=limit)}


@server.tool(name="vas_task_get", description="Fetch one task by id.")
def vas_task_get(task_id: str) -> dict[str, Any]:
    task = tasks.get_task(_engine(), task_id)
    if task is None:
        raise ValueError(f"no task {task_id}")
    return {"task": task}


@server.tool(name="vas_events_tail", description="Newest events from the hash-chained log.")
def vas_events_tail(limit: int = 10) -> dict[str, Any]:
    if limit < 0:
        raise ValueError("limit must be >= 0")
    return {"events": events.read_events(_engine())[-limit:]}


@server.tool(name="vas_alerts", description="Current pathology findings (S2 overload, S4 starvation).")
def vas_alerts() -> dict[str, Any]:
    return {"findings": [finding.as_dict() for finding in pathology.scan(_engine())]}


@server.tool(name="vas_health", description="VSM health view for a recursion level.")
def vas_health(level_id: str | None = None) -> dict[str, Any]:
    engine = _engine()
    levels = recursion.levels(engine)
    if level_id is None:
        level_id = levels[0] if levels else None
    if level_id is None:
        rows = tasks.list_tasks(engine)
        counts: dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        return {"levels": [], "global": {"tasks": len(rows), **counts}}
    if level_id not in levels:
        raise ValueError(f"unknown level {level_id}")
    return {"level": level_id, "vsm": recursion.vsm_view(engine, level_id)}


@server.tool(name="vas_schema", description="Database schema: tables with column/row counts.")
def vas_schema() -> dict[str, Any]:
    return {"tables": schema_view.table_stats(_engine())}


@server.tool(name="vas_lessons", description="Recorded lessons with confidence scores.")
def vas_lessons(active_only: bool = True) -> dict[str, Any]:
    return {"lessons": lessons.list_lessons(_engine(), active_only=active_only)}


@server.tool(name="vas_provenance_manifest", description=(
    "Schema-versioned evidence manifest for one provenance run: outcomes, "
    "trace/model/prompt/skill references, artifact metadata. Facts only; no "
    "raw content and no quality judgments."))
def vas_provenance_manifest(run_id: str) -> dict[str, Any]:
    return evidence.export_manifest(_engine(), run_id)


@server.tool(name="vas_task_add", description="Create a task; writer defaults to 'mcp'.")
def vas_task_add(
    title: str,
    body: str | None = None,
    priority: int = 2,
    parent_id: str | None = None,
    writer: str = "mcp",
) -> dict[str, Any]:
    if not title.strip():
        raise ValueError("title must not be empty")
    task = tasks.add_task(
        _engine(), title, body=body, priority=priority, parent_id=parent_id, writer=writer
    )
    return {"task": task}


@server.tool(name="vas_task_update", description="Update task fields (title/body/status/priority).")
def vas_task_update(
    task_id: str,
    title: str | None = None,
    body: str | None = None,
    status: str | None = None,
    priority: int | None = None,
    writer: str = "mcp",
) -> dict[str, Any]:
    fields = {
        name: value
        for name, value in (
            ("title", title),
            ("body", body),
            ("status", status),
            ("priority", priority),
        )
        if value is not None
    }
    if not fields:
        raise ValueError("nothing to update")
    return {"task": tasks.update_task(_engine(), task_id, writer=writer, **fields)}


@server.tool(name="vas_task_claim", description="Claim a lease and move the task to in_progress.")
def vas_task_claim(task_id: str, owner: str) -> dict[str, Any]:
    return {"task": tasks.claim_task(_engine(), task_id, owner=owner)}


@server.tool(name="vas_task_release", description="Release a lease held by owner.")
def vas_task_release(task_id: str, owner: str) -> dict[str, Any]:
    if not tasks.release_task(_engine(), task_id, owner=owner):
        raise ValueError(f"no live lease on {task_id} held by {owner}")
    return {"released": True}


@server.tool(name="vas_task_complete", description="Complete a task; gated on a recorded passing check.")
def vas_task_complete(task_id: str, writer: str = "mcp") -> dict[str, Any]:
    return {"task": tasks.complete_task(_engine(), task_id, writer=writer)}


@server.tool(name="vas_trace_add", description="Record a trace entry on a task.")
def vas_trace_add(task_id: str, trace_type: str, content: str) -> dict[str, Any]:
    return {"trace": traces.add_trace(_engine(), task_id, trace_type, content)}


async def serve():
    await server.run_stdio_async()


def main():
    anyio.run(serve)