"""Declarative models: the single source of truth for the VAS schema (issue #93).

One model per table, mirroring the alembic migration set (0001–0005) exactly:
column types (including ``REAL``), nullability, ``server_default`` s, named
CHECK/UNIQUE/PK constraints, all named indexes, and foreign keys. The
migration scripts remain the way the schema is *built*; this module is the
metadata alembic compares against, so ``alembic revision --autogenerate``
and the drift gate in ``tests/test_models.py`` have something to diff.

Not represented here (they live only in the migrations, by design):

- The ``events`` append-only triggers (``events_no_update`` /
  ``events_no_delete``) — DDL that declarative metadata cannot express.
- ``vas_meta``'s ``app_version`` rows — data, not schema.

Keep this module and the migrations in sync: if you change one, the drift
gate test fails until you change the other.
"""

from __future__ import annotations

from sqlalchemy import (
    REAL,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base whose ``metadata`` feeds alembic's ``target_metadata``."""


class VasMeta(Base):
    """Release<->schema link: which vas release last migrated the database."""

    __tablename__ = "vas_meta"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Task(Base):
    """A unit of work (docs/schema.md, decision D1: ULID text primary keys)."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('todo', 'in_progress', 'blocked', 'needs_review', 'done')",
            name="ck_tasks_status",
        ),
        Index("ix_tasks_status_priority", "status", "priority"),
        Index("ix_tasks_parent_id", "parent_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)  # ULID (D1)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, server_default="2")
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"))
    check_cmd: Mapped[str | None] = mapped_column(Text)
    check_exit: Mapped[int] = mapped_column(Integer, server_default="0")
    check_result: Mapped[str | None] = mapped_column(Text)
    check_run_at: Mapped[float | None] = mapped_column(REAL)
    template_id: Mapped[str | None] = mapped_column(Text)  # reserved for Phase 4
    version: Mapped[int] = mapped_column(Integer, server_default="0")  # OCC
    created_at: Mapped[float] = mapped_column(REAL)
    updated_at: Mapped[float] = mapped_column(REAL)


class TaskDep(Base):
    """Junction table for task dependencies (docs/schema.md, decision D2)."""

    __tablename__ = "task_deps"

    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    depends_on_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)


class Trace(Base):
    """ReAct trace entries (docs/schema.md, decision D3)."""

    __tablename__ = "traces"
    __table_args__ = (
        CheckConstraint(
            "type IN ('thought', 'action', 'observation', 'reflection', 'decision')",
            name="ck_traces_type",
        ),
        Index("ix_traces_task_created", "task_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    type: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    writer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(REAL)


class Lesson(Base):
    """A Reflexion lesson with a confidence score (docs/schema.md)."""

    __tablename__ = "lessons"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'retired')", name="ck_lessons_status"),
        Index("ix_lessons_status_confidence", "status", "confidence"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(REAL, server_default="0.5")
    status: Mapped[str] = mapped_column(Text, server_default="'active'")
    source_task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"))
    tags: Mapped[str | None] = mapped_column(Text)  # JSON array
    created_at: Mapped[float] = mapped_column(REAL)
    updated_at: Mapped[float] = mapped_column(REAL)
    #: Anchor for deterministic confidence decay (migration 0003); nullable
    #: preserves databases created by 0002.
    reinforced_at: Mapped[float | None] = mapped_column(REAL)


class Fact(Base):
    """Plan-scoped or global knowledge (docs/schema.md)."""

    __tablename__ = "facts"
    __table_args__ = (
        CheckConstraint("scope IN ('plan', 'global')", name="ck_facts_scope"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"))
    writer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(REAL)


class Event(Base):
    """Append-only audit spine (docs/schema.md, decisions D4/D5).

    ``seq`` is the monotonic logical clock: SQLite only yields a
    never-reused AUTOINCREMENT column on an INTEGER PRIMARY KEY, so ``seq``
    is the PK and ``uuid`` is TEXT NOT NULL UNIQUE. Append-only enforcement
    lives in the migration's triggers, not here.
    """

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "source IN ('local', 'github', 'system')", name="ck_events_source"
        ),
        Index("ix_events_record", "record_type", "record_id"),
    )

    uuid: Mapped[str] = mapped_column(Text, unique=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(Text)
    record_type: Mapped[str | None] = mapped_column(Text)
    record_id: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[str | None] = mapped_column(Text)  # JSON
    source: Mapped[str] = mapped_column(Text)
    writer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(REAL)
    prev_hash: Mapped[str] = mapped_column(Text)


class Lock(Base):
    """Lease state (sync-design.md)."""

    __tablename__ = "locks"
    __table_args__ = (Index("ix_locks_expires_at", "expires_at"),)

    record_type: Mapped[str] = mapped_column(Text, primary_key=True)
    record_id: Mapped[str] = mapped_column(Text, primary_key=True)
    owner: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[float] = mapped_column(REAL)
    heartbeat_at: Mapped[float] = mapped_column(REAL)


class SyncState(Base):
    """Per-record sync bookkeeping (sync-design.md)."""

    __tablename__ = "sync_state"

    record_type: Mapped[str] = mapped_column(Text, primary_key=True)
    record_id: Mapped[str] = mapped_column(Text, primary_key=True)
    remote_id: Mapped[int | None] = mapped_column(Integer)
    last_synced_version: Mapped[int | None] = mapped_column(Integer)
    last_remote_etag: Mapped[str | None] = mapped_column(Text)


class Annotation(Base):
    """Human/agent annotations on records."""

    __tablename__ = "annotations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str] = mapped_column(Text)
    remote_ref: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    writer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(REAL)


class ReviewRun(Base):
    """Review runs (reserved for Phase 4+; created empty by migration 0002)."""

    __tablename__ = "review_runs"
    __table_args__ = (
        CheckConstraint(
            "verdict IS NULL OR verdict IN ('pass', 'fail', 'needs_review')",
            name="ck_review_runs_verdict",
        ),
        CheckConstraint("status IN ('running', 'complete')", name="ck_review_runs_status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    reviewer_model: Mapped[str] = mapped_column(Text)
    verdict: Mapped[str | None] = mapped_column(Text)
    findings: Mapped[str | None] = mapped_column(Text)  # JSON
    divergence_points: Mapped[str | None] = mapped_column(Text)  # JSON
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(REAL)


class Appendix(Base):
    """Raw appendix: local, user-controlled, never projected (issue #30)."""

    __tablename__ = "appendix"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"))
    created_at: Mapped[float] = mapped_column(REAL)


class TemplatePlan(Base):
    """First-class local template plans (migration 0004)."""

    __tablename__ = "template_plans"
    __table_args__ = (
        CheckConstraint(
            "projection_granularity IN ('coarse', 'fine')",
            name="ck_template_plans_granularity",
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    projection_granularity: Mapped[str] = mapped_column(
        Text, server_default="'coarse'"
    )
    created_at: Mapped[float] = mapped_column(REAL)
    updated_at: Mapped[float] = mapped_column(REAL)


class TemplateStep(Base):
    """Recurring steps of a template plan (migration 0004)."""

    __tablename__ = "template_steps"
    __table_args__ = (
        UniqueConstraint("template_id", "position", name="uq_template_steps_position"),
        Index("ix_template_steps_template_position", "template_id", "position"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    template_id: Mapped[str] = mapped_column(ForeignKey("template_plans.id"))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    check_cmd: Mapped[str | None] = mapped_column(Text)


class MonitoredRepo(Base):
    """Repositories under monitoring (migration 0005)."""

    __tablename__ = "monitored_repos"

    repo: Mapped[str] = mapped_column(Text, primary_key=True)
    added_at: Mapped[float] = mapped_column(REAL)