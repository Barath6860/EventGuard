"""Locust end-to-end tests, including a real forced process exit."""

import argparse
import asyncio
import csv
import math
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
import psutil

from scripts.benchmark_m23 import stop
from scripts.benchmark_m24 import audit, clock, report, run, wait_for, worker
from source.webhook import signed_json


def measure(db, baseline):
    processes = psutil.Process().children(recursive=True)
    cpu, rss = 0, 0
    for proc in processes:
        try:
            times = proc.cpu_times()
            value = times.user + times.system
            cpu += value - baseline.get(proc.pid, value)
            baseline[proc.pid] = value
            rss += proc.memory_info().rss
        except psutil.NoSuchProcess:
            pass
    connections, backlog = db.execute("""SELECT (SELECT count(*) FROM pg_stat_activity
        WHERE datname=current_database()),count(*) FROM events WHERE status NOT IN ('DELIVERED','FAILED')""").fetchone()
    return cpu, round(rss / 2**20, 1), connections, backlog


async def replay(keys):
    # The sender must keep rejected keys. Limit replay to eight in flight.
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8094", trust_env=False, timeout=30
    ) as client:

        async def send_key(key):
            msg = signed_json(
                {
                    "source": "locust",
                    "event_key": key,
                    "event_type": "payment.succeeded",
                    "payload": {
                        "order_id": "ORD-" + key,
                        "amount": 2000,
                        "currency": "INR",
                        "status": "payment_success",
                    },
                }
            )
            response = await client.post("/api/events", **msg)
            assert response.status_code == 202

        for i in range(0, len(keys), 8):
            await asyncio.gather(*(send_key(k) for k in keys[i : i + 8]))


def exercise(stack, root, db):
    crash = args.profile in ("crash", "paced", "steady", "gradual")
    dest = Path(args.output).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.glob(args.profile + "_stats*.csv")):
        raise FileExistsError(
            "Choose a new output directory to preserve the previous report"
        )
    first = worker(stack, 1 if crash else 4)
    wait_for(
        lambda: (
            db.execute("select count(*) from worker_heartbeats").fetchone()[0]
            == (1 if crash else 4)
        )
    )
    prefix = dest / args.profile
    env = os.environ.copy()
    env["M24_PROFILE"] = args.profile
    env["PYTHONPATH"] = os.pathsep.join(
        [os.getenv("M24_LOCUST_PATH", "."), ".", env.get("PYTHONPATH", "")]
    )
    users, spawn, duration = (500, 20, 50) if crash else (100, 5, 1800)
    if args.profile == "paced":
        users, spawn = 100, 5
    if args.profile in ("steady", "gradual"):
        duration = 90
        if args.profile == "gradual":
            spawn = 10
    env["M24_DURATION"] = str(duration)
    cmd = [
        sys.executable,
        "-m",
        "locust",
        "-f",
        "scripts/m24_locust.py",
        "--headless",
        "-u",
        str(users),
        "-r",
        str(spawn),
        "-t",
        str(duration + 5) + "s",
        "--stop-timeout",
        "35",
        "--csv",
        str(prefix),
        "--html",
        str(prefix) + ".html",
        "--only-summary",
    ]
    load = subprocess.Popen(cmd, env=env)
    stack.callback(stop, load)
    t = clock()
    if crash:
        if args.profile in ("steady", "gradual"):

            def full_ramp():
                path = dest / (args.profile + "_stats_history.csv")
                if not path.exists():
                    return False
                with path.open() as history:
                    return any(
                        row["User Count"] == "500" for row in csv.DictReader(history)
                    )

            wait_for(full_ramp, 75)
            report(full_ramp_s=round(clock() - t, 2))
            (root / "mode").write_text("crash")
        wait_for(lambda: (root / "committed").exists() or load.poll() is not None, 35)
        assert load.poll() is None
        key = db.execute("""SELECT event_key FROM events JOIN receiver.orders USING(source,event_key)
                            WHERE events.status='IN_PROGRESS'""").fetchone()[0]
        first.kill()
        first.wait(10)
        killed = clock()
        before = db.execute("select count(*) from events").fetchone()[0]
        (root / "mode").write_text("ok")
        time.sleep(10)
        after = db.execute("select count(*) from events").fetchone()[0]
        worker(stack, 4)
        report(
            crashed_key=key,
            restart_after_s=round(clock() - killed, 3),
            accepted_while_down=after - before,
        )
        assert after > before and load.poll() is None
    samples = []
    baseline = {}
    prior = clock()
    while load.poll() is None:
        if clock() - t > duration + 100:
            raise TimeoutError("Locust stalled")
        cpu, rss, connections, backlog = measure(db, baseline)
        now = clock()
        sample = [
            round(now - t, 2),
            round(100 * cpu / (now - prior), 2),
            rss,
            connections,
            backlog,
        ]
        samples.append(sample)
        if len(samples) % 12 == 0:
            report(sample=sample)
        prior = now
        try:
            load.wait(5)
        except subprocess.TimeoutExpired:
            pass
    with prefix.with_suffix(".resources.csv").open("w", newline="") as out:
        csv.writer(out).writerows(
            [
                [
                    "elapsed_s",
                    "cpu_pct_one_core",
                    "rss_mib",
                    "db_connections",
                    "backlog",
                ],
                *samples,
            ]
        )
    lines = [line.split() for line in (root / "journal").read_text().splitlines()]
    sent = {row[1] for row in lines if row[0] == "start"}
    ended = {row[1]: int(row[2]) for row in lines if row[0] == "end"}
    accepted = {k for k, v in ended.items() if v == 202}
    ms = sorted(float(r[3]) for r in lines if r[0] == "end")
    stored = {
        r[0] for r in db.execute("select event_key from events where source='locust'")
    }
    report(
        elapsed_s=round(clock() - t, 2),
        locust_exit=load.returncode,
        sent=len(sent),
        codes=dict(Counter(ended.values())),
        missing=len(accepted - stored),
        extra=len(stored - accepted),
        p90_ms=round(ms[math.ceil(0.90 * len(ms)) - 1], 2),
        p95_ms=round(ms[math.ceil(0.95 * len(ms)) - 1], 2),
        peaks=list(map(max, zip(*samples))),
    )
    assert accepted and stored == accepted
    audit(db, len(accepted))
    assert sent == ended.keys() and set(ended.values()) <= {202, 503}
    if sent != accepted:
        await_keys = sorted(sent - accepted)
        report(sender_replays=len(await_keys))
        asyncio.run(replay(await_keys))
        audit(db, len(sent))
        assert {
            r[0]
            for r in db.execute("select event_key from events where source='locust'")
        } == sent
    if crash:
        attempts = db.execute(
            """SELECT outcome FROM delivery_attempts a JOIN events e ON e.id=a.event_id
                                 WHERE e.event_key=%s ORDER BY attempt_no""",
            (key,),
        ).fetchall()
        report(crashed_attempts=attempts)
        assert attempts == [("ABANDONED",), ("DELIVERED",)]
    report(finished_s=round(clock() - t, 2))
    assert load.returncode == 0 and sent == accepted, (
        "Inspect rejected requests in Locust report"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "profile", choices=("soak", "fresh", "crash", "paced", "steady", "gradual")
    )
    parser.add_argument("output")
    args = parser.parse_args()
    run("crash" if args.profile == "paced" else args.profile, exercise)
