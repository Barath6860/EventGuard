from uuid import uuid4

import pytest
from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from backend.app.database import TEST_DATABASE, create_database_engine
from backend.app.models import Event
from backend.worker import worker
from backend.worker.wakeup import QueueWakeup


@pytest.fixture
def listener():
    engine = create_database_engine(TEST_DATABASE, worker=True)
    listener = QueueWakeup(engine)
    try:
        listener.listen()
        assert listener.connection is not None
        yield listener
    finally:
        listener.close()
        engine.dispose()


def test_only_committed_inserts_signal_and_leave_query_pool_free(listener):
    raw = listener.connection.dbapi_connection
    key = str(uuid4())
    def insert(session):
        session.add(Event(source="wake-test", event_key=key, event_type="payment.succeeded",
                          payload={}, payload_hash="test"))
        session.flush()

    with Session(listener.engine) as session:
        try:
            insert(session)
            assert not list(raw.notifies(timeout=.03))
            session.rollback()
            assert not list(raw.notifies(timeout=.03))
            insert(session)
            session.commit()
            signals = list(raw.notifies(timeout=1, stop_after=1))
            assert [(s.channel, s.payload) for s in signals] == [("eventguard_ready", "")]
            assert listener.engine.pool.checkedout() == 0
            assert listener.engine.pool.size() == 1
        finally:
            session.rollback()
            session.execute(delete(Event).where(Event.source == "wake-test", Event.event_key == key))
            session.commit()


def test_listener_falls_back_and_reconnects(listener, monkeypatch):
    sleeps = []
    listener.connection.dbapi_connection.close()
    monkeypatch.setattr("backend.worker.wakeup.time.sleep", sleeps.append)
    listener.wait(1)
    assert listener.connection is None
    assert sleeps == [1]
    listener.retry_at = 0
    listener.listen()
    assert listener.connection is not None
    with listener.engine.begin() as conn:
        conn.execute(text("NOTIFY eventguard_ready"))
    listener.wait(1)
    assert sleeps == [1]


@pytest.mark.parametrize("number", ["0", "9"])
def test_worker_count_limits(number, monkeypatch):
    monkeypatch.setattr("sys.argv", ["worker", "--workers", number])
    with pytest.raises(SystemExit) as error:
        worker.main()
    assert error.value.code == 2


def test_idle_worker_wakes_on_new_event(listener):
    from time import monotonic

    key = str(uuid4())
    with Session(listener.engine) as session:
        try:
            session.add(Event(source="wake-test", event_key=key, event_type="payment.succeeded",
                              payload={}, payload_hash="test"))
            session.commit()
            start = monotonic()
            listener.wait(5)
            assert monotonic() - start < 2
        finally:
            session.rollback()
            session.execute(delete(Event).where(Event.source == "wake-test", Event.event_key == key))
            session.commit()
