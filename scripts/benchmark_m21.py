"""Local operator SSE fan-out check. Requires a fresh eventguard_test DB."""
import asyncio
import json
import secrets
import socket
import time

import httpx
import uvicorn
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app import auth, database
from backend.app.main import app
from backend.app.models import Event
from backend.app.runtime import in_cloud, in_container


async def batch(client, count, engine, event_id):
    ready = asyncio.Event()
    connected = 0
    received = []
    started = time.monotonic()

    async def viewer():
        nonlocal connected
        async with client.stream("GET", "/dashboard/stream?view=overview") as response:
            response.raise_for_status()
            assert response.headers["content-type"].startswith("text/event-stream")
            first = True
            ping = False
            async for line in response.aiter_lines():
                if not line:
                    ping = False
                if line == "event: ping":
                    ping = True
                if ping:
                    continue
                if not line.startswith("data: "):
                    continue
                totals = json.loads(line[6:])["summary"]["totals"]
                if first:
                    assert totals["PENDING"] == 1
                    first = False
                    connected += 1
                    if connected == count:
                        ready.set()
                elif totals["DELIVERED"] == 1:
                    received.append(time.monotonic())
                    return
            raise RuntimeError("Stream closed early")

    with engine.begin() as db:
        db.execute(update(Event).where(Event.id == event_id).values(status="PENDING"))
    async with asyncio.timeout(60), asyncio.TaskGroup() as group:
        for i in range(count):
            group.create_task(viewer())
            if i % 50 == 49:
                await asyncio.sleep(.1)
        await ready.wait()
        assert len(app.state.live_feeds) == 1
        # Only simulate a changed dashboard row. No payment is sent.
        with engine.begin() as db:
            db.execute(update(Event).where(Event.id == event_id).values(status="DELIVERED", next_attempt_at=None))
        changed = time.monotonic()
    for _ in range(100):
        if not app.state.live_feeds:
            break
        await asyncio.sleep(.05)
    assert not app.state.live_feeds and len(received) == count
    print(json.dumps(dict(connections=count, shared_feeds=1, updates=len(received),
                          connect_seconds=round(changed-started, 3),
                          last_update_seconds=round(max(received)-changed, 3),
                          remaining_feeds=0)), flush=True)


async def main():
    if in_cloud() or in_container():
        raise RuntimeError("Use only a disposable local test database")
    engine = database.engine = database.create_database_engine(database.TEST_DATABASE)
    with Session(engine) as session, session.begin():
        if session.scalar(select(Event.id).limit(1)):
            raise RuntimeError("Use an empty eventguard_test")
        sample = Event(source="sse-test", event_key="sample", event_type="payment.succeeded",
                       payload={}, payload_hash="0"*64)
        session.add(sample)
        session.flush()
        event_id = sample.id

    password = secrets.token_hex(16)
    salt = secrets.token_bytes(16)
    account = auth.LocalAccount("operator", salt, auth.hash_password(password, salt), secrets.token_bytes(32))
    auth.load_account = lambda: account
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    await asyncio.sleep(.02)
            async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=30,
                                         limits=httpx.Limits(max_connections=1100)) as client:
                login = await client.post("/api/auth/login", headers={"Origin": origin},
                                          json={"username": "operator", "password": password})
                login.raise_for_status()
                for count in (100, 500, 1000):
                    await batch(client, count, engine, event_id)
        finally:
            server.should_exit = True
            await task
            engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
