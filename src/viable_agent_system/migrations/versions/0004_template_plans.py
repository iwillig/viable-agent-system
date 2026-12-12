"""first-class local template plans and recurring steps

Revision ID: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "template_plans",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("projection_granularity", sa.Text, nullable=False, server_default="'coarse'"),
        sa.Column("created_at", sa.REAL, nullable=False),
        sa.Column("updated_at", sa.REAL, nullable=False),
        sa.CheckConstraint(
            "projection_granularity IN ('coarse', 'fine')",
            name="ck_template_plans_granularity",
        ),
    )
    op.create_table(
        "template_steps",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("template_id", sa.Text, sa.ForeignKey("template_plans.id"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("body", sa.Text),
        sa.Column("check_cmd", sa.Text),
        sa.UniqueConstraint("template_id", "position", name="uq_template_steps_position"),
    )
    op.create_index("ix_template_steps_template_position", "template_steps", ["template_id", "position"])


def downgrade() -> None:
    op.drop_index("ix_template_steps_template_position", table_name="template_steps")
    op.drop_table("template_steps")
    op.drop_table("template_plans")
