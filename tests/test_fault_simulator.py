import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.event_payload import payload_hash
from backend.app.event_schemas import EventSubmission
from backend.app.models import DeliveryAttempt, Event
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
            session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id == event_id))
            session.execute(delete(Event).where(Event.id == event_id))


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
        ("unavailable", "FAILED", 503, "http_error", 0, False),
        ("bad_request", "FAILED", 400, "http_error", 0, False),
        ("rate_limit", "FAILED", 429, "http_error", 0, False),
        ("slow", "DELIVERED", 200, None, 1900, True),
        ("timeout", "FAILED", None, "timeout", 4700, False),
        ("post_commit_timeout", "FAILED", None, "timeout", 4700, True),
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
            assert row.status == attempt.outcome == expected_status
            assert row.attempt_count == 1 and row.next_attempt_at is None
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
