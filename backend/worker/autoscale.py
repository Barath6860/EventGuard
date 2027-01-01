"""Local single-supervisor scaling. Each child can finish one outstanding delivery."""
import logging
import time
from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.models import DEFAULT_DESTINATION, DeliveryAttempt, DestinationCircuit, Event
from backend.worker.capacity import Capacity
from backend.worker.queue import eligible_events

logger = logging.getLogger(__name__)
MAX_AUTO = 4
QUIET_SECONDS = 30
CHECK_SECONDS = 1
# Allow at most 25 delivery-loop starts per second per process in automatic mode.
MIN_INTERVAL = .04


def snapshot(engine, destination):
    # A bounded sample is enough for every growth threshold, even for a huge backlog.
    ready = select(Event.next_attempt_at.label("due")).where(
        Event.destination_id == DEFAULT_DESTINATION, *eligible_events(func.now())
    ).order_by(Event.next_attempt_at, Event.created_at, Event.id).limit(201).subquery()
    with engine.connect() as conn:
        healthy = conn.scalar(select(
            (DestinationCircuit.state == "CLOSED") & (DestinationCircuit.failure_count == 0)
        ).where(DestinationCircuit.destination_id == DEFAULT_DESTINATION))
        throttled = conn.scalar(select(select(DeliveryAttempt.id).where(
            DeliveryAttempt.destination == destination,
            DeliveryAttempt.finished_at >= func.now() - timedelta(seconds=10),
            DeliveryAttempt.http_status.in_((429, 500, 502, 503, 504)),
        ).exists()))
        if not healthy or throttled:
            return 0, 0, "receiver"
        count, age = conn.execute(select(
            func.count(), func.extract("epoch", func.now() - func.min(ready.c.due))
        ).select_from(ready)).one()
        # Leave five slots beyond the new worker's two connections.
        free = conn.scalar(text("""
            SELECT current_setting('max_connections')::int
                 - current_setting('superuser_reserved_connections')::int
                 - coalesce(current_setting('reserved_connections', true)::int, 0)
                 - count(*) FROM pg_stat_activity WHERE backend_type='client backend'
        """))
        return count, float(age or 0), "database" if free < 7 else None


class Policy:
    def __init__(self, limit):
        self.limit = limit
        self.quiet_since = None
        self.grow_after = 0

    def target(self, current, ready, age, pressure, now):
        if pressure:
            self.quiet_since = None
            if pressure == "warming":
                return current
            self.grow_after = now + 10
            return 1

        desired = 1 + sum(ready >= n for n in (51, 101, 201))
        if ready >= 2 and age >= 2:
            desired = max(2, desired)
        desired = min(desired, self.limit)
        if desired >= current:
            self.quiet_since = None
            if desired > current and now >= self.grow_after:
                return current + 1
            return current
        if self.quiet_since is None:
            self.quiet_since = now
        if now - self.quiet_since >= QUIET_SECONDS:
            self.quiet_since = None
            self.grow_after = now + 5
            return desired
        return current


class Autoscaler:
    def __init__(self, limit, destination):
        self.policy = Policy(limit)
        self.destination = destination
        self.capacity = Capacity()
        self.next_check = 0

    def tick(self, engine, children, spawn):
        now = time.monotonic()
        if now < self.next_check:
            return
        self.next_check = now + CHECK_SECONDS
        pressure = self.capacity.pressure()
        try:
            count, age, blocked = snapshot(engine, self.destination)
        except SQLAlchemyError:
            count, age, blocked = 0, 0, "database"
        reason = blocked or pressure
        active = [stop for stop in children.values() if not stop.is_set()]
        current = len(active) + 1
        target = self.policy.target(current, count, age, reason, now)
        if target > current:
            # Retiring workers still count towards the process and connection budgets.
            if len(children) != len(active):
                return
            try:
                spawn()
            except (OSError, RuntimeError):
                self.policy.grow_after = now + QUIET_SECONDS
                logger.exception("Could not start another worker. Keeping current workers.")
                return
        elif target < current:
            for stop in active[target - 1:]:
                stop.set()
        else:
            return
        logger.info("Autoscale %s -> %s reason=%s", current, target,
                    reason or ("backlog" if target > current else "quiet"))
