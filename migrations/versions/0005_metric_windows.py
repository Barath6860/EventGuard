"""Store completed delivery metrics by destination and UTC minute."""

from alembic import op
import sqlalchemy as sa


revision = "0005_metric_windows"
down_revision = "0004_retry_not_before"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("delivery_attempts", sa.Column("destination", sa.Text()))
    op.add_column("delivery_attempts", sa.Column(
        "metrics_recorded", sa.Boolean(), nullable=False, server_default=sa.false()
    ))
    op.create_index("ix_delivery_attempts_destination_finished", "delivery_attempts", ["destination", "finished_at"])
    op.create_index(
        "ix_delivery_attempts_unrecorded_metrics", "delivery_attempts", ["finished_at"],
        postgresql_where=sa.text("NOT metrics_recorded AND finished_at IS NOT NULL"),
    )
    op.create_table(
        "metric_windows",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("destination", sa.Text(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("error_rate", sa.Float()),
        sa.Column("timeout_rate", sa.Float()),
        sa.Column("p95_latency_ms", sa.Integer()),
        sa.Column("retry_rate", sa.Float()),
        sa.Column("abandoned_count", sa.Integer(), nullable=False),
        sa.UniqueConstraint("destination", "window_start", "window_end", name="uq_metric_windows_destination_period"),
    )


def downgrade() -> None:
    op.drop_table("metric_windows")
    op.drop_index("ix_delivery_attempts_unrecorded_metrics", table_name="delivery_attempts")
    op.drop_index("ix_delivery_attempts_destination_finished", table_name="delivery_attempts")
    op.drop_column("delivery_attempts", "metrics_recorded")
    op.drop_column("delivery_attempts", "destination")
