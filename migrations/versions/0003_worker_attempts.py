"""Add durable worker scheduling and delivery attempt history."""

from alembic import op
import sqlalchemy as sa


revision = "0003_worker_attempts"
down_revision = "0002_receiver_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("next_attempt_at", sa.DateTime(timezone=True)))
    op.add_column("events", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("events", sa.Column("lease_token", sa.Uuid()))
    op.add_column("events", sa.Column("lease_until", sa.DateTime(timezone=True)))
    op.add_column("events", sa.Column("last_error", sa.Text()))

    # Older pending events remain eligible. Terminal events keep their original status.
    op.execute("UPDATE events SET next_attempt_at = created_at WHERE status = 'PENDING'")
    op.alter_column("events", "next_attempt_at", server_default=sa.func.now())
    op.create_index("ix_events_status_next_attempt_at", "events", ["status", "next_attempt_at"])
    op.create_index("ix_events_status_lease_until", "events", ["status", "lease_until"])

    op.create_table(
        "delivery_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("events.id"), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("http_status", sa.Integer()),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("error_type", sa.Text()),
        sa.UniqueConstraint("event_id", "attempt_no", name="uq_delivery_attempts_event_number"),
    )


def downgrade() -> None:
    op.drop_table("delivery_attempts")
    op.drop_index("ix_events_status_lease_until", table_name="events")
    op.drop_index("ix_events_status_next_attempt_at", table_name="events")
    op.drop_column("events", "last_error")
    op.drop_column("events", "lease_until")
    op.drop_column("events", "lease_token")
    op.drop_column("events", "attempt_count")
    op.drop_column("events", "next_attempt_at")
