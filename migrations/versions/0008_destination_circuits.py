"""Persist destination circuits and link new attempts to their circuit generation."""

from alembic import op
import sqlalchemy as sa


revision = "0008_destination_circuits"
down_revision = "0007_manual_retry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "destination_circuits",
        sa.Column("destination_id", sa.Text(), primary_key=True),
        sa.Column("state", sa.Text(), nullable=False, server_default="CLOSED"),
        sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generation", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("opened_at", sa.DateTime(timezone=True)),
        sa.Column("next_probe_at", sa.DateTime(timezone=True)),
        sa.Column("transitioned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("probe_token", sa.Uuid()),
        sa.Column("probe_until", sa.DateTime(timezone=True)),
        sa.CheckConstraint("state IN ('CLOSED', 'OPEN', 'HALF_OPEN')", name="ck_destination_circuit_state"),
    )
    op.add_column("events", sa.Column("destination_id", sa.Text(), nullable=False, server_default="order-confirmation"))
    op.create_index("ix_events_destination_status_next", "events", ["destination_id", "status", "next_attempt_at"])
    op.add_column("delivery_attempts", sa.Column("circuit_generation", sa.BigInteger()))
    op.add_column("delivery_attempts", sa.Column("is_circuit_probe", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("INSERT INTO destination_circuits (destination_id) VALUES ('order-confirmation')")


def downgrade() -> None:
    op.drop_column("delivery_attempts", "is_circuit_probe")
    op.drop_column("delivery_attempts", "circuit_generation")
    op.drop_index("ix_events_destination_status_next", table_name="events")
    op.drop_column("events", "destination_id")
    op.drop_table("destination_circuits")
