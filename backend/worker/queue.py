from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from backend.app.models import DeliveryAttempt, Event
from backend.worker.retry_policy import MAX_RETRY_DELAY, backoff_delay, retry_not_before


LEASE_SECONDS = 30
MAX_ATTEMPTS = 6


@dataclass(frozen=True)
class Claim:
    event_id: UUID
    token: UUID
    attempt_no: int
    submission: dict


def get_attempt(session: Session, event_id: UUID, attempt_no: int) -> DeliveryAttempt:
    return session.scalars(
        select(DeliveryAttempt).where(
            DeliveryAttempt.event_id == event_id, DeliveryAttempt.attempt_no == attempt_no
        )
    ).one()


def recover_expired_lease(database_engine: Engine) -> UUID | None:
    with Session(database_engine) as session, session.begin():
        event = session.scalar(
            select(Event)
            .where(Event.status == "IN_PROGRESS", Event.lease_until <= func.now())
            .order_by(Event.lease_until, Event.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return None

        now = session.scalar(select(func.clock_timestamp()))
        attempt = get_attempt(session, event.id, event.attempt_count)
        attempt.outcome = "ABANDONED"
        attempt.finished_at = now
        attempt.error_type = "lease_expired"

        event.lease_token = None
        event.lease_until = None
        event.last_error = "Delivery lease expired before the result was recorded."
        if event.attempt_count < MAX_ATTEMPTS:
            event.status = "PENDING"
            event.next_attempt_at = now
        else:
            event.status = "FAILED"
            event.next_attempt_at = None
        return event.id


def claim_due_event(
    database_engine: Engine, event_id: UUID | None = None, *, destination: str | None = None
) -> Claim | None:
    with Session(database_engine) as session, session.begin():
        statement = select(Event).where(
            Event.status.in_(("PENDING", "RETRY_SCHEDULED")),
            Event.next_attempt_at <= func.now(),
            Event.attempt_count < MAX_ATTEMPTS,
        )
        if event_id is not None:
            statement = statement.where(Event.id == event_id)

        event = session.scalar(
            statement.order_by(Event.next_attempt_at, Event.created_at, Event.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return None

        now = session.scalar(select(func.clock_timestamp()))
        token = uuid4()
        event.status = "IN_PROGRESS"
        event.next_attempt_at = None
        event.attempt_count += 1
        event.lease_token = token
        event.lease_until = now + timedelta(seconds=LEASE_SECONDS)

        session.add(
            DeliveryAttempt(
                event_id=event.id,
                attempt_no=event.attempt_count,
                started_at=now,
                outcome="STARTED",
                destination=destination,
            )
        )
        return Claim(
            event_id=event.id,
            token=token,
            attempt_no=event.attempt_count,
            submission={
                "source": event.source,
                "event_key": event.event_key,
                "event_type": event.event_type,
                "payload": event.payload,
            },
        )


def finish_claim(
    database_engine: Engine,
    claim: Claim,
    *,
    duration_ms: int,
    http_status: int | None,
    error_type: str | None = None,
    error_message: str | None = None,
    retryable: bool = False,
    retry_after: str | None = None,
) -> bool:
    with Session(database_engine) as session, session.begin():
        event = session.scalar(
            select(Event)
            .where(
                Event.id == claim.event_id,
                Event.status == "IN_PROGRESS",
                Event.lease_token == claim.token,
                Event.attempt_count == claim.attempt_no,
            )
            .with_for_update()
        )
        if event is None:
            return False

        now = session.scalar(select(func.clock_timestamp()))
        if event.lease_until is None or now >= event.lease_until:
            return False

        attempt = get_attempt(session, event.id, claim.attempt_no)
        outcome = "DELIVERED" if error_type is None else "FAILED"
        attempt.outcome = outcome
        attempt.finished_at = now
        attempt.duration_ms = duration_ms
        attempt.http_status = http_status
        attempt.error_type = error_type

        event.status = outcome
        event.next_attempt_at = None
        event.retry_not_before = None
        event.lease_token = None
        event.lease_until = None
        event.last_error = error_message

        if error_type is not None and retryable:
            earliest = retry_not_before(retry_after, now)
            event.retry_not_before = earliest
            if earliest is not None and earliest - now > MAX_RETRY_DELAY:
                event.last_error = f"{error_message} Retry-After exceeds the 30-second automatic limit."
            elif event.attempt_count < MAX_ATTEMPTS:
                event.status = "RETRY_SCHEDULED"
                event.next_attempt_at = max(now + backoff_delay(event.attempt_count), earliest or now)
        return True
