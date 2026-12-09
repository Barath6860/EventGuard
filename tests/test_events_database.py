import hashlib
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database import TEST_DATABASE, create_database_engine
from backend.app.models import Event


@pytest.fixture
def database_engine():
    engine = create_database_engine(TEST_DATABASE)
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT current_database()")) != TEST_DATABASE:
                pytest.fail("Database integration tests require eventguard_test.")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def saved_event(database_engine):
    event_id = uuid4()
    event_key = str(uuid4())
    payload = {"amount": 2000, "currency": "INR"}
    payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    with Session(database_engine) as session:
        session.add(
            Event(
                id=event_id,
                source="milestone-3-test",
                event_key=event_key,
                event_type="payment.completed",
                payload=payload,
                payload_hash=payload_hash,
            )
        )
        session.commit()

    try:
        yield event_id, event_key, payload_hash
    finally:
        # Remove only the row this test committed.
        with Session(database_engine) as session:
            event = session.get(Event, event_id)
            if event is not None:
                session.delete(event)
                session.commit()


def test_committed_event_is_visible_to_a_new_session(database_engine, saved_event):
    event_id, event_key, payload_hash = saved_event
    with Session(database_engine) as session:
        event = session.get(Event, event_id)
        assert event is not None
        assert event.event_key == event_key
        assert event.payload == {"amount": 2000, "currency": "INR"}
        assert event.payload_hash == payload_hash
        assert event.status == "PENDING"
        assert event.created_at.utcoffset() == timedelta(0)


def test_duplicate_event_is_rejected_and_can_be_rolled_back(database_engine, saved_event):
    event_id, event_key, payload_hash = saved_event
    with Session(database_engine) as session:
        session.add(
            Event(
                source="milestone-3-test",
                event_key=event_key,
                event_type="payment.completed",
                payload={"amount": 2000, "currency": "INR"},
                payload_hash=payload_hash,
            )
        )
        with pytest.raises(IntegrityError) as error:
            session.commit()

        assert error.value.orig.diag.constraint_name == "uq_events_source_key"
        session.rollback()
        assert session.get(Event, event_id) is not None


def test_engine_rejects_unrelated_database():
    with pytest.raises(ValueError, match="Choose eventguard_dev or eventguard_test"):
        create_database_engine("postgres")
