import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.event_schemas import EventSubmission
from backend.app.models import DeliveryAttempt, Event
from backend.worker import delivery
from receiver.main import app
from receiver.models import Order, ProcessedEvent
from receiver.schemas import delivery_key


@pytest.fixture
def receiver_port(live_receiver):
    with live_receiver(app) as port:
        yield port


@pytest.fixture
def payment(database_engine):
    suffix = uuid4().hex
    event = EventSubmission(
        source=f"milestone-5-test-{suffix}",
        event_key="PAY-001",
        event_type="payment.succeeded",
        payload={
            "order_id": f"ORD-{suffix}",
            "amount": 2000,
            "currency": "INR",
            "status": "payment_success",
        },
    )
    event_id = uuid4()
    with Session(database_engine) as session:
        session.add(Event(id=event_id, **event.model_dump(), payload_hash="unused-test-hash"))
        session.commit()

    try:
        yield event, event_id
    finally:
        with Session(database_engine) as session:
            session.execute(delete(Order).where(Order.source == event.source))
            session.execute(delete(ProcessedEvent).where(ProcessedEvent.source == event.source))
            session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id == event_id))
            session.execute(delete(Event).where(Event.id == event_id))
            session.commit()


def post_payment(port, event):
    return httpx.post(
        f"http://127.0.0.1:{port}/demo/receive",
        json=event.model_dump(),
        headers={"Idempotency-Key": delivery_key(event.source, event.event_key)},
        timeout=3,
        trust_env=False,
    )


def test_delivery_updates_status_and_resend_preserves_one_order(
    database_engine, receiver_port, payment
):
    event, event_id = payment
    first = delivery.deliver_event(event_id, database_engine, receiver_port)
    with Session(database_engine) as session:
        assert session.get_one(Event, event_id).status == "DELIVERED"

    repeated = delivery.deliver_event(event_id, database_engine, receiver_port)
    assert first == repeated
    with Session(database_engine) as session:
        receipt = session.get_one(ProcessedEvent, (event.source, event.event_key))
        order = session.get_one(Order, first.order_id)
        assert receipt.business_result == first.model_dump()
        assert order.amount == 2000 and order.status == "CONFIRMED"
        assert session.scalar(
            select(func.count()).select_from(Order).where(Order.source == event.source)
        ) == 1


def test_receiver_rejects_conflicting_content(database_engine, receiver_port, payment):
    event, _ = payment
    assert post_payment(receiver_port, event).status_code == 200
    changed = event.model_copy(update={"payload": {**event.payload, "amount": 2500}})
    assert post_payment(receiver_port, changed).status_code == 409

    with Session(database_engine) as session:
        assert session.get_one(Order, event.payload["order_id"]).amount == 2000


def test_order_conflict_rolls_back_new_processed_key(database_engine, receiver_port, payment):
    event, _ = payment
    assert post_payment(receiver_port, event).status_code == 200

    different_key = event.model_copy(update={"event_key": "PAY-002"})
    assert post_payment(receiver_port, different_key).status_code == 409

    with Session(database_engine) as session:
        assert session.get(ProcessedEvent, (event.source, "PAY-002")) is None
        assert session.get_one(Order, event.payload["order_id"]).event_key == event.event_key


def test_delivery_deadline_records_failure(database_engine, payment, monkeypatch):
    _, event_id = payment
    async_client = httpx.AsyncClient

    async def slow_receiver(request):
        await asyncio.sleep(1)
        return httpx.Response(200)

    transport = httpx.MockTransport(slow_receiver)
    monkeypatch.setattr(delivery, "HTTP_DEADLINE_SECONDS", 0.01)
    monkeypatch.setattr(
        delivery.httpx, "AsyncClient", lambda **kwargs: async_client(transport=transport, **kwargs)
    )

    with pytest.raises(delivery.DeliveryError, match="Delivery timed out"):
        delivery.deliver_event(event_id, database_engine, 8001)

    with Session(database_engine) as session:
        assert session.get_one(Event, event_id).status == "RETRY_SCHEDULED"


def test_wrong_confirmation_records_failure(database_engine, payment, monkeypatch):
    _, event_id = payment
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"order_id": "wrong-order", "status": "CONFIRMED"})
    )
    monkeypatch.setattr(
        delivery.httpx, "AsyncClient", lambda **kwargs: async_client(transport=transport, **kwargs)
    )

    with pytest.raises(delivery.DeliveryError, match="confirmed a different order"):
        delivery.deliver_event(event_id, database_engine, 8001)

    with Session(database_engine) as session:
        assert session.get_one(Event, event_id).status == "FAILED"



def test_pooled_delivery_reuses_socket_and_cleans_up_after_timeout(payment, live_receiver, monkeypatch):
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    event, _ = payment
    app = FastAPI()
    peer_ports = []

    @app.post("/demo/receive")
    async def receive(request: Request):
        peer_ports.append(request.client.port)
        body = await request.json()
        assert "cookie" not in request.headers
        assert request.headers["Idempotency-Key"] == delivery_key(body["source"], body["event_key"])
        if body["event_key"] == "timeout":
            await asyncio.sleep(0.4)
        response = JSONResponse({"order_id": body["payload"]["order_id"], "status": "CONFIRMED"})
        response.set_cookie("receiver_session", "must-not-be-forwarded")
        return response

    session = delivery.DeliverySession()
    with live_receiver(app) as port:
        try:
            assert session.send(event, port) == session.send(event, port)
            assert peer_ports[0] == peer_ports[1]
            loop = session.runner.get_loop()
            client = session.client
            monkeypatch.setattr(delivery, "HTTP_DEADLINE_SECONDS", 0.08)
            with pytest.raises(delivery.DeliveryError, match="timed out") as failure:
                session.send(event.model_copy(update={"event_key": "timeout"}), port)
            assert failure.value.error_type == "timeout"
            monkeypatch.setattr(delivery, "HTTP_DEADLINE_SECONDS", 10)
            assert session.send(event, port).status == "CONFIRMED"
            assert peer_ports[2] != peer_ports[3]
        finally:
            session.close()
    assert client.is_closed and loop.is_closed()
