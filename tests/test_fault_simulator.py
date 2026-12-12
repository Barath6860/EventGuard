import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.event_payload import payload_hash
from backend.app.event_schemas import EventSubmission
from backend.app.models import DeliveryAttempt, Event
from backend.worker.queue import MAX_ATTEMPTS, claim_due_event
from backend.worker.worker import run_once
from receiver.main import create_app
from receiver.models import Order, ProcessedEvent
from receiver.schemas import delivery_key


@pytest.fixture
def payment(database_engine):
    event_id = uuid4()
    event = EventSubmission(
        source=f"milestone-7-test-{event_id}",
        event_key="PAY-001",
        event_type="payment.succeeded",
        payload={
            "order_id": f"ORD-{event_id}",
            "amount": 2000,
            "currency": "INR",
            "status": "payment_success",
        },
    )
    with Session(database_engine) as session, session.begin():
        session.add(Event(id=event_id, **event.model_dump(), payload_hash=payload_hash(event)))

    try:
        yield event, event_id
    finally:
        with Session(database_engine) as session, session.begin():
            session.execute(delete(Order).where(Order.source == event.source))
            session.execute(delete(ProcessedEvent).where(ProcessedEvent.source == event.source))
            session.execute(delete(DeliveryAttempt).where(
                DeliveryAttempt.event_id.in_(select(Event.id).where(Event.source == event.source))
            ))
            session.execute(delete(Event).where(Event.source == event.source))


def configure(client, event, mode, **options):
    response = client.post(
        "/demo/fault-mode",
        json={"mode": mode, "source": event.source, "event_key": event.event_key, **options},
    )
    response.raise_for_status()
    return response.json()


def send_payment(client, event):
    return client.post(
        "/demo/receive", json=event.model_dump(),
        headers={"Idempotency-Key": delivery_key(event.source, event.event_key)},
    )


def test_controls_are_hidden_by_default_and_reject_remote_clients():
    async def check():
        disabled = httpx.ASGITransport(app=create_app(), client=("127.0.0.1", 12345))
        async with httpx.AsyncClient(transport=disabled, base_url="http://testserver") as client:
            assert "/demo/fault-mode" not in (await client.get("/openapi.json")).json()["paths"]
            assert (await client.post("/demo/fault-mode", json={"mode": "normal"})).status_code == 404

        enabled = create_app(enable_faults=True)
        remote = httpx.ASGITransport(app=enabled, client=("192.0.2.10", 12345))
        async with httpx.AsyncClient(transport=remote, base_url="http://testserver") as client:
            response = await client.post(
                "/demo/fault-mode",
                json={"mode": "unavailable", "source": "demo", "event_key": "PAY-001"},
            )
            assert response.status_code == 404
        assert enabled.state.fault.mode == "normal"

    asyncio.run(check())


@pytest.mark.parametrize(
    "mode, expected_status, http_status, error_type, min_ms, confirmed",
    [
        ("normal", "DELIVERED", 200, None, 0, True),
        ("unavailable", "RETRY_SCHEDULED", 503, "http_error", 0, False),
        ("bad_request", "FAILED", 400, "http_error", 0, False),
        ("rate_limit", "RETRY_SCHEDULED", 429, "http_error", 0, False),
        ("slow", "DELIVERED", 200, None, 1900, True),
        ("timeout", "RETRY_SCHEDULED", None, "timeout", 4700, False),
        ("post_commit_timeout", "RETRY_SCHEDULED", None, "timeout", 4700, True),
    ],
)
def test_worker_records_fault_scenario(
    database_engine, payment, live_receiver, mode, expected_status, http_status,
    error_type, min_ms, confirmed,
):
    event, event_id = payment
    with live_receiver(create_app(enable_faults=True)) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            if mode != "normal":
                configure(client, event, mode)
            assert run_once(database_engine, port)

            if mode == "post_commit_timeout":
                # Keep the mode active. A duplicate reads the already committed result immediately.
                duplicate = send_payment(client, event)
                assert duplicate.status_code == 200
                assert duplicate.json() == {"order_id": event.payload["order_id"], "status": "CONFIRMED"}

        with Session(database_engine) as session:
            row = session.get_one(Event, event_id)
            attempt = session.scalars(
                select(DeliveryAttempt).where(DeliveryAttempt.event_id == event_id)
            ).one()
            assert row.status == expected_status
            assert attempt.outcome == ("DELIVERED" if expected_status == "DELIVERED" else "FAILED")
            assert row.attempt_count == 1
            if expected_status == "RETRY_SCHEDULED":
                delay = row.next_attempt_at - attempt.finished_at
                if mode == "rate_limit":
                    assert delay == timedelta(seconds=5)
                else:
                    assert timedelta(seconds=1) <= delay <= timedelta(seconds=1.25)
            else:
                assert row.next_attempt_at is None
            assert attempt.http_status == http_status and attempt.error_type == error_type
            assert attempt.duration_ms >= min_ms and attempt.finished_at >= attempt.started_at
            assert (row.last_error is None) == (error_type is None)
            order = session.get(Order, event.payload["order_id"])
            receipt = session.get(ProcessedEvent, (event.source, event.event_key))
            assert (order is not None) == (receipt is not None) == confirmed
            if confirmed:
                assert order.status == "CONFIRMED" and order.amount == 2000
                assert receipt.business_result["order_id"] == order.order_id


@pytest.mark.parametrize(
    "mode, options, expected_status, expected_header",
    [
        ("rate_limit", {}, 429, "5"),
        ("rate_limit", {"retry_after": 45}, 429, "45"),
        ("unavailable", {"retry_after": "Fri, 01 Jan 2027 00:00:00 GMT"}, 503, "Fri, 01 Jan 2027 00:00:00 GMT"),
    ],
)
def test_receiver_emits_retry_after(payment, live_receiver, mode, options, expected_status, expected_header):
    event, _ = payment
    with live_receiver(create_app(enable_faults=True)) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            configure(client, event, mode, **options)
            response = send_payment(client, event)
            assert response.status_code == expected_status
            assert response.headers["Retry-After"] == expected_header


def test_fault_is_targeted_and_can_be_reset(payment, live_receiver):
    event, _ = payment
    with live_receiver(create_app(enable_faults=True)) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            assert client.post("/demo/fault-mode", json={"mode": "timeout"}).status_code == 422
            assert client.post(
                "/demo/fault-mode",
                json={"mode": "rate_limit", "source": event.source, "event_key": event.event_key, "retry_after": -1},
            ).status_code == 422
            other = event.model_copy(update={"event_key": "OTHER"})
            configure(client, other, "unavailable")
            original = send_payment(client, event)
            assert original.status_code == 200
            configure(client, event, "unavailable")
            assert send_payment(client, event).status_code == 503
            reset = client.post("/demo/fault-mode", json={"mode": "normal"})
            assert reset.status_code == 200 and reset.json()["mode"] == "normal"
            assert send_payment(client, event).json() == original.json()


def read_history(database_engine, event_id):
    with Session(database_engine) as session:
        event = session.get_one(Event, event_id)
        attempts = session.scalars(
            select(DeliveryAttempt)
            .where(DeliveryAttempt.event_id == event_id)
            .order_by(DeliveryAttempt.attempt_no)
        ).all()
        return event, attempts


def make_retry_due(database_engine, event_id):
    with Session(database_engine) as session, session.begin():
        event = session.get_one(Event, event_id)
        assert event.status == "RETRY_SCHEDULED"
        event.next_attempt_at = session.scalar(select(func.now()))


def test_worker_recovers_when_outage_clears(database_engine, payment, live_receiver):
    event, event_id = payment
    with live_receiver(create_app(enable_faults=True)) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            configure(client, event, "unavailable")
            assert run_once(database_engine, port)
            row, (first,) = read_history(database_engine, event_id)
            assert row.status == "RETRY_SCHEDULED"
            assert timedelta(seconds=1) <= row.next_attempt_at - first.finished_at <= timedelta(seconds=1.25)
            assert first.http_status == 503 and first.outcome == "FAILED"
            client.post("/demo/fault-mode", json={"mode": "normal"}).raise_for_status()

        make_retry_due(database_engine, event_id)
        assert run_once(database_engine, port)
        assert claim_due_event(database_engine, event_id) is None

    row, attempts = read_history(database_engine, event_id)
    assert row.status == "DELIVERED" and row.next_attempt_at is None
    assert row.last_error is None
    assert [(a.attempt_no, a.outcome, a.http_status) for a in attempts] == [
        (1, "FAILED", 503), (2, "DELIVERED", 200)
    ]


@pytest.mark.parametrize("abandon_first", [False, True])
def test_persistent_outage_respects_shared_budget(database_engine, payment, live_receiver, abandon_first, monkeypatch):
    # This legacy case checks the event budget without waiting for a real cooldown.
    monkeypatch.setenv("EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD", "100")
    event, event_id = payment
    if abandon_first:
        claim = claim_due_event(database_engine, event_id)
        assert claim is not None
        with Session(database_engine) as session, session.begin():
            session.get_one(Event, event_id).lease_until = session.scalar(select(func.now()))

    with live_receiver(create_app(enable_faults=True)) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            configure(client, event, "unavailable")

        first_send = 2 if abandon_first else 1
        for number in range(first_send, MAX_ATTEMPTS + 1):
            if number > first_send:
                make_retry_due(database_engine, event_id)
            assert run_once(database_engine, port)

        assert claim_due_event(database_engine, event_id) is None

    row, attempts = read_history(database_engine, event_id)
    assert row.status == "FAILED" and row.next_attempt_at is None
    assert row.attempt_count == MAX_ATTEMPTS
    assert [a.attempt_no for a in attempts] == list(range(1, MAX_ATTEMPTS + 1))
    assert [a.http_status for a in attempts] == ([None] if abandon_first else []) + [503] * (7 - first_send)
    if abandon_first:
        assert attempts[0].outcome == "ABANDONED"
    assert all(a.outcome == "FAILED" for a in attempts[first_send - 1:])


def test_post_commit_timeout_reuses_wire_key_and_confirms_once(database_engine, payment, live_receiver):
    event, event_id = payment
    app = create_app(enable_faults=True)
    keys = []

    @app.middleware("http")
    async def capture_key(request, call_next):
        if request.url.path == "/demo/receive":
            keys.append(request.headers["Idempotency-Key"])
        return await call_next(request)

    with live_receiver(app) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            configure(client, event, "post_commit_timeout")
        assert run_once(database_engine, port)
        row, (first,) = read_history(database_engine, event_id)
        assert row.status == "RETRY_SCHEDULED" and first.error_type == "timeout"

        make_retry_due(database_engine, event_id)
        assert run_once(database_engine, port)
        assert claim_due_event(database_engine, event_id) is None

    row, attempts = read_history(database_engine, event_id)
    assert row.status == "DELIVERED" and row.attempt_count == 2
    assert [(a.outcome, a.http_status) for a in attempts] == [("FAILED", None), ("DELIVERED", 200)]
    assert keys == [delivery_key(event.source, event.event_key)] * 2
    with Session(database_engine) as session:
        orders = session.scalars(select(Order).where(Order.source == event.source)).all()
        assert len(orders) == 1 and orders[0].order_id == event.payload["order_id"]


@pytest.mark.parametrize("seconds, scheduled", [(5, True), (30, True), (45, False)])
def test_retry_after_seconds_enforces_minimum_and_cap(
    database_engine, payment, live_receiver, seconds, scheduled
):
    event, event_id = payment
    with live_receiver(create_app(enable_faults=True)) as port:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            configure(client, event, "rate_limit", retry_after=seconds)
        assert run_once(database_engine, port)

    row, (attempt,) = read_history(database_engine, event_id)
    assert attempt.outcome == "FAILED" and attempt.http_status == 429
    assert row.retry_not_before - attempt.finished_at == timedelta(seconds=seconds)
    if scheduled:
        assert row.status == "RETRY_SCHEDULED" and row.next_attempt_at == row.retry_not_before
    else:
        assert row.status == "FAILED" and row.next_attempt_at is None
        assert "Retry-After exceeds the 30-second automatic limit." in row.last_error


def test_retry_after_date_does_not_block_other_due_event(database_engine, payment, live_receiver):
    event, event_id = payment
    other_id = uuid4()
    other = event.model_copy(update={
        "event_key": "PAY-002",
        "payload": {**event.payload, "order_id": f"ORD-{other_id}"},
    })

    with live_receiver(create_app(enable_faults=True)) as port:
        earliest = datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=25)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as client:
            configure(client, event, "unavailable", retry_after=format_datetime(earliest, usegmt=True))
        assert run_once(database_engine, port)

        with Session(database_engine) as session, session.begin():
            session.add(Event(id=other_id, **other.model_dump(), payload_hash=payload_hash(other)))
        assert run_once(database_engine, port)

    row, (first,) = read_history(database_engine, event_id)
    other_row, (second,) = read_history(database_engine, other_id)
    assert row.status == "RETRY_SCHEDULED" and row.retry_not_before == row.next_attempt_at == earliest
    assert other_row.status == "DELIVERED" and second.finished_at < row.next_attempt_at
    assert first.http_status == 503 and second.http_status == 200
