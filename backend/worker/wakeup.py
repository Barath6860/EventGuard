"""PostgreSQL signals are only hints. The durable queue is always authoritative."""
import logging
import time

import psycopg
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


class QueueWakeup:
    def __init__(self, engine):
        self.engine = engine
        self.connection = None
        self.retry_at = 0.0

    def listen(self):
        if self.connection is not None or time.monotonic() < self.retry_at:
            return
        try:
            # LISTEN is session state. Never return this connection to the query pool.
            raw = self.engine.raw_connection()
            raw.detach()
            self.connection = raw
            raw.dbapi_connection.autocommit = True
            raw.dbapi_connection.execute("LISTEN eventguard_ready")
        except (psycopg.Error, SQLAlchemyError):
            self.fallback()

    def fallback(self):
        self.close()
        self.retry_at = time.monotonic() + 5
        logger.warning("Queue listener unavailable. Using timed polling.")

    def wait(self, seconds):
        if self.connection is not None:
            try:
                # Drain a packet together, even when many inserts arrived during delivery.
                for _ in self.connection.dbapi_connection.notifies(timeout=seconds, stop_after=1):
                    pass
                return
            except psycopg.Error:
                self.fallback()
        time.sleep(seconds)

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None
