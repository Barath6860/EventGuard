"""Native local tests. Create and stop only a new PostgreSQL cluster owned by this run."""

import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import httpx
import psycopg

from backend.app.runtime import in_cloud, in_container
from scripts.benchmark_m23 import report, send, start

clock = time.monotonic
origin = "http://127.0.0.1:8094"


def wait_for(check, seconds=90):
    end = clock() + seconds
    while clock() < end:
        if result := check():
            return result
        time.sleep(0.1)
    raise TimeoutError(str(check))


def port_ready(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def database(root):
    db = psycopg.connect(
        host="127.0.0.1",
        port=5432,
        user="postgres",
        dbname="eventguard_test",
        autocommit=True,
    )
    if (
        Path(db.execute("SHOW data_directory").fetchone()[0]).resolve()
        != (root / "db").resolve()
    ):
        raise RuntimeError("Unexpected database")
    return db


def pg(root, action):
    args = ["pg_ctl", "-D", str(root / "db"), "-w"]
    if action == "start":
        args += [
            "-l",
            str(root / "log"),
            "-o",
            "-c unix_socket_directories='' -h 127.0.0.1 -p 5432",
        ]
    else:
        args += ["-m", "fast"]
    subprocess.run([*args, action], check=True, stdout=subprocess.DEVNULL)


def worker(stack, n=4):
    return start(
        stack,
        "backend.worker.worker",
        "--database",
        "eventguard_test",
        "--receiver-port",
        "9000",
        "--workers",
        str(n),
        "--retry-http-500",
    )


def totals(db):
    return db.execute("""SELECT count(*), count(*) FILTER(WHERE e.status='DELIVERED'),
        count(*) FILTER(WHERE e.status='FAILED'), (SELECT count(*) FROM receiver.orders),
        (SELECT count(*) FROM receiver.processed_events),
        count(*) FILTER(WHERE e.status='DELIVERED' AND o.order_id=e.payload->>'order_id' AND p.event_key IS NOT NULL)
        FROM events e LEFT JOIN receiver.orders o USING(source,event_key)
        LEFT JOIN receiver.processed_events p USING(source,event_key)""").fetchone()


def audit(db, expected, allow_failed=False):
    def done():
        row = totals(db)
        return row if row[1] + row[2] >= expected else None

    row = wait_for(done, 2400)
    report(
        stored=row[0],
        delivered=row[1],
        failed=row[2],
        orders=row[3],
        receipts=row[4],
        matched=row[5],
    )
    assert (
        row[0] == expected == row[1] + row[2] and row[1] == row[3] == row[4] == row[5]
    )
    assert allow_failed or row[2] == 0


async def submit(count):
    async with httpx.AsyncClient(
        base_url=origin, trust_env=False, timeout=30
    ) as client:
        return await send(client, count)


def flaky(stack, root, db):
    worker(stack)
    t = clock()
    report(accepted_p95_ms=awaited_submit(1000))
    audit(db, 1000, True)
    faults = Counter((root / "faults").read_text().splitlines())
    results = db.execute("""SELECT outcome,error_type,http_status,count(*) FROM delivery_attempts
                         GROUP BY 1,2,3 ORDER BY 1,2,3""").fetchall()
    waits = db.execute("""SELECT attempt_no,count(*),min(delay),max(delay) FROM
        (SELECT attempt_no,extract(epoch from next_attempt_at-finished_at)::float AS delay
         FROM delivery_attempts WHERE next_attempt_at IS NOT NULL) q GROUP BY 1 ORDER BY 1""").fetchall()
    early = db.execute("""SELECT count(*) FROM delivery_attempts a JOIN delivery_attempts b
         ON a.event_id=b.event_id AND b.attempt_no=a.attempt_no+1
         WHERE b.started_at<a.next_attempt_at OR a.next_attempt_at IS NULL""").fetchone()[
        0
    ]
    report(
        faults=dict(faults),
        outcomes=results,
        retry_delays=waits,
        early=early,
        seconds=round(clock() - t, 2),
    )
    assert faults["delay"] and faults["500"] and any(r[1] == "timeout" for r in results)
    assert (
        not early
        and waits
        and all(
            2 ** (n - 1) <= low <= high <= 1.25 * 2 ** (n - 1)
            for n, _, low, high in waits
        )
    )
    assert not db.execute(
        "SELECT count(*) FROM events WHERE status='FAILED' AND attempt_count<>6"
    ).fetchone()[0]


def awaited_submit(count):
    return round(asyncio.run(submit(count)), 2)


def run(mode, scenario):
    if (
        in_cloud()
        or in_container()
        or os.getenv("EVENTGUARD_DB") != "eventguard_test"
        or not __debug__
    ):
        raise RuntimeError("Use native local test mode with assertions enabled")
    if any(port_ready(p) for p in (5432, 8094, 9000)):
        raise RuntimeError("Requires free loopback ports 5432, 8094, 9000")
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        os.environ.update(
            M24_TEMP=str(root),
            PGHOST="127.0.0.1",
            PGPORT="5432",
            PGUSER="postgres",
            EVENTGUARD_WEBHOOK_KEY_FILE=str(root / "webhook-signing-key"),
            EVENTGUARD_AUTH_CONFIG=str(root / "local-auth.json"),
            EVENTGUARD_AUTOSCALE="0",
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
        )
        (root / "mode").write_text(mode)
        subprocess.run(
            [
                "initdb",
                "-D",
                str(root / "db"),
                "-U",
                "postgres",
                "-A",
                "trust",
                "-E",
                "UTF8",
                "--locale=C",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        pg(root, "start")
        stack.callback(pg, root, "stop")
        subprocess.run(["createdb", "eventguard_test"], check=True)
        db = stack.enter_context(database(root))
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.setup_docker",
                "--directory",
                str(root),
                "--generate",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        start(stack, "scripts.m24_receiver")
        start(stack, "scripts.benchmark_m23", "--serve", "8094")
        wait_for(lambda: port_ready(9000) and port_ready(8094))
        scenario(stack, root, db)


if __name__ == "__main__":
    run("flaky", flaky)
