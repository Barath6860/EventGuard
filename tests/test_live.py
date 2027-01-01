import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, update

from backend.app import live, database
from backend.app.lab_runner import LabRun
from backend.app.lab_settings import RunOptions
from backend.app.main import app
from backend.app.models import Event


def test_private_stream_only():
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 4001)) as client:
        assert client.get("/dashboard/stream?view=overview").status_code == 401
        assert client.get("/dashboard/overview").status_code == 401
    with TestClient(app, base_url="http://localhost", client=("192.0.2.1", 4001)) as client:
        assert client.get("/dashboard/stream?view=overview").status_code == 404
        assert client.get("/dashboard/overview").status_code == 404


def test_invalid_scope_and_disabled_lab(monkeypatch):
    monkeypatch.delenv("EVENTGUARD_TESTING_LAB", raising=False)
    app.dependency_overrides[live.operator] = lambda: ("viewer", 1)
    try:
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 4001)) as client:
            for query in ("view=detail", "view=other", "view=events&limit=999", "view=run&item_id=x"):
                assert client.get("/dashboard/stream?" + query).status_code == 422
            assert client.get(f"/dashboard/stream?view=run&item_id={uuid4()}").status_code == 404
    finally:
        del app.dependency_overrides[live.operator]


def test_share_filter_isolation_and_expiry(monkeypatch):
    clock = [1]
    monkeypatch.setattr(live.auth, "session_now", lambda: clock[0])
    monkeypatch.setattr(live, "database_view", lambda view, params: params)

    async def check():
        server = SimpleNamespace(state=SimpleNamespace(live_feeds={}))
        streams = [live.subscribe(server, name, expiry, "events", {"source": source})
                   for name, expiry, source in [("a", 2, "x"), ("a", 5, "x"), ("a", 5, "y"), ("b", 5, "x")]]
        frames = await asyncio.gather(*(anext(stream) for stream in streams))
        assert frames[0] == frames[1] != frames[2]
        assert len(server.state.live_feeds) == 3
        clock[0] = 2
        with pytest.raises(StopAsyncIteration):
            await anext(streams[0])
        feed = next(iter(server.state.live_feeds.values()))
        feed.publish(b"stale")
        feed.publish(b"latest")
        assert await anext(streams[1]) == b"latest"
        for stream in streams:
            await stream.aclose()
        assert not server.state.live_feeds

    asyncio.run(check())


def test_lab_terminal_update(monkeypatch):
    monkeypatch.setenv("EVENTGUARD_TESTING_LAB", "1")
    run = LabRun(RunOptions(group="receiver", case="normal"))

    async def check():
        server = SimpleNamespace(state=SimpleNamespace(live_feeds={}, lab_run=run))
        stream = live.subscribe(server, "a", live.auth.session_now()+5, "run", {"id": run.id})
        assert json.loads((await anext(stream))[6:])["status"] == "RUNNING"
        run.status = "PASSED"
        assert json.loads((await anext(stream))[6:])["status"] == "PASSED"
        await stream.aclose()
        assert not server.state.live_feeds

    asyncio.run(check())


def test_detail_retry_and_reconnect(database_engine, monkeypatch):
    monkeypatch.setattr(database, "engine", database_engine)
    event_id = uuid4()
    with database_engine.begin() as db:
        db.execute(Event.__table__.insert().values(id=event_id, source="stream-test", event_key=str(event_id),
                   event_type="payment.succeeded", payload={"hidden": "PRIVATE"}, payload_hash="0"*64))

    async def check():
        server = SimpleNamespace(state=SimpleNamespace(live_feeds={}))
        def connect():
            return live.subscribe(server, "a", live.auth.session_now()+10, "detail", {"id": event_id})
        stream = connect()
        for status in ("PENDING", "RETRY_SCHEDULED", "DELIVERED"):
            with database_engine.begin() as db:
                db.execute(update(Event).where(Event.id == event_id).values(status=status))
            frame = await anext(stream)
            assert b"PRIVATE" not in frame
            assert json.loads(frame[6:])["status"] == status
        await stream.aclose()
        stream = connect()
        assert json.loads((await anext(stream))[6:])["status"] == "DELIVERED"
        await stream.aclose()
        assert not server.state.live_feeds

    try:
        asyncio.run(check())
    finally:
        with database_engine.begin() as db:
            db.execute(delete(Event).where(Event.id == event_id))


def test_large_broadcast_yields_and_keeps_newest_frame(monkeypatch):
    monkeypatch.setattr(live, "BROADCAST_BATCH", 2)

    async def check():
        feed = live.Feed()
        queues = [asyncio.Queue(maxsize=1) for _ in range(5)]
        feed.listeners.update(queues)
        feed.publish(b"old")
        task = asyncio.create_task(feed.broadcast(b"new"))
        await asyncio.sleep(0)
        assert not task.done()
        feed.listeners.remove(queues[0])
        newcomer = asyncio.Queue(maxsize=1)
        newcomer.put_nowait(b"initial")
        feed.listeners.add(newcomer)
        await task
        await feed.broadcast(live.KEEPALIVE)
        assert all(q.get_nowait() == b"new" for q in queues[1:])
        assert newcomer.get_nowait() == b"initial"

    asyncio.run(check())


def test_private_overview_matches_stream(database_engine, monkeypatch):
    monkeypatch.setattr(database, "engine", database_engine)
    app.dependency_overrides[live.operator] = lambda: ("viewer", live.auth.session_now() + 60)
    try:
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 4001)) as client:
            assert client.get("/dashboard/overview?destination=").status_code == 422
            result = client.get("/dashboard/overview?destination=demo")
            assert result.status_code == 200
            assert result.headers["cache-control"] == "private, no-store"
            assert result.json() == live.jsonable_encoder(live.database_view("overview", {"destination": "demo"}))
            app.dependency_overrides[live.operator] = lambda: ("viewer", 1)
            assert client.get("/dashboard/overview").status_code == 401
    finally:
        del app.dependency_overrides[live.operator]


def test_overview_shares_only_concurrent_matching_reads(monkeypatch):
    calls = []

    def read(view, params):
        calls.append((view, params["destination"]))
        return params

    monkeypatch.setattr(live, "database_view", read)

    async def check():
        server = SimpleNamespace(state=SimpleNamespace(overview_reads={}))
        keys = [("a", "x"), ("a", "x"), ("b", "x"), ("a", "y")]
        rows = await asyncio.gather(*(live.shared_overview(server, *key) for key in keys))
        assert rows[0] == rows[1] != rows[3]
        assert len(calls) == 3 and not server.state.overview_reads
        await live.shared_overview(server, "a", "x")
        assert len(calls) == 4

    asyncio.run(check())


def test_overview_cancelled_waiter_and_failed_read_cleanup(monkeypatch):
    async def check():
        server = SimpleNamespace(state=SimpleNamespace(overview_reads={}))
        started = asyncio.Event()
        release = asyncio.Event()

        async def blocked_read(*args):
            started.set()
            await release.wait()
            raise RuntimeError("database unavailable")

        monkeypatch.setattr(live.asyncio, "to_thread", blocked_read)
        first = asyncio.create_task(live.shared_overview(server, "a", "x"))
        await started.wait()
        second = asyncio.create_task(live.shared_overview(server, "a", "x"))
        await asyncio.sleep(0)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert len(server.state.overview_reads) == 1
        release.set()
        with pytest.raises(RuntimeError, match="database unavailable"):
            await second
        assert not server.state.overview_reads

    asyncio.run(check())


def test_batched_overview_filters_and_cache(monkeypatch):
    calls = []

    def load(view, params):
        calls.append((view, params))
        return live.encode_batch({"summary": {"total_events": len(calls)},
                                  "windows": [SimpleNamespace(destination=d, number=i)
                                              for i, d in enumerate(["x", "y"] * 65)]})

    monkeypatch.setattr(live, "database_view", load)

    async def check():
        state = SimpleNamespace(overview_reads={}, live_feeds={}, overview_cache={})
        server = SimpleNamespace(state=state)
        streams = [live.subscribe(server, "a", live.auth.session_now() + 60, "overview", {"destination": d})
                   for d in ("x", "y", None, "unknown")]
        frames = await asyncio.gather(*(anext(stream) for stream in streams))
        windows = [json.loads(frame[6:])["windows"] for frame in frames]
        assert [len(rows) for rows in windows] == [60, 60, 60, 0]
        assert [r["number"] for r in windows[0]] == list(range(0, 120, 2))
        assert [r["number"] for r in windows[1]] == list(range(1, 120, 2))
        assert [r["number"] for r in windows[2]] == list(range(60))
        assert len(state.live_feeds) == 1
        for stream in streams:
            await stream.aclose()
        assert not state.live_feeds
        cached = await live.snapshot(server, "a")
        assert cached["x"] == frames[0] and "unknown" not in cached
        assert len(calls) == 1
        assert await live.snapshot(server, "b") != cached
        state.overview_cache["a"] = (0, cached)
        assert await live.snapshot(server, "a") != cached
        assert len(calls) == 3

    asyncio.run(check())


def test_concurrent_logins_verify_each_cookie(monkeypatch):
    calls = []
    account = SimpleNamespace(username="local")

    def load():
        calls.append(1)
        return account

    def verify(token, now, settings):
        assert settings is account
        if token != "valid":
            raise live.auth.unauthorized()
        return account, now, now

    monkeypatch.setattr(live.auth, "load_account", load)
    monkeypatch.setattr(live.auth, "verify_session", verify)

    async def check():
        app = SimpleNamespace(state=SimpleNamespace(account_read=None))
        requests = [SimpleNamespace(app=app, cookies={live.auth.session_cookie_name(): token})
                    for token in ["valid", "bad"]]
        good, bad = await asyncio.gather(*(live.operator(r) for r in requests), return_exceptions=True)
        assert good[0] == "local" and bad.status_code == 401
        assert len(calls) == 1 and app.state.account_read is None
        await live.operator(requests[0])
        assert len(calls) == 2

    asyncio.run(check())
