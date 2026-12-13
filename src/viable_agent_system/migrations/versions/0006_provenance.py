"""Local run provenance contract (issue #140).

Revision ID: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ("provenance_runs", "provenance_artifacts", "provenance_observations", "provenance_models")
STATUS_CHECK = "capture_status IN ('exact', 'partial', 'redacted', 'unavailable')"


def upgrade() -> None:
    op.create_table(
        "provenance_runs",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("task_id", sa.Text, sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("source_namespace", sa.Text, nullable=False),
        sa.Column("session_id", sa.Text, nullable=False),
        sa.Column("attempt_id", sa.Text, nullable=False),
        sa.Column("agent", sa.Text, nullable=False),
        sa.Column("agent_version", sa.Text),
        sa.Column("adapter_version", sa.Text, nullable=False),
        sa.Column("contract_version", sa.Integer, nullable=False),
        sa.Column("parent_run_id", sa.Text, sa.ForeignKey("provenance_runs.id")),
        sa.Column("relationship", sa.Text),
        sa.Column("started_at", sa.REAL),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.UniqueConstraint("source_namespace", "session_id", "attempt_id", name="uq_provenance_run_source"),
        sa.CheckConstraint("relationship IN ('continuation', 'subagent')", name="ck_provenance_run_relationship"),
        sa.CheckConstraint("(parent_run_id IS NULL) = (relationship IS NULL)", name="ck_provenance_run_parent"),
    )
    op.create_index("ix_provenance_runs_task", "provenance_runs", ["task_id", "created_at"])
    op.create_table(
        "provenance_models",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("provenance_runs.id"), nullable=False),
        sa.Column("source_event_id", sa.Text, nullable=False),
        sa.Column("model_name", sa.Text),
        sa.Column("model_provider", sa.Text),
        sa.Column("model_revision", sa.Text),
        sa.Column("model_details", sa.Text, nullable=False),
        sa.Column("capture_status", sa.Text, nullable=False),
        sa.Column("observed_at", sa.REAL, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.UniqueConstraint("run_id", "source_event_id", name="uq_provenance_model_source"),
        sa.CheckConstraint(STATUS_CHECK, name="ck_provenance_model_status"),
        sa.CheckConstraint("capture_status != 'unavailable' OR model_name IS NULL", name="ck_provenance_model_unavailable"),
    )
    op.create_index("ix_provenance_models_run", "provenance_models", ["run_id", "observed_at"])
    op.create_table(
        "provenance_artifacts",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("provenance_runs.id"), nullable=False),
        sa.Column("source_artifact_id", sa.Text, nullable=False),
        sa.Column("capture_status", sa.Text, nullable=False),
        sa.Column("source_uri", sa.Text),
        sa.Column("media_type", sa.Text, nullable=False),
        sa.Column("content", sa.Text),
        sa.Column("sha256", sa.Text),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.UniqueConstraint("run_id", "source_artifact_id", name="uq_provenance_artifact_source"),
        sa.CheckConstraint(STATUS_CHECK, name="ck_provenance_artifact_status"),
        sa.CheckConstraint("capture_status != 'exact' OR content IS NOT NULL", name="ck_provenance_artifact_exact"),
        sa.CheckConstraint("capture_status != 'unavailable' OR content IS NULL", name="ck_provenance_artifact_unavailable"),
    )
    op.create_table(
        "provenance_observations",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("provenance_runs.id"), nullable=False),
        sa.Column("source_event_id", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("capture_status", sa.Text, nullable=False),
        sa.Column("observed_at", sa.REAL, nullable=False),
        sa.Column("effective_at", sa.REAL),
        sa.Column("invocation_id", sa.Text),
        sa.Column("artifact_id", sa.Text, sa.ForeignKey("provenance_artifacts.id")),
        sa.Column("payload", sa.Text),
        sa.UniqueConstraint("run_id", "source_event_id", name="uq_provenance_observation_source"),
        sa.CheckConstraint(STATUS_CHECK, name="ck_provenance_observation_status"),
        sa.CheckConstraint("kind IN ('trace', 'model', 'prompt', 'skill', 'outcome', 'lifecycle')", name="ck_provenance_observation_kind"),
    )
    op.create_index("ix_provenance_observations_run", "provenance_observations", ["run_id", "observed_at"])
    for table in TABLES:
        for operation in ("UPDATE", "DELETE"):
            op.execute(sa.text(
                f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'provenance is immutable'); END"
            ))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
