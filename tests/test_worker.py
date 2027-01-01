import asyncio
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from backend.app.models import DeliveryAttempt, Event
from backend.worker import delivery, worker
from backend.worker.queue import (
    LEASE_SECONDS,
    MAX_ATTEMPTS,
    claim_due_event,
    finish_claim,
    recover_expired_lease,
)
from receiver.schemas import OrderConfirmation


@pytest.fixture
def queued_event(database_engine):
    event_id = uuid4()
    with Session(database_engine) as session:
        session.add(
            Event(
                id=event_id,
                source="milestone-6-test",
                event_key=str(event_id),
                event_type="payment.succeeded",
                payload={"order_id": "ORD-WORKER-TEST", "amount": 2000},
                payload_hash="test-fingerprint",
            )
        )
        session.commit()
    try:
        yield event_id
    finally:
        with Session(database_engine) as session, session.begin():
            session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id == event_id))
            session.execute(delete(Event).where(Event.id == event_id))


def attempts(session, event_id):
    return session.scalars(
        select(DeliveryAttempt)
        .where(DeliveryAttempt.event_id == event_id)
        .order_by(DeliveryAttempt.attempt_no)
    ).all()


def expire_lease(engine, event_id):
    with Session(engine) as session, session.begin():
        session.execute(update(Event).where(Event.id == event_id).values(lease_until=func.now()))


def test_only_due_unlocked_events_can_be_claimed(database_engine, queued_event):
    with Session(database_engine) as session, session.begin():
        event = session.get_one(Event, queued_event)
        event.next_attempt_at = event.created_at + timedelta(days=1)

    assert claim_due_event(database_engine, queued_event) is None

    with Session(database_engine) as session, session.begin():
        event = session.get_one(Event, queued_event)
        event.next_attempt_at = event.created_at

    with Session(database_engine) as session, session.begin():
        session.execute(select(Event).where(Event.id == queued_event).with_for_update()).one()
        assert claim_due_event(database_engine, queued_event) is None

    claim = claim_due_event(database_engine, queued_event)
    assert claim is not None
    assert claim_due_event(database_engine, queued_event) is None
    with Session(database_engine) as session:
        event = session.get_one(Event, queued_event)
        attempt, = attempts(session, queued_event)
        assert event.lease_token == claim.token
        assert event.lease_until - attempt.started_at == timedelta(seconds=LEASE_SECONDS)
        assert attempt.outcome == "STARTED" and attempt.attempt_no == 1


def test_worker_finds_event_and_commits_attempt_before_http(database_engine, queued_event, monkeypatch):
    async def confirm(event, port):
        with Session(database_engine) as session:
            # NOWAIT also verifies the claim transaction does not still hold the row lock.
            row = session.scalar(select(Event).where(Event.id == queued_event).with_for_update(nowait=True))
            attempt, = attempts(session, queued_event)
            assert row.status == "IN_PROGRESS" and attempt.outcome == "STARTED"
        return OrderConfirmation(order_id=event.payload["order_id"], status="CONFIRMED")

    monkeypatch.setattr(delivery, "send_to_receiver", confirm)
    assert worker.run_once(database_engine, 8001)

    with Session(database_engine) as session:
        event = session.get_one(Event, queued_event)
        attempt, = attempts(session, queued_event)
        assert (event.status, event.lease_token, event.lease_until) == ("DELIVERED", None, None)
        assert (attempt.outcome, attempt.http_status) == ("DELIVERED", 200)
        assert attempt.finished_at >= attempt.started_at and attempt.duration_ms >= 0


def test_recovery_records_abandonment_and_rejects_stale_completion(database_engine, queued_event):
    first = claim_due_event(database_engine, queued_event)
    assert first is not None
    expire_lease(database_engine, queued_event)
    assert not finish_claim(
        database_engine, first, duration_ms=2, http_status=503,
        error_type="http_error", retryable=True, retry_after="45",
    )
    assert recover_expired_lease(database_engine) == queued_event

    second = claim_due_event(database_engine, queued_event)
    assert second.attempt_no == 2 and second.token != first.token
    assert not finish_claim(
        database_engine, first, duration_ms=2, http_status=503,
        error_type="http_error", retryable=True, retry_after="45",
    )
    assert finish_claim(database_engine, second, duration_ms=4, http_status=200)

    with Session(database_engine) as session:
        old, new = attempts(session, queued_event)
        assert old.outcome == "ABANDONED" and old.error_type == "lease_expired"
        assert old.finished_at is not None and old.http_status is None and old.duration_ms is None
        assert new.outcome == "DELIVERED" and new.duration_ms == 4


def test_expired_lease_stops_at_attempt_budget(database_engine, queued_event):
    for attempt_no in range(1, MAX_ATTEMPTS + 1):
        claim = claim_due_event(database_engine, queued_event)
        assert claim.attempt_no == attempt_no
        expire_lease(database_engine, queued_event)
        assert recover_expired_lease(database_engine) == queued_event

    assert claim_due_event(database_engine, queued_event) is None
    with Session(database_engine) as session:
        event = session.get_one(Event, queued_event)
        assert event.status == "FAILED" and event.next_attempt_at is None
        assert [attempt.outcome for attempt in attempts(session, queued_event)] == [
            "ABANDONED"
        ] * MAX_ATTEMPTS


def test_bad_request_is_recorded_without_another_send(database_engine, queued_event, monkeypatch):
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(400))
    monkeypatch.setattr(
        delivery.httpx, "AsyncClient", lambda **kwargs: async_client(transport=transport, **kwargs)
    )

    assert worker.run_once(database_engine, 8001)
    assert claim_due_event(database_engine, queued_event) is None
    with Session(database_engine) as session:
        event = session.get_one(Event, queued_event)
        attempt, = attempts(session, queued_event)
        assert event.status == "FAILED" and event.next_attempt_at is None
        assert (attempt.outcome, attempt.http_status, attempt.error_type) == ("FAILED", 400, "http_error")


def test_total_deadline_includes_streaming_response(database_engine, queued_event, monkeypatch):
    async_client = httpx.AsyncClient

    class DripStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(100):
                await asyncio.sleep(0.02)
                yield b" "

    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=DripStream()))
    monkeypatch.setattr(delivery, "HTTP_DEADLINE_SECONDS", 0.2)
    monkeypatch.setattr(
        delivery.httpx, "AsyncClient", lambda **kwargs: async_client(transport=transport, **kwargs)
    )

    assert worker.run_once(database_engine, 8001)
    with Session(database_engine) as session:
        attempt, = attempts(session, queued_event)
        assert (attempt.outcome, attempt.http_status, attempt.error_type) == ("FAILED", 200, "timeout")


def test_malformed_retry_after_falls_back_to_backoff(database_engine, queued_event, monkeypatch):
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda request: httpx.Response(503, headers={"Retry-After": "invalid"})
    )
    monkeypatch.setattr(
        delivery.httpx, "AsyncClient", lambda **kwargs: async_client(transport=transport, **kwargs)
    )

    assert worker.run_once(database_engine, 8001)
    with Session(database_engine) as session:
        row = session.get_one(Event, queued_event)
        attempt, = attempts(session, queued_event)
        assert row.status == "RETRY_SCHEDULED" and row.retry_not_before is None
        assert timedelta(seconds=1) <= row.next_attempt_at - attempt.finished_at <= timedelta(seconds=1.25)


def test_valid_wait_is_retained_when_attempt_budget_is_exhausted(database_engine, queued_event, monkeypatch):
    monkeypatch.setenv("EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD", "100")
    for number in range(1, MAX_ATTEMPTS + 1):
        claim = claim_due_event(database_engine, queued_event)
        assert claim.attempt_no == number
        if number < MAX_ATTEMPTS:
            expire_lease(database_engine, queued_event)
            assert recover_expired_lease(database_engine) == queued_event
        else:
            assert finish_claim(
                database_engine, claim, duration_ms=10, http_status=503,
                error_type="http_error", error_message="Receiver returned HTTP 503.",
                retryable=True, retry_after="20",
            )

    assert claim_due_event(database_engine, queued_event) is None
    with Session(database_engine) as session:
        row = session.get_one(Event, queued_event)
        last = attempts(session, queued_event)[-1]
        assert row.status == "FAILED" and row.next_attempt_at is None
        assert row.retry_not_before - last.finished_at == timedelta(seconds=20)



@pytest.mark.parametrize("stage", ["Delivery polling", "Metric aggregation", "Anomaly scoring"])
def test_worker_stops_with_actionable_message_for_missing_column(database_engine, monkeypatch, caplog, stage):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sqlalchemy import text

    def fail(*args):
        with database_engine.connect() as connection:
            connection.execute(text("SELECT private_probe_column"))

    class ReadyExecutor:
        def __init__(self, **kwargs):
            pass

        def submit(self, _):
            future = Future()
            future.set_result(SimpleNamespace(version="test-model"))
            return future

        def shutdown(self, **kwargs):
            pass

    ticks = iter([0, 5])
    monkeypatch.setattr(worker, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    monkeypatch.setattr(worker, "ThreadPoolExecutor", ReadyExecutor)
    monkeypatch.setattr(worker, "run_once", fail if stage == "Delivery polling" else lambda *args: False)
    monkeypatch.setattr(worker, "aggregate_closed_windows", fail if stage == "Metric aggregation" else lambda *args: None)
    monkeypatch.setattr(worker, "score_completed_windows", fail)
    monkeypatch.setattr("sys.argv", ["worker", "--database", "eventguard_test", "--workers", "1"])

    assert worker.main() == 1
    assert f"{stage} blocked by a database schema mismatch" in caplog.text
    assert "SQLSTATE 42703, database=eventguard_test" in caplog.text
    assert "Apply the EventGuard Alembic migrations" in caplog.text
    assert "private_probe_column" not in caplog.text


def test_worker_keeps_retrying_transient_database_failures(caplog):
    from psycopg.errors import ConnectionFailure
    from sqlalchemy.exc import OperationalError

    error = OperationalError(None, None, ConnectionFailure("private_connection_details"))
    assert not worker.report_database_error("Delivery polling", error, "eventguard_test")
    assert "SQLSTATE 08006" in caplog.text and "worker will continue" in caplog.text
    assert "private_connection_details" not in caplog.text
