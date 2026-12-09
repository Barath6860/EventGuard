"""Create the receiver's processed events and orders."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "0002_receiver_orders"
down_revision = "0001_create_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("receiver"))
    op.create_table(
        "processed_events",
        sa.Column("source", sa.Text(), primary_key=True),
        sa.Column("event_key", sa.Text(), primary_key=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("business_result", JSONB(), nullable=False),
        schema="receiver",
    )
    op.create_table(
        "orders",
        sa.Column("order_id", sa.Text(), primary_key=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("event_key", sa.Text(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source", "event_key"], ["receiver.processed_events.source", "receiver.processed_events.event_key"]
        ),
        schema="receiver",
    )


def downgrade() -> None:
    op.drop_table("orders", schema="receiver")
    op.drop_table("processed_events", schema="receiver")
    op.execute(sa.schema.DropSchema("receiver"))
