"""Local only. Use a fresh, migrated eventguard_test per scenario. Start no other workers."""

import argparse
import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path

import httpx
import psycopg
import uvicorn

from backend.app import database
from backend.app.runtime import in_cloud, in_container
from source.webhook import signed_json

clock = time.monotonic


def report(**data):
    print(json.dumps(data, default=float), flush=True)


async def measure_lag(role):
    """Record scheduling delay separately in the API and load generator."""
    maximum = 0.0
    start = clock()
    try:
        while True:
            before = clock()
            await asyncio.sleep(0.25)
            maximum = max(maximum, clock() - before - 0.25)
            if clock() - start >= 30:
                report(process=role, peak_delay_s=round(maximum, 3))
                start = clock()
                maximum = 0.0
    finally:
        report(process=role, peak_delay_s=round(maximum, 3))


def serve(port):
    database.engine = database.create_database_engine(database.TEST_DATABASE)
    if port == 8001:
        from receiver.main import create_app
    else:
        from backend.app.local_web import create_app
    app = create_app()
    if port != 8001:
        original = app

        async def monitored(scope, receive, send):
            if scope["type"] != "lifespan":
                return await original(scope, receive, send)
            async with asyncio.TaskGroup() as group:
                monitor = group.create_task(measure_lag("web"))
                try:
                    await original(scope, receive, send)
                finally:
                    monitor.cancel()

        app = monitored
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        proxy_headers=False,
        timeout_keep_alive=20 if port != 8001 else 5,
        ws="none",
        log_level="error",
        timeout_graceful_shutdown=8,
    )


def stop(child):
    if child.poll() is None:
        child.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGTERM)
        try:
            child.wait(25)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def start(stack, *args):
    child = subprocess.Popen(
        [sys.executable, "-m", *args],
        stdout=sys.stderr,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    stack.callback(stop, child)
    return child


async def send(client, count):
    latencies = []

    async def producer(offset):
        for i in range(offset, count, 8):
            data = {
                "source": "m23",
                "event_key": str(i),
                "event_type": "payment.succeeded",
                "payload": {
                    "order_id": f"ORD-{i}",
                    "amount": 2000,
                    "currency": "INR",
                    "status": "payment_success",
                },
            }
            body = signed_json(data)
            t = clock()
            response = await client.post("/api/events", **body)
            if response.status_code != 202:
                raise RuntimeError(f"Webhook {i}: HTTP {response.status_code}")
            latencies.append(clock() - t)
            if len(latencies) in (1, 100, 500, 1000) or len(latencies) % 2500 == 0:
                report(accepted=len(latencies))

    async with asyncio.TaskGroup() as group:
        for i in range(8):
            group.create_task(producer(i))
    return sorted(latencies)[(95 * count - 1) // 100] * 1000


async def trial(port, login, viewers, count, db):
    origin = f"http://127.0.0.1:{port}"
    times = []
    ready = 0
    gaps = [0.0] * viewers
    initial = []
    gate = asyncio.Semaphore(100)
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=60) as client:
        response = await client.post("/api/auth/login", json=login, headers={"Origin": origin})
        response.raise_for_status()
        cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())

        async def viewer(index):
            # Uvicorn HTTP/1.1 chunked SSE. Keep every connection open through the final snapshot.
            nonlocal ready
            async with gate:
                opened = clock()
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                try:
                    writer.write(
                        (
                            f"GET /api/dashboard/stream?view=overview HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                            f"Cookie: {cookie}\r\n\r\n"
                        ).encode()
                    )
                    await writer.drain()
                    head = await reader.readuntil(b"\r\n\r\n")
                    if not head.startswith(b"HTTP/1.1 200 ") or b"text/event-stream" not in head:
                        raise RuntimeError(head.splitlines()[0])
                    first = await snapshot(reader)
                    if first["total_events"] != 0:
                        raise RuntimeError("Unexpected initial count")
                    last = clock()
                    initial.append(last - opened)
                    ready += 1
                    if ready % 2500 == 0:
                        report(connected=ready)
                except BaseException:
                    writer.close()
                    raise
            try:
                while True:
                    summary = await next_message(reader)
                    now = clock()
                    gaps[index] = max(gaps[index], now - last)
                    last = now
                    if summary is None:
                        continue
                    if summary["totals"]["DELIVERED"] == count:
                        times.append(clock())
                        return
            finally:
                writer.close()

        started = clock()
        async with asyncio.timeout(3300), asyncio.TaskGroup() as group:
            monitor = group.create_task(measure_lag("generator"))
            viewer_tasks = [group.create_task(viewer(index)) for index in range(viewers)]
            while ready < viewers:
                await asyncio.sleep(0.05)
            t = clock()
            report(
                viewers=ready,
                connect_s=round(t - started, 3),
                first_over_4s=sum(x > 4 for x in initial),
                slowest_first_s=round(max(initial), 3),
            )
            p95 = await send(client, count)
            intake = clock() - t
            report(accepted=count, intake_s=round(intake, 3), p95_response_ms=round(p95, 2))
            previous = -1
            while True:
                delivered = db.execute("SELECT count(*) FROM events WHERE status='DELIVERED'").fetchone()[0]
                if delivered == count:
                    elapsed = clock() - t
                    break
                if delivered // 1000 != previous:
                    previous = delivered // 1000
                    report(delivered=delivered, seconds=round(clock() - t, 2))
                await asyncio.sleep(0.25)
            await asyncio.gather(*viewer_tasks)
            monitor.cancel()
        result = db.execute("""
            SELECT count(*), count(DISTINCT o.order_id), count(DISTINCT p.event_key), sum(e.attempt_count),
                   (SELECT count(*) FROM receiver.orders), (SELECT count(*) FROM receiver.processed_events)
              FROM events e LEFT JOIN receiver.processed_events p USING(source,event_key)
              LEFT JOIN receiver.orders o ON o.source=e.source AND o.event_key=e.event_key
                AND o.order_id='ORD-'||e.event_key
            WHERE e.status='DELIVERED' AND e.source='m23'
        """).fetchone()
        report(
            delivered=delivered,
            orders=result[1],
            receipts=result[2],
            attempts=result[3],
            total_orders=result[4],
            total_receipts=result[5],
            elapsed_s=round(elapsed, 3),
            deliveries_per_s=round(count / elapsed, 2),
            final_updates=len(times),
            gap_over_20s=sum(x > 20 for x in gaps),
            max_gap_s=round(max(gaps), 3),
            last_viewer_s=round(max(times) - t, 3),
        )
        if any(result[i] != count for i in (0, 1, 2, 4, 5)) or len(times) != viewers:
            raise RuntimeError("Reconciliation failed")


@lru_cache(maxsize=16)
def parse_frame(payload):
    # Every viewer reads its own data. Decode identical broadcasts once in the load generator.
    return json.loads(payload).get("summary")


async def next_message(reader):
    # Each Uvicorn chunk contains one complete SSE message from EventGuard.
    async with asyncio.timeout(30):
        length = await reader.readline()
        if not length or int(length, 16) == 0:
            raise RuntimeError("Stream disconnected")
        frame = await reader.readexactly(int(length, 16))
        if await reader.readexactly(2) != b"\r\n":
            raise RuntimeError("Broken HTTP chunk")
    if frame.startswith(b"event: ping\n"):
        return None
    if not frame.startswith(b"data: "):
        raise RuntimeError("Unexpected SSE frame")
    summary = parse_frame(frame[6:])
    if summary is None:
        raise RuntimeError("Expected dashboard summary")
    return summary


async def snapshot(reader):
    while True:
        summary = await next_message(reader)
        if summary is not None:
            return summary


def main(viewers, count, scenario=trial):
    if os.name == "posix":
        import resource

        if 0 < resource.getrlimit(resource.RLIMIT_NOFILE)[0] < viewers + 100:
            raise RuntimeError("Insufficient file descriptors for viewer count")
    with ExitStack() as stack:
        db = stack.enter_context(
            psycopg.connect(
                host="127.0.0.1", port=5432, user="postgres", dbname="eventguard_test", autocommit=True
            )
        )
        if any(
            db.execute(
                "SELECT EXISTS(SELECT FROM events), EXISTS(SELECT FROM receiver.orders), "
                "EXISTS(SELECT FROM receiver.processed_events), EXISTS(SELECT FROM worker_heartbeats)"
            ).fetchone()
        ):
            raise RuntimeError("Use a fresh test DB")
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        subprocess.run(
            [sys.executable, "-m", "scripts.setup_docker", "--directory", str(directory), "--generate"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        os.environ.update(
            EVENTGUARD_WEBHOOK_KEY_FILE=str(directory / "webhook-signing-key"),
            EVENTGUARD_AUTH_CONFIG=str(directory / "local-auth.json"),
            EVENTGUARD_AUTOSCALE="0",
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        children = [start(stack, "scripts.benchmark_m23", "--serve", str(n)) for n in (8001, port)]
        for child, n in zip(children, (8001, port)):
            for _ in range(600):
                if child.poll() is not None:
                    raise RuntimeError("Server startup failed")
                try:
                    with socket.create_connection(("127.0.0.1", n), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Server timed out")
        worker = start(stack, "backend.worker.worker", "--database", "eventguard_test", "--workers", "4")
        for _ in range(120):
            if (
                db.execute(
                    "SELECT count(*) FROM worker_heartbeats WHERE seen_at > now()-interval '20 seconds'"
                ).fetchone()[0]
                == 4
            ):
                break
            if worker.poll() is not None:
                raise RuntimeError("Worker failed")
            time.sleep(0.5)
        else:
            raise RuntimeError("Missing workers")
        login = json.loads((directory / "local-login.json").read_text())
        try:
            asyncio.run(scenario(port, login, viewers, count, db))
        except Exception as exc:
            stop(worker)
            stored, delivered, orders, receipts = db.execute(
                "SELECT count(*), count(*) FILTER (WHERE status='DELIVERED'), "
                "(SELECT count(*) FROM receiver.orders), (SELECT count(*) FROM receiver.processed_events) FROM events"
            ).fetchone()
            report(
                partial=True,
                error=type(exc).__name__,
                stored=stored,
                delivered=delivered,
                orders=orders,
                receipts=receipts,
            )
            raise


if __name__ == "__main__":
    if in_cloud() or in_container():
        raise RuntimeError("Native disposable local test only")
    parser = argparse.ArgumentParser()
    parser.add_argument("--viewers", type=int, choices=(1, 100, 1000, 15000), default=1)
    parser.add_argument("--count", type=int, choices=(1, 100, 1000, 15000), default=1)
    parser.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.serve:
        serve(args.serve)
    else:
        main(args.viewers, args.count)
