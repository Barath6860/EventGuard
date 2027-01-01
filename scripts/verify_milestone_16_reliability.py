"""Exercise real worker interruption and HTTP faults on eventguard_test."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
import json
import os
from pathlib import Path
import subprocess
import sys
from time import sleep
from uuid import uuid4

import httpx

from source.webhook import signed_json
from sqlalchemy import text

from backend.app.database import create_database_engine
from receiver.schemas import delivery_key
from scripts.verify_phase_13a_live import ATTEMPTS, wait_for


API_PORT, RECEIVER_PORT = 8036, 8037
ORIGIN = f"http://127.0.0.1:{API_PORT}"
RECEIVER = f"http://127.0.0.1:{RECEIVER_PORT}"
DESTINATION = RECEIVER + "/demo/receive"
TERMINAL = {"DELIVERED", "FAILED"}
ROOT = Path(__file__).resolve().parents[1]


def serve(name, source):
    import uvicorn
    from sqlalchemy.orm import Session
    from starlette.responses import JSONResponse

    from backend.app.database import get_session
    from backend.app.main import app
    from receiver.main import create_app

    engine = create_database_engine("eventguard_test")

    def test_session():
        with Session(engine) as session:
            yield session

    if name == "receiver":
        app = create_app(enable_faults=True)
        injected = set()

        @app.middleware("http")
        async def controlled_status(request, next_handler):
            if request.url.path == "/demo/receive":
                event = await request.json()
                key = event.get("event_key")
                cases = {"status-502": (502, None), "status-504": (504, None),
                         "status-500": (500, None), "invalid-header": (503, "invalid")}
                if event.get("source") == source and key in cases and key not in injected:
                    injected.add(key)
                    code, header = cases[key]
                    return JSONResponse({"detail": "Milestone 16 isolated response"}, code,
                                        headers={"Retry-After": header} if header else None)
            return await next_handler(request)
    app.dependency_overrides[get_session] = test_session
    uvicorn.run(app, host="127.0.0.1", port=API_PORT if name == "api" else RECEIVER_PORT, access_log=False)


def kill(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, check=False, timeout=12)
    else:
        process.kill()
    process.wait(timeout=12)


@contextmanager
def launch(directory, name, arguments):
    with (directory / f"{name}.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen(arguments, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            kill(process)


class Experiment:
    def __init__(self, output):
        self.engine = create_database_engine("eventguard_test")
        self.source = "m16-reliability-" + uuid4().hex[:12]
        self.output = output
        self.directory = output.parent
        self.report = {"source": self.source, "destination": DESTINATION, "cases": {}}
        self.safe_to_cleanup = False
        self.client = httpx.Client(timeout=8, trust_env=False)

    def read(self, statement, **params):
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(text(statement), params).mappings()]

    def rows(self, key):
        return [row for row in self.read(ATTEMPTS, source=self.source) if row["event_key"] == key]

    def latest(self, key):
        rows = self.rows(key)
        return rows[-1] if rows else {}

    def collect(self, name, key):
        orders = self.read(
            """SELECT (SELECT count(*) FROM receiver.orders WHERE source=:source AND event_key=:key) AS orders,
                      (SELECT count(*) FROM receiver.processed_events WHERE source=:source AND event_key=:key) AS receipts""",
            source=self.source, key=key,
        )[0]
        data = {"attempts": self.rows(key), "business": orders, "idempotency_key": delivery_key(self.source, key)}
        self.report["cases"][name] = data
        self.save()
        print(name, [(row["outcome"], row["http_status"], row["error_type"]) for row in data["attempts"]],
              orders, flush=True)
        return data

    def save(self):
        self.output.write_text(json.dumps(self.report, indent=2, default=str) + "\n", encoding="utf-8")

    def post(self, address, payload):
        return self.client.post(address, json=payload)

    def submit(self, key, amount=2000, order_key=None):
        body = {"source": self.source, "event_key": key, "event_type": "payment.succeeded",
                "payload": {"order_id": self.source + "-" + (order_key or key), "amount": amount,
                            "currency": "INR", "status": "payment_success"}}
        return self.client.post(ORIGIN + "/events", **signed_json(body)), body

    def fault(self, mode="normal", key=None, retry_after=None):
        body = {"mode": mode}
        if mode != "normal":
            body.update(source=self.source, event_key=key)
        if retry_after is not None:
            body["retry_after"] = retry_after
        result = self.post(RECEIVER + "/demo/fault-mode", body)
        result.raise_for_status()
        return result.json()

    def first(self, key):
        def done():
            rows = self.rows(key)
            return rows[0] if rows and rows[0]["finished_at"] else None

        return wait_for(done, f"first {key} result", 14)

    def terminal(self, key, timeout=55):
        def done():
            row = self.latest(key)
            return row if row.get("event_status") in TERMINAL else None

        return wait_for(done, f"terminal {key}", timeout)

    def health(self, base):
        def ready():
            try:
                return self.client.get(base + "/openapi.json", timeout=0.4).status_code == 200
            except httpx.RequestError:
                return False

        wait_for(ready, f"service {base}", 20)

    def worker(self):
        return launch(self.directory, "worker", [sys.executable, "-m", "backend.worker.worker", "--workers", "1",
                      "--database", "eventguard_test", "--receiver-port", str(RECEIVER_PORT)])

    def service(self, name):
        return launch(self.directory, name, [sys.executable, "-m", "scripts.verify_milestone_16_reliability",
                      "--serve", name, "--source", self.source])

    def duplicates(self):
        accepted, body = self.submit("pending")
        replay, _ = self.submit("pending")
        conflicting, _ = self.submit("pending", amount=3000)
        assert accepted.status_code == replay.status_code == 202 and conflicting.status_code == 409
        assert accepted.json()["event_id"] == replay.json()["event_id"]
        key = delivery_key(self.source, "pending")

        def deliver(_):
            return self.client.post(DESTINATION, json=body, headers={"Idempotency-Key": key})

        assert deliver(0).status_code == 200
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(deliver, range(4)))
        assert all(item.status_code == 200 and item.json() == results[0].json() for item in results)
        self.report["duplicate_requests"] = {"intake": [202, 202, 409], "sequential_receiver": 200,
                                             "concurrent_receiver": [item.status_code for item in results]}
        rollback, _ = self.submit("order-conflict", order_key="pending")
        assert rollback.status_code == 202

    def manual(self, key):
        login_path = ROOT / ".env.auth-local" / "local-login.json"
        credentials = json.loads(login_path.read_text(encoding="utf-8"))
        login = self.client.post(ORIGIN + "/api/auth/login", json=credentials, headers={"Origin": ORIGIN})
        assert login.status_code == 200
        event_id = self.read("SELECT id FROM events WHERE source=:source AND event_key=:key",
                             source=self.source, key=key)[0]["id"]
        address = f"{ORIGIN}/events/{event_id}/retry"
        first = self.client.post(address, json={"expected_attempt_count": 5}, headers={"Origin": ORIGIN})
        assert first.status_code == 409

        def request(_):
            return self.client.post(address, json={"expected_attempt_count": 6}, headers={"Origin": ORIGIN}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(request, range(2)))
        assert sorted(results) == [202, 409]
        self.report["manual_retry"] = {"stale": first.status_code, "concurrent": results}
        assert self.terminal(key)["event_status"] == "DELIVERED"

    def run(self):
        assert self.read("SELECT current_database() AS db")[0]["db"] == "eventguard_test"
        assert not self.read("SELECT id FROM events WHERE status IN ('PENDING','IN_PROGRESS','RETRY_SCHEDULED') LIMIT 1")
        assert not self.read("SELECT id FROM metric_windows WHERE destination=:destination LIMIT 1",
                             destination=DESTINATION), "Use the isolated test destination only"
        self.directory.mkdir(parents=True, exist_ok=True)
        assert not self.output.exists()
        self.safe_to_cleanup = True
        self.save()
        with self.service("api"), self.service("receiver"):
            self.health(ORIGIN)
            self.health(RECEIVER)
            self.duplicates()
            assert self.latest("pending")["event_status"] == "PENDING"
            assert self.latest("pending")["event_attempt_count"] == 0
            with self.worker():
                assert self.terminal("pending")["event_status"] == "DELIVERED"
                assert self.collect("pending_start_and_duplicate", "pending")["business"] == {"orders": 1, "receipts": 1}
                assert self.terminal("order-conflict")["event_status"] == "FAILED"
                assert self.collect("rolled_back_order_conflict", "order-conflict")["business"] == {"orders": 0, "receipts": 0}
                for key, expected in (("status-502", 502), ("status-504", 504), ("status-500", 500),
                                      ("invalid-header", 503)):
                    assert self.submit(key)[0].status_code == 202
                    terminal = self.terminal(key)
                    assert self.first(key)["http_status"] == expected
                    assert terminal["event_status"] == ("FAILED" if expected == 500 else "DELIVERED")
                    case = self.collect(key, key)
                    assert len(case["attempts"]) == (1 if expected == 500 else 2)
                self.fault("bad_request", "permanent")
                self.submit("permanent")
                assert self.terminal("permanent")["http_status"] == 400
                assert len(self.collect("permanent", "permanent")["attempts"]) == 1

                for index in range(3):
                    key = f"temporary-{index}"
                    self.fault("unavailable", key)
                    self.submit(key)
                    assert self.first(key)["http_status"] == 503
                    self.fault()
                    assert self.terminal(key)["event_status"] == "DELIVERED"
                    self.collect(key, key)

                self.fault("unavailable", "persistent")
                self.submit("persistent")
                self.first("persistent")
                self.submit("independent")
                assert self.terminal("independent")["event_status"] == "DELIVERED"
                self.collect("other_event_during_backoff", "independent")
                assert self.terminal("persistent")["event_status"] == "FAILED"
                assert len(self.collect("six_automatic", "persistent")["attempts"]) == 6
                self.fault()
                self.manual("persistent")
                assert len(self.collect("manual_after_budget", "persistent")["attempts"]) == 7

                self.fault("rate_limit", "over_cap", 35)
                self.submit("over_cap")
                assert self.terminal("over_cap")["event_status"] == "FAILED"
                case = self.collect("retry_after_above_cap", "over_cap")
                assert len(case["attempts"]) == 1 and case["attempts"][0]["next_attempt_at"] is None

                self.fault("timeout", "precommit")
                self.submit("precommit")
                assert self.first("precommit")["error_type"] == "timeout"
                assert self.collect("precommit_first_timeout", "precommit")["business"] == {"orders": 0, "receipts": 0}
                self.fault()
                assert self.terminal("precommit")["event_status"] == "DELIVERED"
                self.collect("precommit_recovered", "precommit")

                due = format_datetime(datetime.now(UTC) + timedelta(seconds=15), usegmt=True)
                self.fault("rate_limit", "scheduled_restart", due)
                self.submit("scheduled_restart")
                first = self.first("scheduled_restart")
                assert first["http_status"] == 429 and first["next_attempt_at"]
                self.fault()
            assert self.latest("scheduled_restart")["event_status"] == "RETRY_SCHEDULED"
            with self.worker():
                assert self.terminal("scheduled_restart")["event_status"] == "DELIVERED"
                rows = self.collect("scheduled_restart_http_date", "scheduled_restart")["attempts"]
                assert rows[1]["started_at"] >= rows[0]["next_attempt_at"]

                self.fault("post_commit_timeout", "postcommit")
                self.submit("postcommit")
                assert self.first("postcommit")["error_type"] == "timeout"
                assert self.collect("postcommit_timeout", "postcommit")["business"] == {"orders": 1, "receipts": 1}
                assert self.terminal("postcommit")["event_status"] == "DELIVERED"
                self.collect("postcommit_replayed", "postcommit")

                self.fault("post_commit_timeout", "crash")
                self.submit("crash")
                wait_for(lambda: self.read("SELECT 1 FROM receiver.orders WHERE source=:source AND event_key='crash'",
                                           source=self.source), "committed crash order", 15, 0.05)
                assert self.latest("crash")["event_status"] == "IN_PROGRESS"
                self.collect("crash_before_acknowledgement", "crash")
            assert self.latest("crash")["event_status"] == "IN_PROGRESS"
            with self.worker():
                assert self.terminal("crash")["event_status"] == "DELIVERED"
                crashed = self.collect("crash_reconciled", "crash")
                assert [row["outcome"] for row in crashed["attempts"]] == ["ABANDONED", "DELIVERED"]
                assert crashed["business"] == {"orders": 1, "receipts": 1}
                self.fault()

    def run_supplemental(self):
        assert self.read("SELECT current_database() AS db")[0]["db"] == "eventguard_test"
        assert not self.read("SELECT id FROM events WHERE status IN ('PENDING','IN_PROGRESS','RETRY_SCHEDULED') LIMIT 1")
        assert not self.read("SELECT id FROM metric_windows WHERE destination=:destination LIMIT 1",
                             destination=DESTINATION)
        self.directory.mkdir(parents=True, exist_ok=True)
        assert not self.output.exists()
        self.safe_to_cleanup = True
        self.save()
        with self.service("api"), self.worker():
            self.health(ORIGIN)
            accepted, payment = self.submit("connection")
            assert accepted.status_code == 202
            first = self.first("connection")
            self.collect("receiver_offline", "connection")
            assert first["error_type"] in {"connection_error", "timeout"} and first["http_status"] is None

            with self.service("receiver"):
                self.health(RECEIVER)
                assert self.terminal("connection")["event_status"] == "DELIVERED"
                self.collect("transport_recovered", "connection")
                self.fault("rate_limit", "numeric", 4)
                self.submit("numeric")
                assert self.first("numeric")["http_status"] == 429
                self.fault()
                assert self.terminal("numeric")["event_status"] == "DELIVERED"
                rows = self.collect("numeric_retry_after", "numeric")["attempts"]
                assert rows[1]["started_at"] >= rows[0]["next_attempt_at"]
                assert (rows[0]["next_attempt_at"] - rows[0]["finished_at"]).total_seconds() >= 3.7

            with self.service("receiver"):
                self.health(RECEIVER)
                replay = self.client.post(DESTINATION, json=payment, headers={
                    "Idempotency-Key": delivery_key(self.source, "connection"),
                })
                assert replay.status_code == 200
                assert self.collect("receiver_restart_replay", "connection")["business"] == {"receipts": 1, "orders": 1}

                def fresh_minute():
                    stamp = self.read("SELECT clock_timestamp() AS now")[0]["now"]
                    return stamp.replace(second=0, microsecond=0) if 1 <= stamp.second <= 8 else None

                start = wait_for(fresh_minute, "minute for restart telemetry", 75, 0.25)
                for index in range(6):
                    key = f"slow-restart-{index}"
                    self.fault("slow", key)
                    self.submit(key)
                    assert self.terminal(key)["http_status"] == 200
                    self.collect(key, key)
                self.fault()

                def scoring():
                    rows = self.read(
                        """SELECT s.id, s.model_version, s.score, s.threshold, s.scored_at, a.first_detected_at,
                                  a.active, w.attempt_count, w.revision
                           FROM metric_windows w JOIN anomaly_scores s ON s.window_id=w.id
                           LEFT JOIN anomaly_alerts a ON a.score_id=s.id
                           WHERE w.destination=:destination AND w.window_start=:start
                           ORDER BY s.model_version""",
                        destination=DESTINATION, start=start,
                    )
                    return rows if rows and any(row["active"] for row in rows) else None

                before = wait_for(scoring, "persisted slow-window score and alert", 85, 0.5)
        with self.worker():
            sleep(12)
            after = scoring()
        assert before == after and len(after) == 1
        self.report["restart_score_and_alert"] = {"before": before, "after": after}
        self.save()
        print("Worker restart preserved score and alert", before[0]["id"], flush=True)

    def cleanup(self):
        with self.engine.begin() as connection:
            params = {"source": self.source, "destination": DESTINATION}
            for statement in (
                "DELETE FROM anomaly_alerts WHERE score_id IN (SELECT s.id FROM anomaly_scores s JOIN metric_windows w ON w.id = s.window_id WHERE w.destination=:destination)",
                "DELETE FROM anomaly_scores WHERE window_id IN (SELECT id FROM metric_windows WHERE destination=:destination)",
                "DELETE FROM metric_windows WHERE destination=:destination",
                "DELETE FROM delivery_attempts WHERE event_id IN (SELECT id FROM events WHERE source=:source)",
                "DELETE FROM receiver.orders WHERE source=:source",
                "DELETE FROM receiver.processed_events WHERE source=:source",
                "DELETE FROM events WHERE source=:source",
            ):
                connection.execute(text(statement), params)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", choices=["api", "receiver"])
    parser.add_argument("--source")
    parser.add_argument("--supplemental", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.serve:
        serve(args.serve, args.source)
        return
    if args.output is None:
        parser.error("--output is required")
    experiment = Experiment(args.output)
    try:
        if args.supplemental:
            experiment.run_supplemental()
        else:
            experiment.run()
    finally:
        try:
            if experiment.safe_to_cleanup:
                experiment.cleanup()
        finally:
            experiment.client.close()
            experiment.engine.dispose()


if __name__ == "__main__":
    main()
