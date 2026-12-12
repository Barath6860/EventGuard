import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event as ThreadEvent
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, event as sqlalchemy_event, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.event_payload import payload_hash
from backend.app.event_schemas import EventSubmission
from backend.app.models import DeliveryAttempt, Event
from receiver import main as receiver
from receiver.models import Order, ProcessedEvent
from receiver.schemas import delivery_key


@pytest.fixture
def payment(database_engine):
    suffix = uuid4().hex
    event = EventSubmission(
        source=f"milestone-10-test-{suffix}",
        event_key="PAY-001",
        event_type="payment.succeeded",
        payload={
            "order_id": f"ORD-{suffix}",
            "amount": 2000,
            "currency": "INR",
            "status": "payment_success",
        },
    )
    try:
        yield event
    finally:
        sources = (event.source, f"{event.source}-other")
        with Session(database_engine) as session, session.begin():
            session.execute(delete(Order).where(Order.source.in_(sources)))
            session.execute(delete(ProcessedEvent).where(ProcessedEvent.source.in_(sources)))
            session.execute(delete(DeliveryAttempt).where(
                DeliveryAttempt.event_id.in_(select(Event.id).where(Event.source.in_(sources)))
            ))
            session.execute(delete(Event).where(Event.source.in_(sources)))


def post_payment(port, payment):
    return httpx.post(
        f"http://127.0.0.1:{port}/demo/receive",
        json=payment.model_dump(),
        headers={"Idempotency-Key": delivery_key(payment.source, payment.event_key)},
        timeout=12,
        trust_env=False,
    )


def receiver_records(database_engine, source):
    with Session(database_engine) as session:
        receipts = session.scalars(select(ProcessedEvent).where(ProcessedEvent.source == source)).all()
        orders = session.scalars(select(Order).where(Order.source == source)).all()
        return receipts, orders


def assert_one_confirmation(database_engine, payment, response_body):
    receipts, orders = receiver_records(database_engine, payment.source)
    receipt, = receipts
    order, = orders
    assert receipt.business_result == response_body == {
        "order_id": payment.payload["order_id"], "status": "CONFIRMED"
    }
    assert (receipt.event_key, receipt.event_type, receipt.payload_hash) == (
        payment.event_key, payment.event_type, payload_hash(payment)
    )
    assert (order.event_key, order.order_id, order.amount, order.status) == (
        payment.event_key, payment.payload["order_id"], payment.payload["amount"], "CONFIRMED"
    )


def test_sequential_duplicate_returns_saved_confirmation(database_engine, payment, live_receiver):
    with live_receiver(receiver.create_app()) as port:
        first = post_payment(port, payment)
        duplicate = post_payment(port, payment)

    assert first.status_code == duplicate.status_code == 200
    assert first.json() == duplicate.json()
    assert_one_confirmation(database_engine, payment, first.json())


@pytest.mark.parametrize("changed_fields", ["amount", "event_type"])
def test_conflicting_content_keeps_original(database_engine, payment, live_receiver, changed_fields):
    if changed_fields == "amount":
        changed = payment.model_copy(update={"payload": {**payment.payload, "amount": 2500}})
    else:
        changed = payment.model_copy(update={"event_type": "payment.refunded"})

    with live_receiver(receiver.create_app()) as port:
        first = post_payment(port, payment)
        conflict = post_payment(port, changed)
        duplicate = post_payment(port, payment)

    assert first.status_code == duplicate.status_code == 200
    assert conflict.status_code == 409 and duplicate.json() == first.json()
    assert_one_confirmation(database_engine, payment, first.json())


def assert_blocked_by(database_engine, waiting_pid, owning_pid):
    with database_engine.connect() as connection:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            blockers = connection.scalar(
                text("SELECT pg_blocking_pids(:waiting_pid)"), {"waiting_pid": waiting_pid}
            )
            if owning_pid in blockers:
                return
            time.sleep(0.02)
    pytest.fail("The duplicate did not wait on the first PostgreSQL transaction.")


def test_concurrent_duplicate_waits_for_atomic_commit(
    database_engine, payment, live_receiver, monkeypatch
):
    confirm = receiver.confirm_payment
    first_written = ThreadEvent()
    allow_commit = ThreadEvent()
    claiming_pids = Queue()

    def pause_first_confirmation(session, submission, fingerprint):
        confirmation, created = confirm(session, submission, fingerprint)
        if created:
            first_written.set()
            if not allow_commit.wait(timeout=10):
                raise RuntimeError("Test did not release the receiver transaction.")
        return confirmation, created

    def observe_claim(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO receiver.processed_events"):
            claiming_pids.put(cursor.connection.info.backend_pid)

    monkeypatch.setattr(receiver, "confirm_payment", pause_first_confirmation)
    sqlalchemy_event.listen(database_engine, "before_cursor_execute", observe_claim)
    try:
        with live_receiver(receiver.create_app()) as port, ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(post_payment, port, payment)
            try:
                assert first_written.wait(timeout=5)
                owning_pid = claiming_pids.get(timeout=5)
                duplicate = pool.submit(post_payment, port, payment)
                waiting_pid = claiming_pids.get(timeout=5)
                assert_blocked_by(database_engine, waiting_pid, owning_pid)
                # The first transaction has written both rows and its result, but neither is public.
                assert receiver_records(database_engine, payment.source) == ([], [])
            finally:
                allow_commit.set()

            first_response = first.result(timeout=12)
            duplicate_response = duplicate.result(timeout=12)
    finally:
        sqlalchemy_event.remove(database_engine, "before_cursor_execute", observe_claim)

    assert first_response.status_code == duplicate_response.status_code == 200
    assert first_response.json() == duplicate_response.json()
    assert_one_confirmation(database_engine, payment, first_response.json())


def test_late_business_failure_rolls_back_everything(
    database_engine, payment, live_receiver, monkeypatch
):
    confirm = receiver.confirm_payment

    def fail_after_writes(session, submission, fingerprint):
        confirm(session, submission, fingerprint)
        raise SQLAlchemyError("Injected failure before receiver commit.")

    with live_receiver(receiver.create_app()) as port:
        with monkeypatch.context() as patch:
            patch.setattr(receiver, "confirm_payment", fail_after_writes)
            assert post_payment(port, payment).status_code == 503
        assert receiver_records(database_engine, payment.source) == ([], [])
        recovered = post_payment(port, payment)

    assert recovered.status_code == 200
    assert_one_confirmation(database_engine, payment, recovered.json())


def test_separate_identities_process_independently_but_cannot_reuse_order(
    database_engine, payment, live_receiver
):
    other = payment.model_copy(update={
        "source": f"{payment.source}-other",
        "payload": {**payment.payload, "order_id": f"{payment.payload['order_id']}-other"},
    })
    order_conflict = payment.model_copy(update={"event_key": "PAY-002"})

    with live_receiver(receiver.create_app()) as port:
        first = post_payment(port, payment)
        second = post_payment(port, other)
        rejected = post_payment(port, order_conflict)

    assert first.status_code == second.status_code == 200
    assert first.json()["order_id"] != second.json()["order_id"]
    assert rejected.status_code == 409
    assert_one_confirmation(database_engine, payment, first.json())
    assert_one_confirmation(database_engine, other, second.json())


def run_worker_process(port, database_engine):
    # A process handles one due event, then exits. The next call starts a fresh worker.
    code = """
import sys
from time import monotonic, sleep
from sqlalchemy import event
from psycopg import sql
from backend.app.database import TEST_DATABASE, create_database_engine
from backend.worker.worker import run_once

engine = create_database_engine(TEST_DATABASE)

@event.listens_for(engine, "checkout")
def configure_test_schema(connection, _, __):
    with connection.cursor() as cursor:
        cursor.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(sys.argv[2])))
    connection.commit()

try:
    deadline = monotonic() + 12
    while monotonic() < deadline:
        if run_once(engine, int(sys.argv[1])):
            break
        sleep(0.1)
    else:
        raise RuntimeError("Test payment never became due.")
finally:
    engine.dispose()
"""
    with database_engine.connect() as connection:
        schema = connection.scalar(select(func.current_schema()))
    result = subprocess.run(
        [sys.executable, "-c", code, str(port), schema],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr


def test_post_commit_retry_survives_receiver_and_worker_restarts(database_engine, payment, live_receiver):
    event_id = uuid4()
    keys = []

    def observe_receiver(app):
        @app.middleware("http")
        async def record_delivery_key(request, call_next):
            if request.url.path == "/demo/receive":
                keys.append(request.headers["Idempotency-Key"])
            return await call_next(request)

        return app

    with Session(database_engine) as session, session.begin():
        active = session.scalar(select(Event.id).where(
            Event.status.in_(("PENDING", "RETRY_SCHEDULED", "IN_PROGRESS"))
        ).limit(1))
        assert active is None, "The test worker requires an empty queue."
        session.add(Event(id=event_id, **payment.model_dump(), payload_hash=payload_hash(payment)))

    with live_receiver(observe_receiver(receiver.create_app(enable_faults=True))) as port:
        config = httpx.post(
            f"http://127.0.0.1:{port}/demo/fault-mode",
            json={"mode": "post_commit_timeout", "source": payment.source, "event_key": payment.event_key},
            timeout=3, trust_env=False,
        )
        config.raise_for_status()
        run_worker_process(port, database_engine)
        with Session(database_engine) as session:
            assert session.get_one(Event, event_id).status == "RETRY_SCHEDULED"
        receipt, = receiver_records(database_engine, payment.source)[0]
        assert_one_confirmation(database_engine, payment, receipt.business_result)
        first_processed_at = receipt.processed_at

    with live_receiver(observe_receiver(receiver.create_app())) as restarted_port:
        run_worker_process(restarted_port, database_engine)

    assert keys == [delivery_key(payment.source, payment.event_key)] * 2
    assert_one_confirmation(database_engine, payment, receipt.business_result)
    receipt_after, = receiver_records(database_engine, payment.source)[0]
    assert receipt_after.processed_at == first_processed_at
    with Session(database_engine) as session:
        event = session.get_one(Event, event_id)
        attempts = session.scalars(select(DeliveryAttempt).where(
            DeliveryAttempt.event_id == event_id
        ).order_by(DeliveryAttempt.attempt_no)).all()
        assert event.status == "DELIVERED" and event.attempt_count == 2
        assert event.next_attempt_at is None
        assert [(a.outcome, a.http_status, a.error_type) for a in attempts] == [
            ("FAILED", None, "timeout"), ("DELIVERED", 200, None)
        ]
