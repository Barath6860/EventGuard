from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.models import DeliveryAttempt, Event, MetricWindow
from backend.ml.aggregation import MAX_WINDOWS_PER_TICK, aggregate_closed_windows
from backend.worker import worker


@pytest.fixture
def metric_event(database_engine):
    event_id = uuid4()
    destination = f"test-destination-{event_id}"
    with Session(database_engine) as session, session.begin():
        session.add(Event(
            id=event_id, source="milestone-11-test", event_key=str(event_id),
            event_type="payment.succeeded", payload={}, payload_hash="test-fingerprint",
            status="DELIVERED",
        ))
    try:
        yield event_id, destination
    finally:
        names = (destination, f"{destination}-other")
        with Session(database_engine) as session, session.begin():
            session.execute(delete(MetricWindow).where(MetricWindow.destination.in_(names)))
            session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id == event_id))
            session.execute(delete(Event).where(Event.id == event_id))


def record_attempt(session, event_id, destination, number, end, *, abandoned=False):
    session.add(DeliveryAttempt(
        event_id=event_id, destination=destination, attempt_no=number,
        started_at=end - timedelta(milliseconds=100), finished_at=end,
        duration_ms=None if abandoned else number * 100,
        http_status=None if abandoned else 200,
        outcome="ABANDONED" if abandoned else "DELIVERED",
        error_type="lease_expired" if abandoned else None,
    ))


def summaries(database_engine, destination):
    with Session(database_engine) as session:
        return session.scalars(
            select(MetricWindow).where(MetricWindow.destination == destination)
            .order_by(MetricWindow.window_start)
        ).all()


def test_closed_windows_group_by_destination_fill_gaps_and_refresh_late_rows(database_engine, metric_event):
    event_id, destination = metric_event
    other = f"{destination}-other"
    start = datetime(2025, 4, 1, tzinfo=UTC)
    with Session(database_engine) as session, session.begin():
        for number in range(1, 6):
            record_attempt(session, event_id, destination, number, start + timedelta(seconds=number - 1))
        record_attempt(session, event_id, destination, 6, start + timedelta(seconds=59), abandoned=True)
        record_attempt(session, event_id, other, 7, start + timedelta(seconds=40))
        record_attempt(session, event_id, destination, 8, start + timedelta(minutes=2))

    aggregate_closed_windows(database_engine, now=start + timedelta(seconds=59))
    assert summaries(database_engine, destination) == []
    aggregate_closed_windows(database_engine, now=start + timedelta(minutes=1))
    first, = summaries(database_engine, destination)
    other_window, = summaries(database_engine, other)
    assert first.window_start == start and first.window_end == start + timedelta(minutes=1)
    assert (first.attempt_count, first.abandoned_count, first.p95_latency_ms, first.retry_rate) == (5, 1, 500, 0.8)
    assert other_window.attempt_count == 1 and other_window.p95_latency_ms is None

    aggregate_closed_windows(database_engine, now=start + timedelta(minutes=3))
    _, empty, boundary = summaries(database_engine, destination)
    assert empty.attempt_count == 0 and empty.error_rate is None
    assert boundary.window_start == start + timedelta(minutes=2)
    assert boundary.attempt_count == 1 and boundary.p95_latency_ms is None

    with Session(database_engine) as session, session.begin():
        record_attempt(session, event_id, destination, 9, start + timedelta(seconds=30))
    for _ in range(2):
        aggregate_closed_windows(database_engine, now=start + timedelta(minutes=3))
    refreshed, _, _ = summaries(database_engine, destination)
    assert refreshed.id == first.id and refreshed.attempt_count == 6 and refreshed.p95_latency_ms == 900
    with Session(database_engine) as session:
        recorded = session.scalars(
            select(DeliveryAttempt.metrics_recorded).where(DeliveryAttempt.event_id == event_id)
        ).all()
        assert recorded == [True] * 9


def test_aggregation_bounds_catchup_per_tick(database_engine, metric_event):
    event_id, destination = metric_event
    start = datetime(2025, 4, 1, tzinfo=UTC)
    with Session(database_engine) as session, session.begin():
        record_attempt(session, event_id, destination, 1, start + timedelta(seconds=1))
    aggregate_closed_windows(database_engine, now=start + timedelta(minutes=1))
    processed = aggregate_closed_windows(database_engine, now=start + timedelta(hours=1))
    assert processed <= MAX_WINDOWS_PER_TICK
    windows = summaries(database_engine, destination)
    assert len(windows) == MAX_WINDOWS_PER_TICK + 1
    assert windows[-1].window_end == start + timedelta(minutes=MAX_WINDOWS_PER_TICK + 1)


def test_worker_checks_metrics_between_deliveries(monkeypatch):
    ticks = iter([0, 4, 5, 5])
    calls = []

    def run_once(*args):
        calls.append("delivery")
        if len(calls) == 4:
            raise KeyboardInterrupt
        return True

    monkeypatch.setattr(worker.QueueWakeup, "listen", lambda self: None)
    monkeypatch.setattr(worker.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(worker, "run_once", run_once)
    monkeypatch.setattr(worker, "aggregate_closed_windows", lambda engine: calls.append("metrics"))
    monkeypatch.setattr("sys.argv", ["worker", "--database", "eventguard_test", "--workers", "1"])
    monkeypatch.setattr(worker, "load_anomaly_model", lambda: None)
    assert worker.main() == 0
    assert calls == ["delivery", "delivery", "metrics", "delivery"]
