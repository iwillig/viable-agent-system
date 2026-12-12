"""lesson reinforcement anchor for deterministic confidence decay

Revision ID: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable preserves databases created by 0002; decay falls back to
    # created_at for those rows and new writes populate this anchor.
    op.add_column("lessons", sa.Column("reinforced_at", sa.REAL, nullable=True))


def downgrade() -> None:
    op.drop_column("lessons", "reinforced_at")
