"""Store anomaly scores and alerts for completed metric windows."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "0006_anomaly_scores"
down_revision = "0005_metric_windows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("metric_windows", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "anomaly_scores",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("window_id", sa.Uuid(), sa.ForeignKey("metric_windows.id"), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("window_revision", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("is_anomaly", sa.Boolean(), nullable=False),
        sa.Column("evidence", JSONB(), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("window_id", "model_version", name="uq_anomaly_scores_window_model"),
    )
    op.create_table(
        "anomaly_alerts",
        sa.Column("score_id", sa.Uuid(), sa.ForeignKey("anomaly_scores.id"), primary_key=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("anomaly_alerts")
    op.drop_table("anomaly_scores")
    op.drop_column("metric_windows", "revision")
