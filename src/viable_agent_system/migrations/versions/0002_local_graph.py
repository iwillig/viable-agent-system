"""local graph: all 11 tables, indexes, and events append-only triggers

Implements docs/schema.md (the approved column-level schema, issue #31) on
top of the 0001 baseline. One clarification vs the doc's prose: SQLite
only allows AUTOINCREMENT on an INTEGER PRIMARY KEY, so ``events.seq`` is
the INTEGER PRIMARY KEY AUTOINCREMENT (the monotonic logical clock, D4)
and ``events.uuid`` is TEXT NOT NULL UNIQUE.

Revision ID: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- tasks -------------------------------------------------------------
    op.create_table(
        "tasks",
        sa.Column("id", sa.Text, primary_key=True),  # ULID (D1)
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("body", sa.Text),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("priority", sa.Integer, nullable=False, server_default="2"),
        sa.Column("parent_id", sa.Text, sa.ForeignKey("tasks.id")),
        sa.Column("check_cmd", sa.Text),
        sa.Column("check_exit", sa.Integer, nullable=False, server_default="0"),
        sa.Column("check_result", sa.Text),
        sa.Column("check_run_at", sa.REAL),
        sa.Column("template_id", sa.Text),  # reserved for Phase 4
        sa.Column("version", sa.Integer, nullable=False, server_default="0"),  # OCC
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.Column("updated_at", sa.REAL, nullable=False),
        sa.CheckConstraint(
            "status IN ('todo', 'in_progress', 'blocked', 'needs_review', 'done')",
            name="ck_tasks_status",
        ),
    )

    # --- task_deps (D2 junction) -------------------------------------------
    op.create_table(
        "task_deps",
        sa.Column("task_id", sa.Text, sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("depends_on_id", sa.Text, sa.ForeignKey("tasks.id"), nullable=False),
        sa.PrimaryKeyConstraint("task_id", "depends_on_id"),
    )

    # --- traces (D3) ---------------------------------------------------------
    op.create_table(
        "traces",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("task_id", sa.Text, sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("writer", sa.Text, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.CheckConstraint(
            "type IN ('thought', 'action', 'observation', 'reflection', 'decision')",
            name="ck_traces_type",
        ),
    )

    # --- lessons -------------------------------------------------------------
    op.create_table(
        "lessons",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("confidence", sa.REAL, nullable=False, server_default="0.5"),
        sa.Column("status", sa.Text, nullable=False, server_default="'active'"),
        sa.Column("source_task_id", sa.Text, sa.ForeignKey("tasks.id")),
        sa.Column("tags", sa.Text),  # JSON array
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.Column("updated_at", sa.REAL, nullable=False),
        sa.CheckConstraint("status IN ('active', 'retired')", name="ck_lessons_status"),
    )

    # --- facts -----------------------------------------------------------------
    op.create_table(
        "facts",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("task_id", sa.Text, sa.ForeignKey("tasks.id")),
        sa.Column("writer", sa.Text, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.CheckConstraint("scope IN ('plan', 'global')", name="ck_facts_scope"),
    )

    # --- events (the audit spine) ----------------------------------------------
    # seq is the logical clock (D4): INTEGER PRIMARY KEY AUTOINCREMENT is the
    # only SQLite shape that yields a monotonic, never-reused auto column.
    op.create_table(
        "events",
        sa.Column("uuid", sa.Text, nullable=False, unique=True),
        sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("record_type", sa.Text),
        sa.Column("record_id", sa.Text),
        sa.Column("payload", sa.Text),  # JSON
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("writer", sa.Text, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.Column("prev_hash", sa.Text, nullable=False),
        sa.CheckConstraint(
            "source IN ('local', 'github', 'system')", name="ck_events_source"
        ),
    )

    # --- locks (verbatim from sync-design.md) -----------------------------------
    op.create_table(
        "locks",
        sa.Column("record_type", sa.Text, nullable=False),
        sa.Column("record_id", sa.Text, nullable=False),
        sa.Column("owner", sa.Text, nullable=False),
        sa.Column("expires_at", sa.REAL, nullable=False),
        sa.Column("heartbeat_at", sa.REAL, nullable=False),
        sa.PrimaryKeyConstraint("record_type", "record_id"),
    )

    # --- sync_state (verbatim from sync-design.md) -------------------------------
    op.create_table(
        "sync_state",
        sa.Column("record_type", sa.Text, nullable=False),
        sa.Column("record_id", sa.Text, nullable=False),
        sa.Column("remote_id", sa.Integer),
        sa.Column("last_synced_version", sa.Integer),
        sa.Column("last_remote_etag", sa.Text),
        sa.PrimaryKeyConstraint("record_type", "record_id"),
    )

    # --- annotations ---------------------------------------------------------------
    op.create_table(
        "annotations",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("target_type", sa.Text, nullable=False),
        sa.Column("target_id", sa.Text, nullable=False),
        sa.Column("remote_ref", sa.Text),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("writer", sa.Text, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
    )

    # --- review_runs (reserved for Phase 4+; created empty) --------------------------
    op.create_table(
        "review_runs",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("target_type", sa.Text, nullable=False),
        sa.Column("target_id", sa.Text, nullable=False),
        sa.Column("model", sa.Text, nullable=False),
        sa.Column("reviewer_model", sa.Text, nullable=False),
        sa.Column("verdict", sa.Text),
        sa.Column("findings", sa.Text),  # JSON
        sa.Column("divergence_points", sa.Text),  # JSON — aggregation basis
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.CheckConstraint(
            "verdict IS NULL OR verdict IN ('pass', 'fail', 'needs_review')",
            name="ck_review_runs_verdict",
        ),
        sa.CheckConstraint("status IN ('running', 'complete')", name="ck_review_runs_status"),
    )

    # --- appendix ---------------------------------------------------------------------
    op.create_table(
        "appendix",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("task_id", sa.Text, sa.ForeignKey("tasks.id")),
        sa.Column("created_at", sa.REAL, nullable=False),
    )

    # --- indexes (docs/schema.md "Indexes") --------------------------------------------
    op.create_index("ix_tasks_status_priority", "tasks", ["status", "priority"])
    op.create_index("ix_tasks_parent_id", "tasks", ["parent_id"])
    op.create_index("ix_traces_task_created", "traces", ["task_id", "created_at"])
    op.create_index("ix_events_record", "events", ["record_type", "record_id"])
    op.create_index("ix_locks_expires_at", "locks", ["expires_at"])
    op.create_index("ix_lessons_status_confidence", "lessons", ["status", "confidence"])

    # --- events append-only enforcement (D5; verbatim from docs/schema.md) --------------
    op.execute(
        """
        CREATE TRIGGER events_no_update BEFORE UPDATE ON events
        BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;
        """
    )
    op.execute(
        """
        CREATE TRIGGER events_no_delete BEFORE DELETE ON events
        BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS events_no_update")
    op.execute("DROP TRIGGER IF EXISTS events_no_delete")
    for table in (
        "appendix",
        "review_runs",
        "annotations",
        "sync_state",
        "locks",
        "events",
        "facts",
        "lessons",
        "traces",
        "task_deps",
        "tasks",
    ):
        op.drop_table(table)
