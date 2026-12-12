import asyncio
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.main import app
from backend.app.models import Event
from source.webhook import signed_json


@pytest.fixture
def payment_event(database_engine):
    event = {
        "source": "milestone-4-test",
        "event_key": str(uuid4()),
        "event_type": "payment.succeeded",
        "payload": {"amount": 2000, "currency": "INR"},
    }
    try:
        yield event
    finally:
        with Session(database_engine) as session:
            session.execute(
                delete(Event).where(
                    Event.source == event["source"], Event.event_key == event["event_key"]
                )
            )
            session.commit()


@pytest.fixture
def submit_events(database_engine, webhook_key):
    def test_session():
        with Session(database_engine) as session:
            yield session

    def submit(*events, concurrent=False):
        async def send():
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                if concurrent:
                    return await asyncio.gather(
                        *(client.post("/events", **signed_json(event, key=webhook_key)) for event in events)
                    )
                return [await client.post("/events", **signed_json(event, key=webhook_key)) for event in events]

        return asyncio.run(send())

    app.dependency_overrides[get_session] = test_session
    try:
        yield submit
    finally:
        del app.dependency_overrides[get_session]


def stored_events(database_engine, event):
    with Session(database_engine) as session:
        return session.scalars(
            select(Event).where(
                Event.source == event["source"], Event.event_key == event["event_key"]
            )
        ).all()


def test_accepts_and_commits_event(database_engine, payment_event, submit_events):
    response, = submit_events(payment_event)

    assert response.status_code == 202
    event, = stored_events(database_engine, payment_event)
    assert response.json() == {"event_id": str(event.id), "status": "PENDING"}
    assert event.payload == payment_event["payload"]


@pytest.mark.parametrize(
    "invalid_fields",
    [
        {"event_type": "   "},
        {"payload": ["not", "an", "object"]},
        {"payload": {"note": "a" * (64 * 1024)}},
        {"payload": {"note": "a\x00b"}},
    ],
)
def test_rejects_invalid_input(database_engine, payment_event, submit_events, invalid_fields):
    response, = submit_events({**payment_event, **invalid_fields})

    assert response.status_code == 422
    assert stored_events(database_engine, payment_event) == []


def test_duplicate_reuses_original_id(database_engine, payment_event, submit_events):
    reordered = {**payment_event, "payload": {"currency": "INR", "amount": 2000}}
    first, duplicate = submit_events(payment_event, reordered)

    assert first.status_code == duplicate.status_code == 202
    assert first.json() == duplicate.json()
    assert len(stored_events(database_engine, payment_event)) == 1


@pytest.mark.parametrize(
    "changed_fields",
    [{"payload": {"amount": 2500, "currency": "INR"}}, {"event_type": "payment.refunded"}],
)
def test_conflicting_event_keeps_original(database_engine, payment_event, submit_events, changed_fields):
    first, conflict = submit_events(payment_event, {**payment_event, **changed_fields})

    assert first.status_code == 202
    assert conflict.status_code == 409
    event, = stored_events(database_engine, payment_event)
    assert event.payload == payment_event["payload"]
    assert event.event_type == payment_event["event_type"]


def test_concurrent_duplicates_create_one_row(database_engine, payment_event, submit_events):
    first, duplicate = submit_events(payment_event, payment_event, concurrent=True)

    assert first.status_code == duplicate.status_code == 202
    assert first.json() == duplicate.json()
    assert len(stored_events(database_engine, payment_event)) == 1


def test_commit_failure_is_not_acknowledged(database_engine, payment_event, submit_events, monkeypatch):
    def fail_commit(session):
        raise SQLAlchemyError("simulated commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail_commit)
        response, = submit_events(payment_event)

    assert response.status_code == 503
    assert stored_events(database_engine, payment_event) == []
