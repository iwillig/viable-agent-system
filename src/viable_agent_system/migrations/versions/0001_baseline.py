"""baseline: vas_meta release/schema link table

Phase 1.0 (issue #39) establishes the migration system itself: the
``vas_meta`` table records which vas release last migrated the database —
the release<->schema link used for diagnostics and future compatibility
gates. The full local-graph schema lands in issue #31 as the next revision.

Revision ID: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vas_meta",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("value", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("vas_meta")
