"""monitored repositories for repository monitoring

Revision ID: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitored_repos",
        sa.Column("repo", sa.Text, primary_key=True),
        sa.Column("added_at", sa.REAL, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("monitored_repos")
