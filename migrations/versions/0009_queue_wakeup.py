"""Order due work across statuses and wake listeners on committed inserts."""
from alembic import op
import sqlalchemy as sa

revision = "0009_queue_wakeup"
down_revision = "0008_destination_circuits"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_events_due_order", "events",
                    ["destination_id", "next_attempt_at", "created_at", "id"],
                    postgresql_where=sa.text("next_attempt_at IS NOT NULL"))
    op.execute("""
        CREATE FUNCTION eventguard_wake_worker() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_notify('eventguard_ready', '');
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER eventguard_inserted AFTER INSERT ON events
        FOR EACH ROW WHEN (NEW.status = 'PENDING')
        EXECUTE FUNCTION eventguard_wake_worker()
    """)


def downgrade():
    op.execute("DROP TRIGGER eventguard_inserted ON events")
    op.execute("DROP FUNCTION eventguard_wake_worker()")
    op.drop_index("ix_events_due_order", table_name="events")
