"""Observed model identity and runtime configuration (issue #142).

Revision ID: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

STATUS_CHECK = "capture_status IN ('exact', 'partial', 'redacted', 'unavailable')"


def upgrade() -> None:
    op.create_table(
        "provenance_model_observations",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("provenance_runs.id"), nullable=False),
        sa.Column("source_event_id", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("model_name", sa.Text),
        sa.Column("model_provider", sa.Text),
        sa.Column("model_revision", sa.Text),
        sa.Column("capture_status", sa.Text, nullable=False),
        sa.Column("invocation_id", sa.Text),
        sa.Column("effective_at", sa.REAL),
        sa.Column("observed_at", sa.REAL, nullable=False),
        sa.Column("runtime_version", sa.Text),
        sa.Column("options", sa.Text),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.UniqueConstraint("run_id", "source_event_id", name="uq_provenance_model_observation_source"),
        sa.CheckConstraint("role IN ('configured', 'reported')", name="ck_provenance_model_observation_role"),
        sa.CheckConstraint(STATUS_CHECK, name="ck_provenance_model_observation_status"),
        sa.CheckConstraint("capture_status != 'unavailable' OR model_name IS NULL", name="ck_provenance_model_observation_unavailable"),
    )
    op.create_index("ix_provenance_model_observations_run", "provenance_model_observations", ["run_id", "observed_at"])
    for operation in ("UPDATE", "DELETE"):
        op.execute(sa.text(
            f"CREATE TRIGGER provenance_model_observations_no_{operation.lower()} BEFORE {operation} "
            f"ON provenance_model_observations BEGIN SELECT RAISE(ABORT, 'provenance is immutable'); END"
        ))


def downgrade() -> None:
    op.drop_table("provenance_model_observations")
