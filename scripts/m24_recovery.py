"""Test duplicate intake, a downstream outage, and a private database restart."""

import argparse
import asyncio
import time
from collections import Counter

import httpx

from scripts.benchmark_m24 import (
    audit,
    awaited_submit,
    clock,
    database,
    origin,
    pg,
    report,
    run,
    wait_for,
    worker,
)
from source.webhook import signed_json


def payload():
    return signed_json(
        {
            "source": "race",
            "event_key": "same",
            "event_type": "payment.succeeded",
            "payload": {
                "order_id": "ORD-race",
                "amount": 2000,
                "currency": "INR",
                "status": "payment_success",
            },
        }
    )


async def burst():
    gate = asyncio.Barrier(50)
    body = payload()
    times = []
    ids = []
    first = Counter()
    async with httpx.AsyncClient(
        base_url=origin,
        trust_env=False,
        timeout=30,
        limits=httpx.Limits(max_keepalive_connections=50),
    ) as client:

        async def race():
            await client.get("/api/health")
            await gate.wait()
            times.append(clock())
            response = await client.post("/api/events", **body)
            first[response.status_code] += 1
            if response.status_code == 503:
                await asyncio.sleep(int(response.headers["retry-after"]))
                response = await client.post("/api/events", **body)
            assert response.status_code == 202
            ids.append(response.json()["event_id"])

        await asyncio.gather(*(race() for _ in range(50)))
    report(
        first=dict(first),
        calls=len(times),
        launch_span_ms=round((max(times) - min(times)) * 1000, 3),
        completed=len(ids),
        unique_ids=len(set(ids)),
    )
    assert len(ids) == 50 and len(set(ids)) == 1


def duplicates(stack, root, db):
    worker(stack)
    asyncio.run(burst())
    audit(db, 1)
    assert db.execute("select count(*) from delivery_attempts").fetchone()[0] == 1


def circuit(stack, root, db):
    worker(stack, 1)
    awaited_submit(20)

    def opened():
        return db.execute(
            "select count(*) from destination_circuits where state='OPEN'"
        ).fetchone()[0]

    wait_for(opened)
    count = lambda: db.execute("select count(*) from delivery_attempts").fetchone()[0]
    initial = count()
    t = clock()
    time.sleep(10)
    paused = count()
    assert initial == paused == 3
    (root / "mode").write_text("ok")
    wait_for(lambda: count() > paused)
    report(at_open=initial, after_10s=paused, first_probe_s=round(clock() - t, 2))
    audit(db, 20)
    probes = db.execute(
        "select count(*) from delivery_attempts where is_circuit_probe and outcome='DELIVERED'"
    ).fetchone()[0]
    state = db.execute("select state from destination_circuits").fetchone()[0]
    report(probes=probes, state=state)
    assert state == "CLOSED" and probes == 1


def outage(stack, root, db):
    awaited_submit(100)
    proc = worker(stack, 1)
    wait_for(lambda: (root / "committed").exists())
    assert (
        db.execute("select count(*) from events where status='IN_PROGRESS'").fetchone()[
            0
        ]
        == 1
    )
    db.close()
    pg(root, "stop")
    message = payload()
    with httpx.Client(base_url=origin, trust_env=False, timeout=20) as client:
        try:
            (root / "mode").write_text("ok")
            t = clock()
            response = client.post("/api/events", **message)
            report(during_outage=response.status_code)
            time.sleep(10)
        finally:
            pg(root, "start")
        assert proc.poll() is None and response.status_code == 503
        response = client.post("/api/events", **message)
        report(after_restart=response.status_code, elapsed_s=round(clock() - t, 2))
        assert response.status_code == 202
    with database(root) as check:
        audit(check, 101)
        report(
            attempts=check.execute(
                "select outcome,count(*) from delivery_attempts group by outcome"
            ).fetchall()
        )


if __name__ == "__main__":
    cases = {
        "duplicates": ("ok", duplicates),
        "circuit": ("down", circuit),
        "database": ("crash", outage),
    }
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=cases)
    run(*cases[parser.parse_args().case])
