"""Local Milestone 23 checks using the stock API and private test login."""
import argparse
import asyncio
import json
import os
import time

import httpx

from backend.app.runtime import in_cloud, in_container
from scripts.benchmark_m23 import main, report, send


async def load(port, cookie, users, mode):
    process = await asyncio.create_subprocess_exec(
        "node", "scripts/dashboard_load.mjs", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )
    payload = json.dumps(dict(port=port, cookie=cookie, users=users, mode=mode)).encode()
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(payload), 600)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise RuntimeError("Load generator failed")
    result = json.loads(stdout)
    report(**result)
    return result


async def scenarios(port, login, viewers, count, db):
    origin = f"http://127.0.0.1:{port}"
    failures = []
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=60) as client:
        response = await client.post("/api/auth/login", json=login, headers={"Origin": origin})
        response.raise_for_status()
        cookie = "; ".join(f"{key}={value}" for key, value in client.cookies.items())
        modes = ["distinct"] if count else ["streams", "burst", "distinct", "shared"]
        start = time.monotonic()
        sender = asyncio.create_task(send(client, count)) if count else None
        for mode in modes:
            result = await load(port, cookie, viewers, mode)
            if result["final"] != viewers or (mode == "streams" and result["streams_open"] != viewers):
                failures.append(mode)
            await asyncio.sleep(2)
        if sender:
            report(webhooks_accepted=count, p95_ms=round(await sender, 2))
            async with asyncio.timeout(4800):
                while True:
                    delivered = db.execute("select count(*) from events where status='DELIVERED'").fetchone()[0]
                    if delivered == count:
                        break
                    await asyncio.sleep(1)
            audit = db.execute("""
                SELECT count(*), (SELECT count(*) FROM receiver.orders),
                       (SELECT count(*) FROM receiver.processed_events), (SELECT count(*) FROM events)
                FROM generate_series(0, %s) AS i
                JOIN events e ON e.source='m23' AND e.event_key=i::text AND e.status='DELIVERED'
                JOIN receiver.orders o ON o.source=e.source AND o.event_key=e.event_key
                                       AND o.order_id='ORD-'||e.event_key
                JOIN receiver.processed_events p ON p.source=e.source AND p.event_key=e.event_key
            """, (count - 1,)).fetchone()
            report(matched=audit[0], orders=audit[1], receipts=audit[2], stored=audit[3],
                   elapsed_s=round(time.monotonic() - start, 2))
            if audit != (count,) * 4:
                failures.append("reconciliation")
    if failures:
        raise RuntimeError(f"Incomplete scenarios: {failures}")


if __name__ == "__main__":
    if in_cloud() or in_container() or os.getenv("EVENTGUARD_DB") != "eventguard_test":
        raise RuntimeError("Use a native disposable local test database")
    parser = argparse.ArgumentParser()
    parser.add_argument("--viewers", type=int, choices=(100, 15000), default=15000)
    parser.add_argument("--count", type=int, choices=(0, 100, 15000), default=0)
    args = parser.parse_args()
    main(args.viewers, args.count, scenarios)
