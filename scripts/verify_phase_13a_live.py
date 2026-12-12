"""Run the Phase 13A live demo with the local intake, demo receiver and worker already running."""

import json
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import httpx

from source.webhook import signed_json
from sqlalchemy import text

from backend.app.database import create_database_engine


MODEL_VERSION = "if-v2-d98e52d236ac428c"
THRESHOLD = -0.018367479674222253
DESTINATION = "http://127.0.0.1:8001/demo/receive"
INTAKE = "http://127.0.0.1:8000/events"
FAULT_CONTROL = "http://127.0.0.1:8001/demo/fault-mode"
ENGINE = create_database_engine("eventguard_dev")
RUN = uuid4().hex[:12]
REPORT = Path("datasets/generated/optimization") / f"live-{RUN}.json"

ATTEMPTS = """
SELECT e.event_key, e.status AS event_status, e.attempt_count AS event_attempt_count,
       e.created_at, a.attempt_no, a.started_at, a.finished_at, a.scheduled_at,
       a.next_attempt_at, a.http_status, a.outcome, a.error_type, a.duration_ms,
       a.metrics_recorded, a.destination
FROM public.events e
LEFT JOIN public.delivery_attempts a ON a.event_id = e.id
WHERE e.source = :source
ORDER BY e.created_at, a.attempt_no
"""

WINDOW = """
SELECT w.id AS window_id, w.window_start, w.window_end, w.attempt_count, w.error_rate,
       w.timeout_rate, w.p95_latency_ms, w.retry_rate, w.abandoned_count, w.revision,
       s.id AS score_id, s.score, s.threshold, s.is_anomaly, s.model_version,
       s.scored_at, a.active AS alert_active, a.first_detected_at, a.updated_at AS alert_updated_at
FROM public.metric_windows w
LEFT JOIN public.anomaly_scores s ON s.window_id = w.id
    AND s.window_revision = w.revision AND s.model_version = :version
LEFT JOIN public.anomaly_alerts a ON a.score_id = s.id
WHERE w.destination = :destination AND w.window_start = :start
"""

OTHER_ATTEMPTS = """
SELECT count(*)
FROM public.delivery_attempts a JOIN public.events e ON e.id = a.event_id
WHERE coalesce(a.destination, 'legacy-unknown') = :destination
    AND a.finished_at >= :start AND a.finished_at < :finish AND e.source <> :source
"""

RUN_SNAPSHOT = """
SELECT w.id AS window_id, w.revision, s.id AS score_id, s.model_version,
       s.scored_at, a.score_id AS alert_id, a.active, a.first_detected_at, a.updated_at
FROM public.metric_windows w
JOIN public.anomaly_scores s ON s.window_id = w.id AND s.window_revision = w.revision
LEFT JOIN public.anomaly_alerts a ON a.score_id = s.id
WHERE w.destination = :destination AND s.model_version = :version
  AND w.window_start = ANY(:starts)
ORDER BY w.window_start, s.id
"""

WORKER_RESTART = """
import sys
from backend.worker import worker

score = worker.score_completed_windows
def stop_after_tick(engine, model):
    count = score(engine, model)
    print(f"restart tick: {model.version}, scores written={count}", flush=True)
    raise KeyboardInterrupt
worker.score_completed_windows = stop_after_tick
sys.argv = ["worker", "--database", "eventguard_dev"]
raise SystemExit(worker.main())
"""


def read(query, **params):
    with ENGINE.connect() as connection:
        return [dict(row) for row in connection.execute(text(query), params).mappings()]


def db_now():
    return read("SELECT clock_timestamp() AS now")[0]["now"]


def minute(timestamp):
    return timestamp.replace(second=0, microsecond=0)


def wait_for(probe, description, seconds=40, interval=0.18):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        value = probe()
        if value:
            return value
        sleep(interval)
    raise RuntimeError(f"Timed out waiting for {description}")


def configure(client, mode, source=None, key=None):
    body = {"mode": mode}
    if mode != "normal":
        body.update(source=source, event_key=key)
    response = client.post(FAULT_CONTROL, json=body)
    response.raise_for_status()
    assert response.json()["mode"] == mode
    return body


def submit(client, source, key):
    body = {
        "source": source, "event_key": key, "event_type": "payment.succeeded",
        "payload": {"order_id": f"ORD-{key}", "amount": 2000, "currency": "INR", "status": "payment_success"},
    }
    response = client.post(INTAKE, **signed_json(body))
    assert response.status_code == 202, response.status_code
    return {"request": body, "response": response.json(), "intake_status": response.status_code}


def read_window(start, source):
    rows = read(WINDOW, destination=DESTINATION, start=start, version=MODEL_VERSION)
    if not rows:
        return None
    row, = rows
    if row["attempt_count"] >= 5 and row["score_id"] is None:
        return None
    if row["score_id"] is not None:
        assert row["threshold"] == THRESHOLD
        assert row["is_anomaly"] == (row["score"] <= THRESHOLD)
    row["foreign_attempts"] = read(
        OTHER_ATTEMPTS, destination=DESTINATION, start=start, finish=start + timedelta(minutes=1), source=source
    )[0]["count"]
    return row


def assess(source, attempts, time_limit=70):
    observed = [
        a for a in attempts if a["finished_at"] is not None and a["outcome"] in ("DELIVERED", "FAILED")
        and (a["http_status"] is not None or a["error_type"] in ("timeout", "connection_error", "transport_error"))
    ]
    windows = []
    for start in sorted({minute(a["finished_at"]) for a in observed}):
        own = sum(minute(a["finished_at"]) == start for a in observed)
        row = wait_for(lambda: read_window(start, source), f"closed telemetry and score for {start}", time_limit, 0.7)
        row["own_observed_attempts"] = own
        row["isolated"] = row["foreign_attempts"] == 0 and own == row["attempt_count"]
        windows.append(row)
    return windows


def new_slot(last):
    def ready():
        now = db_now()
        start = minute(now)
        pending = read("SELECT count(*) FROM public.events WHERE status IN ('PENDING','IN_PROGRESS','RETRY_SCHEDULED')")[0]
        if start > last and 1 <= now.second < 8 and pending["count"] == 0:
            return start
        return None

    return wait_for(ready, "an idle UTC minute", 130, 0.45)


def first_attempts(source, key, count):
    rows = [a for a in read(ATTEMPTS, source=source) if a["event_key"] == key and a["finished_at"] is not None]
    return rows[:count] if len(rows) >= count else None


def completed(source, number):
    rows = read(ATTEMPTS, source=source)
    events = {row["event_key"]: row["event_status"] for row in rows}
    if len(events) == number and all(status in ("DELIVERED", "FAILED") for status in events.values()):
        return rows
    return None


def scenario(client, name, pattern, last):
    start = new_slot(last)
    source = f"ml-v2-live-{RUN}-{name}"
    print(f"Starting {name} at {start.isoformat()}", flush=True)
    requests = []
    for number, (mode, repetitions) in enumerate(pattern, 1):
        key = f"{RUN}-{name}-{number}"
        fault = configure(client, mode, source, key)
        request = submit(client, source, key)
        requests.append({"fault": fault, "expected_initial_outcomes": repetitions, **request})
        attempts = wait_for(lambda: first_attempts(source, key, repetitions), f"{key} delivery", 34)
        expected = {
            "normal": (200, None), "slow": (200, None),
            "bad_request": (400, "http_error"), "timeout": (None, "timeout"),
        }[mode]
        assert all((a["http_status"], a["error_type"]) == expected for a in attempts), (mode, attempts)
        if mode == "slow":
            assert all(a["duration_ms"] >= 2000 for a in attempts)
    configure(client, "normal")
    attempts = wait_for(lambda: completed(source, len(pattern)), f"{name} terminal events")
    windows = assess(source, attempts)
    print(name, "attempts:", len(attempts), "windows:", [
        (str(w["window_start"]), w["attempt_count"], w["score"], w["is_anomaly"], w["isolated"]) for w in windows
    ], flush=True)
    return {"scenario": name, "source": source, "requests": requests, "attempts": attempts, "windows": windows}


def media(report):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, default=str, indent=2) + "\n", encoding="utf-8")


def main():
    with httpx.Client(timeout=6, trust_env=False) as client:
        report = {"database": "eventguard_dev", "model_version": MODEL_VERSION, "run": RUN, "scenarios": []}
        try:
            assert read("SELECT current_database() AS name")[0]["name"] == "eventguard_dev"
            for name in ("normal", "slow"):
                source = f"ml-v2-{name}"
                attempts = read(ATTEMPTS, source=source)
                if attempts:
                    record = {"scenario": f"existing-{name}", "source": source, "attempts": attempts,
                              "windows": assess(source, attempts)}
                    report["scenarios"].append(record)
                    print(record["scenario"], [(w["own_observed_attempts"], w["score"]) for w in record["windows"]], flush=True)
            configure(client, "normal")
            last = minute(db_now())
            plan = [
                ("normal1", [("normal", 1)] * 12),
                ("slow", [("slow", 1)] * 6),
                ("http400", [("bad_request", 1)] * 7),
                ("timeout", [("timeout", 3)] + [("timeout", 1)] * 4),
                ("combined", [("slow", 1), ("bad_request", 1), ("timeout", 1)] * 2),
                ("normal2", [("normal", 1)] * 12),
                ("normal3", [("normal", 1)] * 12),
            ]
            for name, pattern in plan:
                record = scenario(client, name, pattern, last)
                report["scenarios"].append(record)
                last = max(w["window_start"] for w in record["windows"])
                media(report)
            starts = sorted({w["window_start"] for r in report["scenarios"] for w in r["windows"] if w["score_id"]})
            before = read(RUN_SNAPSHOT, destination=DESTINATION, version=MODEL_VERSION, starts=starts)
            assert len(before) == len(starts)
            report["worker_restarts"] = []
            for _ in range(2):
                process = subprocess.run([sys.executable, "-c", WORKER_RESTART], capture_output=True,
                                         encoding="utf-8", timeout=50, check=True)
                assert MODEL_VERSION in process.stdout
                assert read(RUN_SNAPSHOT, destination=DESTINATION, version=MODEL_VERSION, starts=starts) == before
                report["worker_restarts"].append(process.stdout.strip())
                print(process.stdout.strip(), flush=True)
            report["snapshot"] = before
        finally:
            report["final_fault_mode"] = configure(client, "normal")
            media(report)
            print(REPORT, flush=True)
            ENGINE.dispose()


if __name__ == "__main__":
    main()
