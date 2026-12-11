"""Track manual retry reservations and the policy used for a delivery attempt."""

from alembic import op
import sqlalchemy as sa


revision = "0007_manual_retry"
down_revision = "0006_anomaly_scores"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("manual_retry_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("delivery_attempts", sa.Column("is_manual", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("delivery_attempts", sa.Column("retryable", sa.Boolean(), nullable=True))
    op.add_column("delivery_attempts", sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("delivery_attempts", sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("delivery_attempts", sa.Column("retry_not_before", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("delivery_attempts", "scheduled_at")
    op.drop_column("delivery_attempts", "next_attempt_at")
    op.drop_column("delivery_attempts", "retry_not_before")
    op.drop_column("delivery_attempts", "retryable")
    op.drop_column("delivery_attempts", "is_manual")
    op.drop_column("events", "manual_retry_count")
