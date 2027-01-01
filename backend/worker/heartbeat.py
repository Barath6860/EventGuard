"""Report progress from the actual delivery loop, including idle queue checks."""
import logging
from datetime import timedelta
from time import monotonic
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from backend.app.models import WorkerHeartbeat as Beat

STALE = timedelta(seconds=20)
logger = logging.getLogger(__name__)


class Heartbeat:
    def __init__(self, group_id, expected):
        self.id = uuid4()
        self.group_id = group_id
        self.expected = expected
        self.next_write = 0
        self.next_cleanup = 0

    def tick(self, engine):
        now = monotonic()
        if now < self.next_write:
            return
        self.next_write = now + 5
        statement = insert(Beat).values(id=self.id, group_id=self.group_id,
                                        expected=self.expected, seen_at=func.now())
        try:
            with engine.begin() as db:
                if now >= self.next_cleanup:
                    db.execute(delete(Beat).where(Beat.seen_at < func.now() - timedelta(minutes=5)))
                    self.next_cleanup = now + 60
                db.execute(statement.on_conflict_do_update(index_elements=[Beat.id], set_={"seen_at": func.now()}))
        except SQLAlchemyError:
            logger.warning("Worker heartbeat unavailable. Check database and migrations.")

    def close(self, engine):
        if self.next_write:
            try:
                with engine.begin() as db:
                    db.execute(delete(Beat).where(Beat.id == self.id))
            except SQLAlchemyError:
                logger.warning("Worker heartbeat will expire.")


def worker_counts(session):
    groups = session.execute(
        select(func.count(), func.max(Beat.expected))
        .where(Beat.seen_at >= func.now() - STALE).group_by(Beat.group_id)
    ).all()
    return sum(active for active, _ in groups), sum(target for _, target in groups)
