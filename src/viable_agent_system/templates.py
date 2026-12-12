"""Reusable local template plans (Phase 4.1, issue #45).

A template plan is a local-first node containing an ordered recurring set
of steps. Instantiation creates ordinary tasks linked by ``parent_id`` and
sets their ``template_id``; no template step is implicitly projected to a
remote tracker. Projection is an explicit view: local is always fine-grained
and remote follows the template's coarse/fine granularity setting.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import events, tasks
from .ulid import new_ulid

GRANULARITIES = ("coarse", "fine")


def create_template(
    engine: Engine,
    name: str,
    *,
    description: str | None = None,
    projection_granularity: str = "coarse",
    writer: str = "cli",
) -> dict[str, Any]:
    if not name.strip():
        raise ValueError("template name must not be empty")
    if projection_granularity not in GRANULARITIES:
        raise ValueError(f"projection_granularity must be one of {GRANULARITIES}")
    template_id = new_ulid()
    now = time.time()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO template_plans(id, name, description, projection_granularity, created_at, updated_at) "
                "VALUES (:id, :name, :description, :granularity, :now, :now)"
            ),
            {"id": template_id, "name": name, "description": description, "granularity": projection_granularity, "now": now},
        )
    events.append_event(
        engine,
        "template.created",
        record_type="template_plan",
        record_id=template_id,
        payload={"name": name, "projection_granularity": projection_granularity},
        writer=writer,
    )
    result = get_template(engine, template_id)
    assert result is not None
    return result


def get_template(engine: Engine, template_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, name, description, projection_granularity, created_at, updated_at "
                "FROM template_plans WHERE id = :id"
            ),
            {"id": template_id},
        ).mappings().first()
    return dict(row) if row else None


def add_step(
    engine: Engine,
    template_id: str,
    title: str,
    *,
    body: str | None = None,
    check_cmd: str | None = None,
    position: int | None = None,
    writer: str = "cli",
) -> dict[str, Any]:
    template = get_template(engine, template_id)
    if template is None:
        raise KeyError(f"template {template_id!r} not found")
    if not title.strip():
        raise ValueError("template step title must not be empty")
    with engine.begin() as conn:
        if position is None:
            position = conn.execute(
                text("SELECT COALESCE(MAX(position) + 1, 0) FROM template_steps WHERE template_id = :id"),
                {"id": template_id},
            ).scalar_one()
        step_id = new_ulid()
        conn.execute(
            text(
                "INSERT INTO template_steps(id, template_id, position, title, body, check_cmd) "
                "VALUES (:id, :template, :position, :title, :body, :check)"
            ),
            {"id": step_id, "template": template_id, "position": position, "title": title, "body": body, "check": check_cmd},
        )
        conn.execute(
            text("UPDATE template_plans SET updated_at = :now WHERE id = :id"),
            {"now": time.time(), "id": template_id},
        )
    events.append_event(
        engine,
        "template.step_added",
        record_type="template_plan",
        record_id=template_id,
        payload={"step_id": step_id, "position": position, "title": title},
        writer=writer,
    )
    result = get_step(engine, step_id)
    assert result is not None
    return result


def get_step(engine: Engine, step_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, template_id, position, title, body, check_cmd FROM template_steps WHERE id = :id"),
            {"id": step_id},
        ).mappings().first()
    return dict(row) if row else None


def list_steps(engine: Engine, template_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, template_id, position, title, body, check_cmd FROM template_steps "
                "WHERE template_id = :id ORDER BY position ASC"
            ),
            {"id": template_id},
        ).mappings().all()
    return [dict(row) for row in rows]


def instantiate(
    engine: Engine,
    template_id: str,
    *,
    title: str | None = None,
    priority: int = 2,
    writer: str = "cli",
) -> dict[str, Any]:
    """Create a parent task and one child task per recurring template step."""
    template = get_template(engine, template_id)
    if template is None:
        raise KeyError(f"template {template_id!r} not found")
    steps = list_steps(engine, template_id)
    parent = tasks.add_task(
        engine,
        title or template["name"],
        body=template["description"],
        priority=priority,
        writer=writer,
    )
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE tasks SET template_id = :template WHERE id = :id"),
            {"template": template_id, "id": parent["id"]},
        )
    children: list[dict[str, Any]] = []
    for step in steps:
        child = tasks.add_task(
            engine,
            step["title"],
            body=step["body"],
            parent_id=parent["id"],
            check_cmd=step["check_cmd"],
            writer=writer,
        )
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE tasks SET template_id = :template WHERE id = :id"),
                {"template": template_id, "id": child["id"]},
            )
        children.append(tasks.get_task(engine, child["id"]) or child)
    events.append_event(
        engine,
        "template.instantiated",
        record_type="template_plan",
        record_id=template_id,
        payload={"parent_task_id": parent["id"], "child_count": len(children)},
        writer=writer,
    )
    parent = tasks.get_task(engine, parent["id"])
    assert parent is not None
    return {"template": template, "parent": parent, "children": children}


def project_template(engine: Engine, template_id: str, *, target: str = "remote") -> dict[str, Any]:
    """Return a projection view without mutating the template.

    ``target='local'`` always includes every step. ``target='remote'``
    includes steps only when the template is configured ``fine``; coarse
    projection exposes the outcome-level summary and step count only.
    """
    template = get_template(engine, template_id)
    if template is None:
        raise KeyError(f"template {template_id!r} not found")
    if target not in ("local", "remote"):
        raise ValueError("target must be 'local' or 'remote'")
    steps = list_steps(engine, template_id)
    projected: dict[str, Any] = {
        "id": template["id"],
        "title": template["name"],
        "body": template["description"],
        "projection": "fine" if target == "local" else template["projection_granularity"],
        "step_count": len(steps),
    }
    if target == "local" or template["projection_granularity"] == "fine":
        projected["steps"] = steps
    return projected
