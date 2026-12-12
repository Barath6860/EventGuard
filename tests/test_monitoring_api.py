from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from secrets import token_bytes
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from backend.app import auth
from backend.app.database import get_session
from backend.app.main import app
from backend.app.models import AnomalyAlert, AnomalyScore, DeliveryAttempt, Event, MetricWindow
from backend.worker.delivery import DeliveryError, process_claim, receiver_url
from backend.worker.queue import claim_due_event, finish_claim, recover_expired_lease
from receiver.main import create_app
from receiver.models import Order, ProcessedEvent
from source.webhook import signed_json


ORIGIN = "http://127.0.0.1"
PASSWORD = "monitoring-test-fixture"


@pytest.fixture
def demo(database_engine, monkeypatch, webhook_key):
    source = f"phase-13b-{uuid4()}"

    def test_session():
        with Session(database_engine) as session:
            yield session

    salt = token_bytes(16)
    account = auth.LocalAccount("operator", salt, auth.hash_password(PASSWORD, salt), token_bytes(32))
    monkeypatch.setattr(auth, "load_account", lambda: account)
    app.dependency_overrides[get_session] = test_session
    try:
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as client:
            response = client.post("/api/auth/login", headers={"Origin": ORIGIN},
                                   json={"username": "operator", "password": PASSWORD})
            assert response.status_code == 200
            yield client, source
    finally:
        del app.dependency_overrides[get_session]
        with Session(database_engine) as session, session.begin():
            events = select(Event.id).where(Event.source == source)
            windows = select(MetricWindow.id).where(MetricWindow.destination == source)
            scores = select(AnomalyScore.id).where(AnomalyScore.window_id.in_(windows))
            session.execute(delete(AnomalyAlert).where(AnomalyAlert.score_id.in_(scores)))
            session.execute(delete(AnomalyScore).where(AnomalyScore.window_id.in_(windows)))
            session.execute(delete(MetricWindow).where(MetricWindow.id.in_(windows)))
            session.execute(delete(Order).where(Order.source == source))
            session.execute(delete(ProcessedEvent).where(ProcessedEvent.source == source))
            session.execute(delete(DeliveryAttempt).where(DeliveryAttempt.event_id.in_(events)))
            session.execute(delete(Event).where(Event.source == source))


def submit(client, source, key="PAY-1"):
    response = client.post("/events", **signed_json({
        "source": source, "event_key": key, "event_type": "payment.succeeded",
        "payload": {
            "order_id": f"{source}-{key}", "amount": 2000, "currency": "INR",
            "status": "payment_success", "secret_fixture": "DO-NOT-EXPOSE",
        },
    }))
    assert response.status_code == 202
    return response.json()["event_id"]


def failed_event(engine, demo, *, key="PAY-1", count=1, code=503, classification=None):
    client, source = demo
    event_id = submit(client, source, key)
    with Session(engine) as session, session.begin():
        event = session.scalar(select(Event).where(Event.source == source, Event.event_key == key))
        event.status = "FAILED"
        event.attempt_count = count
        event.next_attempt_at = None
        event.last_error = "DO-NOT-EXPOSE"
        for number in range(1, count + 1):
            session.add(DeliveryAttempt(
                event_id=event.id, attempt_no=number, started_at=event.created_at,
                finished_at=event.created_at, duration_ms=25, http_status=code,
                outcome="FAILED", error_type="http_error", retryable=classification,
            ))
    return event_id


def retry(client, event_id, count):
    return client.post(f"/events/{event_id}/retry", headers={"Origin": ORIGIN}, json={"expected_attempt_count": count})


def test_events_filter_pagination_and_full_history(database_engine, demo):
    client, source = demo
    failed = failed_event(database_engine, demo, count=3)
    pending = submit(client, source, "PAY-2")
    response = client.get("/events", params={"source": source, "limit": 1})
    assert response.status_code == 200
    first = response.json()
    second = client.get("/events", params={"source": source, "limit": 1, "offset": 1}).json()
    assert first["has_more"] and not second["has_more"]
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {failed, pending}
    assert first["items"][0]["created_at"].endswith("Z")

    filtered = client.get("/events", params={"source": source, "status": "FAILED", "event_type": "payment.succeeded"})
    assert [item["id"] for item in filtered.json()["items"]] == [failed]
    assert client.get("/events", params={"source": source, "event_type": "other"}).json()["items"] == []
    detail = client.get(f"/events/{failed}")
    assert detail.status_code == 200 and "DO-NOT-EXPOSE" not in detail.text
    assert [attempt["attempt_no"] for attempt in detail.json()["attempts"]] == [1, 2, 3]
    attempt = detail.json()["attempts"][-1]
    assert (attempt["outcome"], attempt["http_status"], attempt["duration_ms"], attempt["error_type"]) == (
        "FAILED", 503, 25, "http_error",
    )
    assert attempt["finished_at"].endswith("Z") and attempt["scheduled_at"] is None
    assert client.get(f"/events/{pending}").json()["attempts"] == []


def test_unknown_invalid_and_nonlocal_retry(demo):
    client, source = demo
    missing = uuid4()
    assert client.get(f"/events/{missing}").status_code == 404
    assert retry(client, missing, 1).status_code == 404
    assert client.get("/events/invalid-uuid").status_code == 422
    assert client.get("/events?limit=101").status_code == 422
    assert client.get("/events?status=UNKNOWN").status_code == 422
    assert client.get("/events?source=%00").status_code == 422
    event_id = submit(client, source)
    assert retry(client, event_id, "1").status_code == 422
    assert retry(client, event_id, 1).status_code == 409
    with TestClient(app, client=("192.0.2.42", 12345)) as external:
        assert retry(external, event_id, 1).status_code == 404


def test_metric_eligibility_and_versioned_alert_evidence(database_engine, demo):
    client, source = demo
    with Session(database_engine) as session, session.begin():
        now = session.scalar(select(func.now())).replace(second=0, microsecond=0)
        for count, lag in ((0, 3), (4, 2), (8, 1), (8, 0)):
            start = now - timedelta(minutes=lag)
            window = MetricWindow(
                destination=source, window_start=start, window_end=start + timedelta(minutes=1),
                attempt_count=count, abandoned_count=0, error_rate=0.125 if count == 8 else (0.0 if count else None),
                timeout_rate=0.0 if count else None, retry_rate=0.0 if count else None,
                p95_latency_ms=200 if count == 8 else None,
                revision=2 if lag == 1 else 1,
            )
            session.add(window)
            if lag != 1:
                continue
            session.flush()
            for version, revision, active, error_rate, score in (
                ("original", 1, True, 0.625, -0.24),
                ("selected", 2, False, 0.125, 0.08),
            ):
                stored = AnomalyScore(
                    window_id=window.id, model_version=version, window_revision=revision, score=score,
                    threshold=-0.018, is_anomaly=active, scored_at=now,
                    evidence={"attempt_count": 8, "error_rate": error_rate, "timeout_rate": 0,
                              "retry_rate": 0, "p95_latency_ms": 200, "abandoned_count": 0,
                              "extra": "DO-NOT-EXPOSE"},
                )
                session.add(stored)
                session.flush()
                session.add(AnomalyAlert(score_id=stored.id, active=active, first_detected_at=now, updated_at=now))

    metrics = client.get("/metrics", params={"destination": source})
    assert metrics.status_code == 200
    closed, sparse, empty = metrics.json()["items"]
    assert closed["eligible"] and closed["anomaly_score"]["model_version"] == "selected"
    assert sparse["attempt_count"] == 4 and sparse["p95_latency_ms"] is None and not sparse["eligible"]
    assert empty["attempt_count"] == 0 and empty["error_rate"] is None and empty["anomaly_score"] is None
    filtered = client.get("/metrics", params={"destination": source, "model_version": "original"}).json()
    assert filtered["items"][0]["anomaly_score"] is None

    alerts = client.get("/alerts", params={"destination": source, "active": "true", "model_version": "original"})
    assert alerts.status_code == 200 and "DO-NOT-EXPOSE" not in alerts.text
    history, = alerts.json()["items"]
    assert history["window_id"] == closed["id"] and history["window_revision"] == 1
    assert history["evidence"]["error_rate"] == 0.625 and history["score"] == -0.24
    assert history["threshold"] == -0.018 and history["active"]
    resolved, = client.get("/alerts", params={"destination": source, "active": "false"}).json()["items"]
    assert not resolved["active"] and resolved["model_version"] == "selected"
    assert resolved["first_detected_at"].endswith("Z")


@pytest.mark.parametrize("code,classification,expected", [
    (400, None, 409), (409, False, 409), (500, None, 409),
    (500, True, 202), (503, False, 409), (503, None, 202),
])
def test_manual_retry_uses_last_attempt_policy(database_engine, demo, code, classification, expected):
    client, _ = demo
    event_id = failed_event(database_engine, demo, code=code, classification=classification)
    assert retry(client, event_id, 1).status_code == expected


def test_two_manual_slots_and_retry_after_hold(database_engine, demo):
    client, source = demo
    event_id = failed_event(database_engine, demo, count=6)
    with Session(database_engine) as session, session.begin():
        session.execute(update(Event).where(Event.source == source).values(
            retry_not_before=func.now() + timedelta(minutes=2)
        ))
    assert retry(client, event_id, 6).status_code == 409
    with Session(database_engine) as session, session.begin():
        session.execute(update(Event).where(Event.source == source).values(
            retry_not_before=func.now() - timedelta(seconds=1)
        ))

    for previous in (6, 7):
        response = retry(client, event_id, previous)
        assert response.status_code == 202
        assert response.json()["attempt_count"] == previous
        assert response.json()["manual_retry_count"] == previous - 5
        assert retry(client, event_id, previous).status_code == 409
        claim = claim_due_event(database_engine, UUID(event_id))
        assert claim is not None and claim.attempt_no == previous + 1
        assert finish_claim(database_engine, claim, duration_ms=70, http_status=503,
                            error_type="http_error", retryable=True)
        assert claim_due_event(database_engine, UUID(event_id)) is None
        assert retry(client, event_id, previous).status_code == 409

    assert retry(client, event_id, 8).status_code == 409
    attempts = client.get(f"/events/{event_id}").json()["attempts"]
    assert [attempt["is_manual"] for attempt in attempts] == [False] * 6 + [True, True]
    assert all(attempt["scheduled_at"] and not attempt["next_attempt_at"] for attempt in attempts[-2:])


def test_concurrent_requests_reserve_one_slot(database_engine, demo):
    client, _ = demo
    event_id = failed_event(database_engine, demo)
    barrier = Barrier(2)

    def request_retry():
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345), cookies=client.cookies) as contender:
            barrier.wait(timeout=5)
            return retry(contender, event_id, 1).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = [executor.submit(request_retry) for _ in range(2)]
        assert sorted(result.result(timeout=15) for result in outcomes) == [202, 409]
    detail = client.get(f"/events/{event_id}").json()
    assert detail["manual_retry_count"] == detail["attempt_count"] == 1
    assert detail["status"] == "RETRY_SCHEDULED" and len(detail["attempts"]) == 1


def test_expired_manual_lease_consumes_slot_without_auto_retry(database_engine, demo):
    client, source = demo
    event_id = failed_event(database_engine, demo)
    assert retry(client, event_id, 1).status_code == 202
    assert claim_due_event(database_engine, UUID(event_id)) is not None
    with Session(database_engine) as session, session.begin():
        session.execute(update(Event).where(Event.source == source).values(lease_until=func.now()))
    assert recover_expired_lease(database_engine) == UUID(event_id)
    assert claim_due_event(database_engine, UUID(event_id)) is None
    detail = client.get(f"/events/{event_id}").json()
    assert detail["status"] == "FAILED" and detail["attempts"][-1]["outcome"] == "ABANDONED"
    assert retry(client, event_id, 2).status_code == 202


def test_post_commit_timeout_then_manual_retry_is_idempotent(database_engine, demo, live_receiver):
    client, source = demo
    event_id = failed_event(database_engine, demo, count=5)
    with Session(database_engine) as session, session.begin():
        session.execute(update(Event).where(Event.source == source).values(
            status="RETRY_SCHEDULED", next_attempt_at=func.now(),
        ))

    with live_receiver(create_app(enable_faults=True)) as port:
        control = httpx.post(
            f"http://127.0.0.1:{port}/demo/fault-mode",
            json={"mode": "post_commit_timeout", "source": source, "event_key": "PAY-1"},
            timeout=5, trust_env=False,
        )
        assert control.status_code == 200
        claim = claim_due_event(database_engine, UUID(event_id), destination=receiver_url(port))
        with pytest.raises(DeliveryError) as failure:
            process_claim(claim, database_engine, port)
        assert failure.value.error_type == "timeout"
        assert retry(client, event_id, 6).status_code == 202
        manual = claim_due_event(database_engine, UUID(event_id), destination=receiver_url(port))
        assert manual.submission == claim.submission
        assert process_claim(manual, database_engine, port).status == "CONFIRMED"

    detail = client.get(f"/events/{event_id}").json()
    assert detail["status"] == "DELIVERED" and detail["attempt_count"] == 7
    assert detail["attempts"][-2]["error_type"] == "timeout"
    assert detail["attempts"][-1]["is_manual"] and detail["attempts"][-1]["http_status"] == 200
    assert retry(client, event_id, 7).status_code == 409
    with Session(database_engine) as session:
        assert len(session.scalars(select(Order).where(Order.source == source)).all()) == 1
        assert len(session.scalars(select(ProcessedEvent).where(ProcessedEvent.source == source)).all()) == 1


def test_monitoring_requires_session_and_intake_remains_independent(demo):
    dashboard, source = demo
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12345)) as machine:
        event_id = submit(machine, source)
        for path in ("/events", f"/events/{event_id}", "/metrics", "/alerts", "/dashboard/summary"):
            assert machine.get(path).status_code == 401
        assert retry(machine, event_id, 1).status_code == 401
    assert dashboard.get(f"/events/{event_id}").status_code == 200
    assert dashboard.post(f"/events/{event_id}/retry", headers={"Origin": "http://other.test"},
                          json={"expected_attempt_count": 1}).status_code == 403
    summary = dashboard.get("/dashboard/summary").json()
    assert summary["totals"]["PENDING"] >= 1
    assert summary["total_events"] == sum(summary["totals"].values())
    assert summary["active_alerts"] >= 0
