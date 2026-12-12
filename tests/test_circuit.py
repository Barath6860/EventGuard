from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.models import DeliveryAttempt, DestinationCircuit, Event
from backend.app.monitoring import event_detail, list_circuits
from backend.worker.circuit import qualifying_failure
from backend.worker.queue import claim_due_event, finish_claim, recover_expired_lease


@pytest.fixture
def circuit_events(database_engine, monkeypatch):
    monkeypatch.delenv("EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD", raising=False)
    monkeypatch.delenv("EVENTGUARD_CIRCUIT_COOLDOWN_SECONDS", raising=False)
    name = f"circuit-test-{uuid4()}"
    destinations = (name, f"{name}-other")
    ids = [uuid4() for _ in range(10)]
    with Session(database_engine) as db, db.begin():
        for idx, event_id in enumerate(ids):
            db.add(Event(id=event_id, source=name, event_key=str(idx), event_type="payment.succeeded",
                         payload={"order_id": str(event_id)}, payload_hash="circuit-test",
                         destination_id=destinations[int(idx == 9)]))
    try:
        yield database_engine, name, ids, destinations[1]
    finally:
        with Session(database_engine) as db, db.begin():
            db.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id.in_(ids)))
            db.execute(delete(Event).where(Event.id.in_(ids)))
            db.execute(delete(DestinationCircuit).where(DestinationCircuit.destination_id.in_(destinations)))


def claim(engine, destination, event_id):
    return claim_due_event(engine, event_id, destination_id=destination)


def finish(engine, delivery, status=200, error=None, retry_after=None):
    return finish_claim(engine, delivery, http_status=status, error_type=error, duration_ms=15,
                        retryable=status in (429, 502, 503, 504), retry_after=retry_after)


def circuit(engine, name):
    with Session(engine) as db:
        return db.get_one(DestinationCircuit, name)


def make_probe_due(engine, name):
    with Session(engine) as db, db.begin():
        row = db.get_one(DestinationCircuit, name, with_for_update=True)
        row.next_probe_at = db.scalar(select(func.clock_timestamp())) - timedelta(milliseconds=1)


def open_with_three(engine, name, ids):
    for event_id in ids[:3]:
        assert finish(engine, claim(engine, name, event_id), 503, "http_error")
    return circuit(engine, name)


@pytest.mark.parametrize(("kind", "status", "expected"), [
    ("http_error", 502, True), ("http_error", 503, True), ("http_error", 504, True),
    ("timeout", 200, True), ("connection_error", None, True), ("http_error", 500, False),
    ("http_error", 429, False), ("http_error", 400, False), ("http_error", 422, False),
    ("invalid_response", 200, False), ("transport_error", None, False),
])
def test_breaker_classifies_completed_outcome(kind, status, expected):
    assert qualifying_failure(kind, status) is expected


def test_open_gate_preserves_event_schedule_and_isolates_destinations(circuit_events):
    engine, name, ids, other = circuit_events
    admitted = claim(engine, name, ids[3])
    assert circuit(engine, name).state == "CLOSED"
    opened = open_with_three(engine, name, ids)
    assert opened.state == "OPEN" and opened.failure_count == 3
    assert opened.next_probe_at - opened.opened_at == timedelta(seconds=30)
    assert finish(engine, admitted)  # A stale-generation success still finalizes its own event.
    assert circuit(engine, name).generation == opened.generation
    assert claim(engine, name, ids[4]) is None
    with Session(engine) as db:
        event = event_detail(ids[4], db)
        assert event.attempt_count == 0 and event.attempts == [] and event.wait_reason == "circuit"
        first = event_detail(ids[0], db).attempts[0]
        assert first.next_attempt_at is not None and first.finished_at < first.next_attempt_at
        assert next(row for row in list_circuits(db) if row.destination_id == name).deferred_events >= 1
    assert finish(engine, claim(engine, other, ids[9]))
    assert circuit(engine, other).state == "CLOSED"


def test_concurrent_claims_one_probe_and_stale_attempt_cannot_override(circuit_events):
    engine, name, ids, _ = circuit_events
    old = claim(engine, name, ids[3])
    opened = open_with_three(engine, name, ids)
    make_probe_due(engine, name)
    barrier = Barrier(2)
    def compete(event_id):
        barrier.wait(timeout=5)
        return claim(engine, name, event_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.map(compete, ids[4:6])
    probe, = [offer for offer in (one, two) if offer]
    running = circuit(engine, name)
    assert running.state == "HALF_OPEN" and running.probe_token == probe.token
    assert running.generation > opened.generation
    assert finish(engine, old, 503, "http_error")
    assert circuit(engine, name).probe_token == probe.token
    assert finish(engine, probe)
    closed = circuit(engine, name)
    assert closed.state == "CLOSED" and closed.failure_count == 0
    assert not finish(engine, probe, 503, "http_error")
    assert circuit(engine, name).generation == closed.generation


def test_neutral_probes_can_repeat_before_success(circuit_events):
    engine, name, ids, _ = circuit_events
    assert finish(engine, claim(engine, name, ids[6]), 503, "http_error")
    assert finish(engine, claim(engine, name, ids[7]), 400, "http_error")
    assert circuit(engine, name).failure_count == 1
    assert finish(engine, claim(engine, name, ids[8]))
    assert circuit(engine, name).failure_count == 0
    open_with_three(engine, name, ids)
    for event_id, status in zip(ids[3:5], (400, 429)):
        make_probe_due(engine, name)
        assert finish(engine, claim(engine, name, event_id), status, "http_error", retry_after="20")
        neutral = circuit(engine, name)
        assert neutral.state == "HALF_OPEN" and neutral.failure_count == 3
        assert neutral.probe_token is None and neutral.next_probe_at is not None
        assert claim(engine, name, ids[5]) is None
    make_probe_due(engine, name)
    assert finish(engine, claim(engine, name, ids[5]))
    assert circuit(engine, name).state == "CLOSED"


def test_abandoned_probe_reopens_across_transactions_and_enforces_retry_after(circuit_events):
    engine, name, ids, _ = circuit_events
    assert finish(engine, claim(engine, name, ids[3]), 429, "http_error", retry_after="25")
    open_with_three(engine, name, ids)
    make_probe_due(engine, name)
    assert claim(engine, name, ids[3]) is None
    abandoned = claim(engine, name, ids[4])
    with Session(engine) as db, db.begin():
        event = db.get_one(Event, ids[4], with_for_update=True)
        event.lease_until = db.scalar(select(func.clock_timestamp()))
    assert recover_expired_lease(engine, destination_id=name) == ids[4]
    opened = circuit(engine, name)
    assert opened.state == "OPEN" and opened.probe_token is None
    assert not finish(engine, abandoned)
    assert claim(engine, name, ids[5]) is None
    with Session(engine) as db:
        attempt, = event_detail(ids[4], db).attempts
        assert attempt.outcome == "ABANDONED" and attempt.is_circuit_probe
        assert attempt.http_status is None and attempt.duration_ms is None
        assert event_detail(ids[3], db).wait_reason == "retry_after"
    make_probe_due(engine, name)
    assert finish(engine, claim(engine, name, ids[5]), 504, "http_error")
    assert circuit(engine, name).state == "OPEN"
