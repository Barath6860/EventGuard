"""Optional independent Linux test. Run from the repository root with PYTHONPATH including '.'.
Use only a new migrated native eventguard_test. Requires Playwright and Chromium on the test host.
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
import psycopg
import uvicorn

from backend.app import database
from backend.app.runtime import in_cloud, in_container
from scripts.benchmark_m23 import send, start, stop
from source.webhook import signed_json


def test_server():
    from backend.app.local_web import create_app

    app = create_app()
    connection = 0

    async def disrupt(scope, receive, send_response):
        nonlocal connection
        if scope.get("path") != "/api/dashboard/stream":
            return await app(scope, receive, send_response)
        connection += 1
        number = connection
        sent = False

        async def delayed(message):
            nonlocal sent
            if message["type"] == "http.response.body" and message.get("body"):
                if number == 1 or (number == 2 and sent):
                    await asyncio.sleep(35)
                sent = True
            await send_response(message)

        await app(scope, receive, delayed)

    uvicorn.run(
        disrupt,
        host="127.0.0.1",
        port=8791,
        timeout_keep_alive=20,
        timeout_graceful_shutdown=3,
        log_level="error",
        ws="none",
    )


def interrupted_worker():
    from backend.worker import delivery, worker

    def crash(*args, **kwargs):
        if kwargs["http_status"] != 200:
            raise RuntimeError("Receiver did not confirm the payment")
        # In this child only, stop after the real receiver committed but before
        # the worker can save its success. Leave the 30 second lease untouched.
        os._exit(42)

    delivery.finish_claim = crash
    worker.run_once(database.engine, 8001)
    raise RuntimeError("No delivery to interrupt")


def check_poll_retries(page, origin):
    # Simulate an unavailable stream and two busy overview reads in the browser.
    reads = []
    streams = []

    def offline(route):
        streams.append(time.monotonic())
        route.fulfill(status=503, body="busy")

    def summary(route):
        reads.append(time.monotonic())
        if len(reads) <= 2:
            route.fulfill(status=503, body="busy")
        else:
            route.continue_()

    page.route("**/api/dashboard/stream?*", offline)
    page.route("**/api/dashboard/overview?*", summary)
    page.goto(origin)
    for _ in range(350):
        if len(reads) >= 4:
            break
        page.wait_for_timeout(100)
    assert len(reads) >= 4 and len(streams) >= 3, (reads, streams)
    gaps = [round(b - a, 2) for a, b in zip(reads, reads[1:])]
    print("Browser retry gaps in seconds, then normal polling", gaps, flush=True)
    # Math.random = 0.04 gives 5.2, 10.4 and 4.08 seconds plus response time.
    assert 5 <= gaps[0] < 8 and 10 <= gaps[1] < 14 and 4 <= gaps[2] < 7


def run():
    from playwright.sync_api import expect, sync_playwright

    origin = "http://127.0.0.1:8791"
    script = str(Path(__file__).resolve())
    with ExitStack() as stack:
        db = stack.enter_context(
            psycopg.connect(
                host="127.0.0.1", port=5432, user="postgres", dbname="eventguard_test", autocommit=True
            )
        )

        def counts():
            return db.execute("""SELECT count(*),count(*) filter(where status='DELIVERED'),
                (select count(*) from receiver.orders), (select count(*) from receiver.processed_events),
                (select count(*) from delivery_attempts where outcome='ABANDONED') FROM events""").fetchone()

        if any(counts()) or db.execute("select count(*) from worker_heartbeats").fetchone()[0]:
            raise RuntimeError("Use a fresh disposable database")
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
        )
        web = subprocess.Popen([sys.executable, script, "serve"])
        stack.callback(stop, web)
        receiver = start(stack, "scripts.benchmark_m23", "--serve", "8001")
        for child, port in ((web, 8791), (receiver, 8001)):
            for _ in range(300):
                if child.poll() is not None:
                    raise RuntimeError("Child failed to start")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Startup timed out")

        async def submit():
            async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=30) as client:

                class Sender:
                    retries = 0

                    async def post(self, path, **kwargs):
                        for _ in range(4):
                            result = await client.post(path, **kwargs)
                            if result.status_code != 503 or result.headers.get("Retry-After") != "2":
                                return result
                            self.retries += 1
                            await asyncio.sleep(2)
                        raise RuntimeError("Admission still limited")

                sender = Sender()
                await asyncio.gather(send(sender, 100), send(sender, 100))
                print("503 responses with Retry-After:", sender.retries, flush=True)
                await asyncio.sleep(0.3)
                event = {
                    "source": "m23",
                    "event_key": "0",
                    "event_type": "payment.succeeded",
                    "payload": {
                        "order_id": "ORD-0",
                        "amount": 3000,
                        "currency": "INR",
                        "status": "payment_success",
                    },
                }
                assert (await client.post("/api/events", **signed_json(event))).status_code == 409
                assert (await client.post("/api/events", json=event)).status_code == 401

        asyncio.run(submit())
        assert counts() == (100, 0, 0, 0, 0)
        print("200 valid submissions, 100 stored, conflict 409, unsigned 401", flush=True)
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"), headless=True
        )
        stack.callback(browser.close)
        page = browser.new_page(reduced_motion="reduce")
        # Exercise actual backup reads before both reconnects, even with jitter.
        page.add_init_script("Math.random = () => 0.04")
        requests = []
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append((r.resource_type, r.url)))
        page.goto(origin)
        login = json.loads((directory / "local-login.json").read_text())
        page.locator("#sign-in-username").fill(login["username"])
        page.locator("#sign-in-password").fill(login["password"])
        page.locator("form button[type=submit]").click()

        def mode(label, timeout):
            expect(page.get_by_text(label + " · Last updated", exact=False)).to_be_visible(timeout=timeout)
            print(label, round(time.monotonic() - begin, 2), flush=True)

        begin = time.monotonic()
        mode("Polling", 15000)
        mode("Live", 12000)
        assert subprocess.run([sys.executable, script, "crash"], check=False, timeout=15).returncode == 42
        assert counts() == (100, 0, 1, 1, 0)
        print("Receiver committed once before forced worker exit", flush=True)
        start(stack, "backend.worker.worker", "--database", "eventguard_test", "--workers", "4")
        mode("Polling", 26000)
        mode("Live", 12000)
        delivered = (
            page.locator("article.summary-card").filter(has_text="Delivered").locator(".summary-number")
        )
        expect(delivered).to_have_text("100", timeout=90000)
        assert counts() == (100, 100, 100, 100, 1)
        assert (
            db.execute("""SELECT count(*) FROM events e JOIN receiver.orders o
             ON o.source=e.source AND o.event_key=e.event_key AND o.order_id='ORD-'||e.event_key
             JOIN receiver.processed_events p ON p.event_key=e.event_key AND p.source=e.source
             WHERE e.status='DELIVERED'""").fetchone()[0]
            == 100
        )
        assert db.execute("select sum(attempt_count) from events").fetchone()[0] == 101
        pages = sum(t == "document" and u.startswith(origin) for t, u in requests)
        summaries = sum("/api/dashboard/overview?" in u for _, u in requests)
        streams = sum("/api/dashboard/stream" in u for _, u in requests)
        print(
            "document loads, fallback overviews, stream requests, page errors:",
            pages,
            summaries,
            streams,
            len(errors),
            flush=True,
        )
        assert not any("/api/dashboard/summary" in u or "/api/dashboard/circuits" in u
                       or "/api/events?" in u or "/api/alerts?" in u or "/api/metrics?" in u
                       for _, u in requests)
        assert pages == 1 and summaries >= 2 and streams >= 3 and not errors
        print("100 delivered in browser and DB, 101 attempts, 100 matched orders and receipts", flush=True)
        check_poll_retries(page, origin)
        assert not errors


if __name__ == "__main__":
    database.engine = database.create_database_engine(database.TEST_DATABASE)
    if in_cloud() or in_container() or os.getenv("EVENTGUARD_DB") != "eventguard_test" or not __debug__:
        raise RuntimeError("Native test database and enabled assertions required")
    if len(sys.argv) == 1:
        run()
    elif sys.argv[1] == "serve":
        test_server()
    elif sys.argv[1] == "crash":
        interrupted_worker()
