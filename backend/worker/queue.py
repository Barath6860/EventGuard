from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import Engine, and_, func, or_, select
from sqlalchemy.orm import Session

from backend.app.models import DEFAULT_DESTINATION, DeliveryAttempt, Event
from backend.worker.circuit import circuit_policy, lock_circuit, permits_claim, record_outcome, reserve_probe
from backend.worker.retry_policy import MAX_RETRY_DELAY, backoff_delay, retry_not_before


LEASE_SECONDS = 30
MAX_ATTEMPTS = 6
MAX_MANUAL_ATTEMPTS = 2


@dataclass(frozen=True)
class Claim:
    event_id: UUID
    token: UUID
    attempt_no: int
    submission: dict
    destination_id: str = DEFAULT_DESTINATION


def get_attempt(session: Session, event_id: UUID, attempt_no: int) -> DeliveryAttempt:
    return session.scalars(
        select(DeliveryAttempt).where(
            DeliveryAttempt.event_id == event_id, DeliveryAttempt.attempt_no == attempt_no
        )
    ).one()


def recover_expired_lease(
    database_engine: Engine, *, destination_id: str = DEFAULT_DESTINATION
) -> UUID | None:
    with Session(database_engine) as session, session.begin():
        circuit = lock_circuit(session, destination_id)
        event = session.scalar(
            select(Event)
            .where(Event.destination_id == destination_id, Event.status == "IN_PROGRESS", Event.lease_until <= func.now())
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
        attempt.retryable = True
        record_outcome(circuit, attempt.circuit_generation, event.lease_token, now,
                       "lease_expired", None, circuit_policy())

        event.lease_token = None
        event.lease_until = None
        event.last_error = "Delivery lease expired before the result was recorded."
        if not attempt.is_manual and event.attempt_count < MAX_ATTEMPTS:
            event.status = "PENDING"
            event.next_attempt_at = now
        else:
            event.status = "FAILED"
            event.next_attempt_at = None
        attempt.next_attempt_at = event.next_attempt_at
        return event.id


def eligible_events(now):
    return (
        Event.status.in_(("PENDING", "RETRY_SCHEDULED")),
        Event.next_attempt_at <= now,
        or_(Event.retry_not_before.is_(None), Event.retry_not_before <= now),
        or_(
            and_(Event.manual_retry_count == 0, Event.attempt_count < MAX_ATTEMPTS),
            and_(
                Event.status == "RETRY_SCHEDULED",
                Event.manual_retry_count.between(1, MAX_MANUAL_ATTEMPTS),
                Event.attempt_count < MAX_ATTEMPTS + MAX_MANUAL_ATTEMPTS,
            ),
        ),
    )


def claim_due_event(
    database_engine: Engine, event_id: UUID | None = None, *, destination: str | None = None,
    destination_id: str = DEFAULT_DESTINATION,
) -> Claim | None:
    with Session(database_engine) as session, session.begin():
        circuit = lock_circuit(session, destination_id)
        # The next statement starts after we hold the circuit lock. PostgreSQL
        # can use its stable start time for the due index without an extra trip.
        if circuit.state == "CLOSED":
            now = func.statement_timestamp()
        else:
            now = session.scalar(select(func.clock_timestamp()))
            if not permits_claim(circuit, now):
                return None
        statement = select(Event).where(Event.destination_id == destination_id, *eligible_events(now))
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
        scheduled_at = event.next_attempt_at
        event.next_attempt_at = None
        event.attempt_count += 1
        event.lease_token = token
        event.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        is_probe = circuit.state != "CLOSED"
        if is_probe:
            reserve_probe(circuit, token, event.lease_until, now)

        session.add(
            DeliveryAttempt(
                event_id=event.id,
                attempt_no=event.attempt_count,
                started_at=now,
                scheduled_at=scheduled_at,
                outcome="STARTED",
                is_manual=event.manual_retry_count > 0,
                destination=destination,
                circuit_generation=circuit.generation,
                is_circuit_probe=is_probe,
            )
        )
        return Claim(
            event_id=event.id,
            token=token,
            attempt_no=event.attempt_count,
            destination_id=destination_id,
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
        circuit = lock_circuit(session, claim.destination_id)
        # Fetch the matching attempt in the same round trip. The event
        # lock still protects the token check and both writes.
        row = session.execute(
            select(Event, DeliveryAttempt)
            .join(DeliveryAttempt, and_(
                DeliveryAttempt.event_id == Event.id,
                DeliveryAttempt.attempt_no == Event.attempt_count,
            ))
            .where(
                Event.id == claim.event_id,
                Event.destination_id == claim.destination_id,
                Event.status == "IN_PROGRESS",
                Event.lease_token == claim.token,
                Event.attempt_count == claim.attempt_no,
            )
            .with_for_update(of=Event)
        ).one_or_none()
        if row is None:
            return False
        event, attempt = row

        now = session.scalar(select(func.clock_timestamp()))
        if event.lease_until is None or now >= event.lease_until:
            return False

        outcome = "DELIVERED" if error_type is None else "FAILED"
        attempt.outcome = outcome
        attempt.finished_at = now
        attempt.duration_ms = duration_ms
        attempt.http_status = http_status
        attempt.error_type = error_type
        attempt.retryable = retryable
        record_outcome(circuit, attempt.circuit_generation, claim.token, now,
                       error_type, http_status, circuit_policy())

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
            elif not attempt.is_manual and event.attempt_count < MAX_ATTEMPTS:
                event.status = "RETRY_SCHEDULED"
                event.next_attempt_at = max(now + backoff_delay(event.attempt_count), earliest or now)
        attempt.next_attempt_at = event.next_attempt_at
        attempt.retry_not_before = event.retry_not_before
        return True
