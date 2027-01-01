"""Run against a dedicated, empty local eventguard_test only. Leaves evidence in place."""
import argparse
import asyncio
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.database import TEST_DATABASE, create_database_engine, get_session
from backend.app.events import router
from backend.app.runtime import in_cloud, in_container
from receiver.main import create_app
from source.webhook import signed_json


async def send(port, count):
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        async def producer(offset):
            for i in range(offset, count, 1 if count == 5 else 8):
                if count == 5 and i:
                    await asyncio.sleep(1.25)
                data = dict(source="m20", event_key=str(i), event_type="payment.succeeded",
                            payload=dict(order_id=f"ORD-{i}", amount=2000, currency="INR", status="payment_success"))
                response = await client.post(f"http://127.0.0.1:{port}/events", **signed_json(data))
                if response.status_code != 202:
                    raise RuntimeError(response.status_code)
        await asyncio.gather(*(producer(i) for i in range(1 if count == 5 else 8)))


def benchmark(count, workers, autoscale=False, observe_idle=False, legacy=False):
    if in_container() or in_cloud():
        raise RuntimeError("Local test database only")
    db = create_database_engine(TEST_DATABASE)
    with db.connect() as conn:
        if conn.scalar(text("SELECT EXISTS(SELECT FROM events) OR EXISTS(SELECT FROM receiver.orders) "
                            "OR EXISTS(SELECT FROM receiver.processed_events)")):
            raise RuntimeError("Use a fresh, empty eventguard_test without other workers")
    def session():
        with Session(db) as current:
            yield current
    app = create_app()
    app.include_router(router)
    app.dependency_overrides[get_session] = session
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        key = Path(tmp) / "key"
        key.write_text(secrets.token_hex(32))
        os.environ["EVENTGUARD_WEBHOOK_KEY_FILE"] = str(key)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 900
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("HTTP server failed")
            time.sleep(.02)
        cmd = [sys.executable, "-m", "backend.worker.worker", "--database", TEST_DATABASE,
               "--receiver-port", str(port)]
        if autoscale:
            cmd.append("--autoscale")
        if not legacy:
            cmd.extend(["--workers", str(workers)])
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        worker = subprocess.Popen(cmd, creationflags=flags, env=dict(os.environ, EVENTGUARD_AUTOSCALE="0"))
        try:
            time.sleep(4)
            if worker.poll() is not None:
                raise RuntimeError("Worker failed to start")
            start = time.monotonic()
            asyncio.run(send(port, count))
            intake = time.monotonic() - start
            while True:
                with db.connect() as conn:
                    delivered = conn.scalar(text("SELECT count(*) FROM events WHERE status='DELIVERED'"))
                if delivered == count:
                    break
                if worker.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"Only {delivered} delivered")
                time.sleep(.1)
            elapsed = time.monotonic() - start
            with db.connect() as conn:
                result = dict(conn.execute(text("""
                    SELECT count(*) AS events, count(DISTINCT o.order_id) AS orders,
                           count(DISTINCT p.event_key) AS receipts, sum(e.attempt_count) AS attempts,
                           round(avg(extract(epoch FROM a.started_at-e.created_at))*1000,2) AS mean_wait_ms,
                           percentile_cont(.95) WITHIN GROUP
                             (ORDER BY extract(epoch FROM a.started_at-e.created_at)*1000) AS p95_wait_ms
                    FROM events e LEFT JOIN receiver.processed_events p USING(source,event_key)
                    LEFT JOIN receiver.orders o ON o.source=e.source AND o.event_key=e.event_key
                         AND o.order_id='ORD-'||e.event_key
                    LEFT JOIN delivery_attempts a ON a.event_id=e.id AND a.attempt_no=1
                """)).mappings().one())
                total_orders = conn.scalar(text("SELECT count(*) FROM receiver.orders"))
            if any(result[k] != count for k in ("events", "orders", "receipts")) or total_orders != count:
                raise RuntimeError(result)
            if observe_idle:
                time.sleep(35)
                if worker.poll() is not None:
                    raise RuntimeError("Worker stopped during cooldown")
            print(json.dumps(dict(result, workers="auto" if autoscale else workers, delivered=delivered, intake_s=round(intake,2),
                                  elapsed_s=round(elapsed,2), rate=round(count/elapsed,2)), default=float), flush=True)
        finally:
            if worker.poll() is None:
                if os.name == "nt":
                    worker.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    worker.terminate()
            worker.wait(timeout=15)
            server.should_exit = True
            thread.join(5)
            db.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, choices=(5, 1000, 5000), required=True,
                        help="5 for spaced arrivals, 1000 or 5000 for busy queue tests")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--autoscale", action="store_true")
    parser.add_argument("--observe-idle", action="store_true", help="Wait 35s to inspect worker retirement logs.")
    parser.add_argument("--legacy", action="store_true", help="Original single-worker checkout only.")
    args = parser.parse_args()
    if args.legacy and (Path(__file__).resolve().parents[1] / "backend/worker/wakeup.py").exists():
        parser.error("Use --legacy only on the original pre-Milestone 20 checkout.")
    if args.legacy and (args.workers != 1 or args.autoscale):
        parser.error("Legacy mode only supports a single fixed worker.")
    benchmark(args.count, args.workers, args.autoscale, args.observe_idle, args.legacy)
