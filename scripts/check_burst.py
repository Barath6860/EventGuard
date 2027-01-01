"""One synchronized or staggered burst on an empty, local, disposable EventGuard test instance."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import httpx
import psycopg

from backend.app.runtime import in_cloud, in_container
from scripts.benchmark_m23 import send, start


def retry_schedule():
    # Model one refresh per dashboard during an outage. Stop at first success.
    if "--sustained" in sys.argv:
        # Per-round waits for zero, one, two or at least three failures.
        source = """
            import { pollDelay } from "./frontend/src/data/pollDelay.js";
            const delays = Array.from({length: 258}, () => [
              pollDelay(5000, 0, "interrupted"),
              ...Array.from({length: 16}, () => [0,1,2,3].map(n => pollDelay(5000, n)))
            ]);
            console.log(JSON.stringify(delays));
        """
        return json.loads(subprocess.check_output(["node", "--input-type=module", "-e", source]))
    if "--fixed" in sys.argv:
        return [[0] + [5000] * 5 for _ in range(258)]
    if "--jitter" not in sys.argv:
        return None
    source = """
        import { pollDelay } from "./frontend/src/data/pollDelay.js";
        const delays = Array.from({length: 258}, () =>
          Array.from({length: 6}, (_, failures) =>
            pollDelay(5000, failures, failures ? "repeat" : "interrupted")));
        console.log(JSON.stringify(delays));
    """
    return json.loads(subprocess.check_output(["node", "--input-type=module", "-e", source]))


def run():
    schedule = retry_schedule()
    origin = "http://127.0.0.1:8791"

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
        web = start(stack, "scripts.benchmark_m23", "--serve", "8791")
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

        start(stack, "backend.worker.worker", "--database", "eventguard_test", "--workers", "4")
        for _ in range(120):
            if db.execute("select count(*) from worker_heartbeats").fetchone()[0] == 4:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Workers missing")

        async def burst():
            end = datetime.now(UTC).replace(second=0, microsecond=0)
            query = urlencode(
                {
                    "limit": 60,
                    "offset": 0,
                    "destination": "http://127.0.0.1:8001/demo/receive",
                    "start_at": (end - timedelta(hours=1)).isoformat(),
                    "end_at": end.isoformat(),
                }
            )
            paths = [
                "/api/dashboard/summary",
                "/api/events?limit=5&offset=0",
                "/api/alerts?limit=3&offset=0&active=true",
                "/api/metrics?" + query,
                "/api/dashboard/circuits",
            ]
            aggregate = "--aggregate" in sys.argv
            if aggregate:
                paths = ["/api/dashboard/overview?" + urlencode({"destination": "http://127.0.0.1:8001/demo/receive"})]
            success = ["200"] * len(paths)
            async with httpx.AsyncClient(
                base_url=origin,
                trust_env=False,
                timeout=45,
                limits=httpx.Limits(max_connections=1500, max_keepalive_connections=10),
            ) as client:
                login = json.loads((directory / "local-login.json").read_text())
                response = await client.post("/api/auth/login", json=login, headers={"Origin": origin})
                response.raise_for_status()

                async def read(path):
                    try:
                        r = await client.get(path)
                        if aggregate and r.status_code == 200:
                            data = r.json()
                            if set(data) != {"summary", "events", "alerts", "windows", "circuits"}:
                                return "Incomplete"
                        return str(r.status_code)
                    except httpx.HTTPError as exc:
                        return type(exc).__name__

                async def view(index=0):
                    if index and "--spread" in sys.argv:
                        await asyncio.sleep(30 * index / 257)
                    return await asyncio.gather(*(read(path) for path in paths))

                attempts = Counter()
                codes = Counter()

                rounds = Counter()

                async def sustained(index):
                    failures = 0
                    successes = 0
                    last = []
                    for turn, waits in enumerate(schedule[index]):
                        delay = waits if turn == 0 else waits[min(failures, 3)]
                        if time.monotonic() + delay / 1000 >= t + 60:
                            break
                        await asyncio.sleep(delay / 1000)
                        last = await view()
                        codes.update(last)
                        if last == success:
                            if not successes:
                                attempts[turn + 1] += 1
                            successes += 1
                            failures = 0
                        else:
                            failures += 1
                    rounds[successes] += 1
                    return last

                async def refresh(index):
                    if "--sustained" in sys.argv:
                        return await sustained(index)
                    if schedule is None:
                        return await view(index)
                    for attempt, delay in enumerate(schedule[index], 1):
                        await asyncio.sleep(delay / 1000)
                        row = await view()
                        codes.update(row)
                        if row == success:
                            attempts[attempt] += 1
                            break
                    return row

                async def submit():
                    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=45) as sender:
                        return await send(sender, 100)

                t = time.monotonic()
                results = await asyncio.gather(
                    submit(), *(refresh(i) for i in range(258)), return_exceptions=True
                )
                rows = results[1:]
                for row in rows:
                    if isinstance(row, BaseException):
                        raise row
                if schedule is not None:
                    if rounds:
                        print("Successful rounds per user", dict(sorted(rounds.items())), flush=True)
                    print("Successful by attempt", dict(sorted(attempts.items())), flush=True)
                    print("All attempts", codes, flush=True)
                print(
                    "Complete refreshes:", sum(row == success for row in rows), "of", len(rows), flush=True
                )
                print("Read codes", Counter(code for row in rows for code in row), flush=True)
                print("Burst duration", round(time.monotonic() - t, 3), flush=True)
                if isinstance(results[0], BaseException):
                    raise results[0]
                print("Webhook p95 ms", round(results[0], 2), flush=True)
                for _ in range(120):
                    if counts()[1] == 100:
                        break
                    await asyncio.sleep(0.5)
                await asyncio.sleep(5)
                print("After burst", counts(), flush=True)
                assert counts() == (100, 100, 100, 100, 0)
                assert await view() == success
                print("Single follow-up overview passed", flush=True)
                if schedule is not None:
                    assert sum(attempts.values()) == 258, "Incomplete dashboard refreshes"
                    if "--sustained" in sys.argv:
                        assert all(row == success for row in rows), "Incomplete final refreshes"

        asyncio.run(burst())


if __name__ == "__main__":
    if in_cloud() or in_container() or os.getenv("EVENTGUARD_DB") != "eventguard_test" or not __debug__:
        raise RuntimeError("Native test database and enabled assertions required")
    run()
