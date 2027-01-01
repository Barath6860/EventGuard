from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.schema import CreateSchema, DropSchema
from sqlalchemy.orm import Session

from backend.app.models import AnomalyAlert, AnomalyScore, Base, DeliveryAttempt, Event, MetricWindow
from backend.ml.aggregation import aggregate_closed_windows
from backend.ml.scoring import score_completed_windows
from backend.worker import worker


class TestModel:
    __test__ = False
    threshold = 0.0

    def __init__(self, version):
        self.version = version

    def score(self, rows):
        return [-0.1 if error_rate >= 0.5 else 0.1 for _, error_rate, _, _, _ in rows]


@pytest.fixture
def scoring_engine(database_engine):
    # Scoring scans every eligible window for the given model version. Keep
    # these fixtures separate from prior integration experiments in the database.
    schema = "test_scoring_" + uuid4().hex
    scoped = database_engine.execution_options(schema_translate_map={None: schema})
    tables = [model.__table__ for model in (Event, DeliveryAttempt, MetricWindow, AnomalyScore, AnomalyAlert)]
    with scoped.begin() as connection:
        connection.execute(CreateSchema(schema))
        Base.metadata.create_all(connection, tables=tables)
    try:
        yield scoped
    finally:
        with database_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))


@pytest.fixture
def metric_source():
    return f"milestone-12-test-{uuid4()}"


def append_attempts(engine, source, start, count, failed):
    with Session(engine) as session, session.begin():
        for _ in range(count):
            event_id = uuid4()
            session.add(Event(
                id=event_id, source=source, event_key=str(event_id), event_type="payment.succeeded",
                payload={}, payload_hash="test", status="FAILED" if failed else "DELIVERED",
            ))
            session.flush()
            session.add(DeliveryAttempt(
                event_id=event_id, destination=source, attempt_no=1, started_at=start,
                finished_at=start + timedelta(seconds=1), duration_ms=100,
                http_status=503 if failed else 200, outcome="FAILED" if failed else "DELIVERED",
                error_type="http_error" if failed else None,
            ))


def test_refresh_updates_one_score_and_resolves_one_alert(scoring_engine, metric_source):
    start = datetime(2025, 8, 1, tzinfo=UTC)
    now = start + timedelta(minutes=1)
    model = TestModel(metric_source)
    append_attempts(scoring_engine, metric_source, start, 5, True)
    aggregate_closed_windows(scoring_engine, now=now)
    assert score_completed_windows(scoring_engine, model) == 1
    assert score_completed_windows(scoring_engine, model) == 0

    with Session(scoring_engine) as session:
        first = session.scalars(select(AnomalyScore).where(AnomalyScore.model_version == model.version)).one()
        alert = session.get_one(AnomalyAlert, first.id)
        assert first.window_revision == 1 and first.is_anomaly and alert.active
        assert first.evidence["error_rate"] == 1
        first_detected = alert.first_detected_at
        score_id = first.id

    append_attempts(scoring_engine, metric_source, start, 10, False)
    aggregate_closed_windows(scoring_engine, now=now)
    assert score_completed_windows(scoring_engine, model) == 1
    assert score_completed_windows(scoring_engine, model) == 0

    with Session(scoring_engine) as session:
        updated = session.scalars(select(AnomalyScore).where(AnomalyScore.model_version == model.version)).one()
        alert = session.get_one(AnomalyAlert, score_id)
        assert updated.id == score_id and updated.window_revision == 2
        assert updated.evidence["attempt_count"] == 15 and updated.evidence["error_rate"] == 1 / 3
        assert not updated.is_anomaly and not alert.active
        assert alert.first_detected_at == first_detected


def test_only_closed_windows_with_five_observations_get_scores(scoring_engine, metric_source):
    closed = datetime(2025, 8, 1, tzinfo=UTC)
    future = datetime(2099, 8, 1, tzinfo=UTC)
    with Session(scoring_engine) as session, session.begin():
        for name, start, count in (
            ("empty", closed, 0), ("sparse", closed, 4), ("eligible", closed, 5), ("open", future, 5)
        ):
            session.add(MetricWindow(
                destination=f"{metric_source}/{name}", window_start=start,
                window_end=start + timedelta(minutes=1), attempt_count=count, abandoned_count=0,
                error_rate=0.0 if count else None, timeout_rate=0.0 if count else None,
                p95_latency_ms=150 if count >= 5 else None, retry_rate=0.0 if count else None,
            ))
    model = TestModel(metric_source)
    assert score_completed_windows(scoring_engine, model) == 1
    assert score_completed_windows(scoring_engine, model) == 0

    with Session(scoring_engine) as session:
        score = session.scalars(select(AnomalyScore).where(AnomalyScore.model_version == model.version)).one()
        assert session.get_one(MetricWindow, score.window_id).destination.endswith("/eligible")
        assert not score.is_anomaly and session.get(AnomalyAlert, score.id) is None


@pytest.mark.parametrize("available", [True, False])
def test_worker_keeps_polling_when_scoring_is_available_or_unavailable(monkeypatch, available):
    calls = []
    ticks = iter([0, 5, 5])

    class ReadyExecutor:
        def __init__(self, **kwargs):
            pass

        def submit(self, _):
            future = Future()
            if available:
                future.set_result(TestModel("test-model"))
            else:
                future.set_exception(RuntimeError("model unavailable"))
            return future

        def shutdown(self, **kwargs):
            pass

    def run_once(*args):
        if calls:
            raise KeyboardInterrupt
        calls.append("delivery")
        return False

    monkeypatch.setattr(worker, "ThreadPoolExecutor", ReadyExecutor)
    monkeypatch.setattr(worker.QueueWakeup, "listen", lambda self: None)
    monkeypatch.setattr(worker.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(worker.time, "sleep", lambda seconds: calls.append("idle"))
    monkeypatch.setattr(worker, "run_once", run_once)
    monkeypatch.setattr(worker, "aggregate_closed_windows", lambda engine: calls.append("aggregate"))
    monkeypatch.setattr(worker, "score_completed_windows", lambda engine, model: calls.append("score"))
    monkeypatch.setattr("sys.argv", ["worker", "--database", "eventguard_test", "--workers", "1"])
    assert worker.main() == 0
    assert calls == ["delivery", "aggregate", *(["score"] if available else []), "idle"]


def test_selected_model_keeps_prior_scores_and_alerts(scoring_engine, metric_source):
    from backend.ml.anomaly_model import fit_model

    start = datetime(2025, 8, 1, tzinfo=UTC)
    with Session(scoring_engine) as session, session.begin():
        window = MetricWindow(
            destination=metric_source, window_start=start, window_end=start + timedelta(minutes=1),
            attempt_count=30, abandoned_count=0, error_rate=0.8, timeout_rate=0.5,
            p95_latency_ms=5100, retry_rate=0.5,
        )
        session.add(window)
        session.flush()
        window_id = window.id

    original = fit_model()
    selected = worker.load_anomaly_model()
    scores_for_window = select(AnomalyScore).where(AnomalyScore.window_id == window_id)
    score_completed_windows(scoring_engine, original)
    with Session(scoring_engine) as session:
        score = session.scalars(scores_for_window).one()
        original_alert = session.get_one(AnomalyAlert, score.id)
        before = (score.id, score.score, original_alert.first_detected_at, original_alert.active)

    score_completed_windows(scoring_engine, selected)
    assert score_completed_windows(scoring_engine, worker.load_anomaly_model()) == 0
    with Session(scoring_engine) as session:
        scores = {score.model_version: score for score in session.scalars(scores_for_window)}
        assert set(scores) == {original.version, selected.version}
        score = scores[original.version]
        alert = session.get_one(AnomalyAlert, score.id)
        assert (score.id, score.score, alert.first_detected_at, alert.active) == before
        assert scores[selected.version].is_anomaly
        assert session.get_one(AnomalyAlert, scores[selected.version].id).active
