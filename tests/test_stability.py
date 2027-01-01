from datetime import timedelta
import asyncio
import signal
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.lab_settings import payment_for
from backend.app.limits import AdmissionLimits, MAX_BODY, bounded_body
from backend.app.live import Feed, KEEPALIVE
from backend.app.main import app
from backend.app.models import Event, WorkerHeartbeat
from backend.app.monitoring import dashboard_summary
from backend.worker import worker
from backend.worker.heartbeat import Heartbeat
from source.webhook import signed_bytes, signed_json


def test_heartbeat_expiry_recovery_and_failure_alert(database_engine):
    first = Heartbeat(uuid4(), 2)
    second = Heartbeat(first.group_id, 2)
    first.tick(database_engine)
    second.tick(database_engine)
    try:
        with Session(database_engine) as session:
            assert dashboard_summary(session).workers.active == 2
            session.execute(update(WorkerHeartbeat).where(WorkerHeartbeat.id == first.id)
                            .values(seen_at=func.now() - timedelta(seconds=21)))
            health = dashboard_summary(session).workers
            assert health.active == 1 and health.expected == 2 and "Only 1" in health.warnings[0]
            session.rollback()
            assert dashboard_summary(session).workers.active == 2
            session.add(Event(source="health", event_key=str(uuid4()), payload={}, payload_hash="0"*64,
                              event_type="payment.succeeded", status="FAILED"))
            assert any("Failed deliveries" in item for item in dashboard_summary(session).workers.warnings)
    finally:
        first.close(database_engine)
        second.close(database_engine)
    with Session(database_engine) as session:
        assert dashboard_summary(session).workers.active == 0


def test_pressure_retry_and_no_false_accept(database_engine, monkeypatch, webhook_key):
    source = str(uuid4())
    wire = signed_json(payment_for(source, 1))

    def session():
        with Session(database_engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_session, session)

    async def check():
        release = asyncio.Event()
        full = asyncio.Event()
        count = 0

        async def slow_body():
            nonlocal count
            count += 1
            if count == 16:
                full.set()
            await release.wait()
            yield wire["content"]

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            pending = [asyncio.create_task(client.post("/events", headers=wire["headers"], content=slow_body()))
                       for _ in range(16)]
            try:
                await asyncio.wait_for(full.wait(), 3)
                rejected = await client.post("/events", **wire)
                assert rejected.status_code == 503 and rejected.headers["Retry-After"] == "2"
                assert (await client.get("/health")).status_code == 200
                with database_engine.connect() as db:
                    assert db.scalar(select(Event.id).where(Event.source == source)) is None
            finally:
                release.set()
                responses = await asyncio.gather(*pending)
            responses.append(await client.post("/events", **wire))
            assert all(r.status_code == 202 for r in responses)
            assert len({r.json()["event_id"] for r in responses}) == 1

    try:
        asyncio.run(check())
    finally:
        with database_engine.begin() as db:
            db.execute(delete(Event).where(Event.source == source))


def test_oversize_rejected_before_storage(webhook_key):
    with TestClient(app) as client:
        response = client.post("/events", **signed_bytes(b"X" * (MAX_BODY + 1), key=webhook_key))
        assert response.status_code == 413


def test_chunked_size_limit():
    chunks = iter([b"x"*MAX_BODY, b"y"])
    async def receive():
        return {"type": "http.request", "more_body": True, "body": next(chunks)}
    with pytest.raises(HTTPException) as error:
        asyncio.run(bounded_body(Request({"type":"http"}, receive)))
    assert error.value.status_code == 413


@pytest.mark.parametrize("path", ["/events", "/dashboard/stream"])
def test_read_and_stream_slots_released_on_disconnect(path):
    async def disconnect(*args):
        raise asyncio.CancelledError
    gate = AdmissionLimits(disconnect, reads=1, streams=1)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(gate({"type":"http", "path":path, "method":"GET"}, None, None))


def test_keepalive_never_replaces_pending_update():
    feed = Feed()
    queue = asyncio.Queue(maxsize=1)
    feed.listeners.add(queue)
    feed.publish(b"payment delivered")
    feed.publish(KEEPALIVE)
    assert queue.get_nowait() == b"payment delivered"
    feed.publish(KEEPALIVE)
    assert queue.get_nowait() == KEEPALIVE


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM])
def test_stop_finishes_current_work(monkeypatch, stop_signal):
    calls = []
    def process(*_):
        calls.append("claimed")
        signal.getsignal(stop_signal)(stop_signal, None)
        calls.append("completed")
        return True
    monkeypatch.setattr(worker, "run_once", process)
    monkeypatch.setattr(worker.QueueWakeup, "listen", lambda self: None)
    args = SimpleNamespace(autoscale=False, database="eventguard_test", retry_http_500=False,
                           receiver_port=8001, draining=SimpleNamespace(value=0))
    original = signal.getsignal(stop_signal)
    assert worker.run_worker(args) == 0
    assert calls == ["claimed", "completed"] and args.draining.value
    assert signal.getsignal(stop_signal) == original


def test_timeout_releases_stalled_upload(monkeypatch):
    monkeypatch.setattr("backend.app.limits.UPLOAD_SECONDS", .01)

    async def stall():
        await asyncio.sleep(10)

    with pytest.raises(HTTPException) as error:
        asyncio.run(bounded_body(Request({"type": "http"}, stall)))
    assert error.value.status_code == 408


@pytest.mark.parametrize("path", ["/dashboard/stream", "/dashboard/summary"])
def test_busy_dashboard_still_accepts_webhook_requests(path):
    async def check():
        busy = asyncio.Event()
        release = asyncio.Event()

        async def handler(scope, receive, send):
            from starlette.responses import Response
            if scope["path"] == path:
                busy.set()
                await release.wait()
            await Response(status_code=204)(scope, receive, send)

        gate = AdmissionLimits(handler, reads=1, streams=1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gate), base_url="http://localhost") as client:
            request = asyncio.create_task(client.get(path))
            await asyncio.wait_for(busy.wait(), 2)
            try:
                assert (await client.get(path)).status_code == 503
                assert (await client.post("/events")).status_code == 204
            finally:
                release.set()
                assert (await request).status_code == 204
            assert (await client.get(path)).status_code == 204

    asyncio.run(check())


def test_busy_workers_still_schedule_recovery(monkeypatch):
    checks = []
    ticks = iter([10.0, 10.1, 10.99, 11.0])
    args = SimpleNamespace(autoscale=False, database="eventguard_test", retry_http_500=False,
                           receiver_port=8001, draining=SimpleNamespace(value=0))

    def process(engine, port, policy, session, check_recovery):
        checks.append(check_recovery)
        if len(checks) == 4:
            args.draining.value = 1
        return True

    monkeypatch.setattr(worker, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(worker, "run_once", process)
    monkeypatch.setattr(worker.QueueWakeup, "listen", lambda self: None)
    assert worker.run_worker(args) == 0
    assert checks == [True, False, False, True]
