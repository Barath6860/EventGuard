"""Store the receiver's earliest permitted retry time."""

from alembic import op
import sqlalchemy as sa


revision = "0004_retry_not_before"
down_revision = "0003_worker_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("retry_not_before", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("events", "retry_not_before")
