"""Compare a fixed receiver interruption on an isolated local Docker stack."""

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

from source.webhook import load_key, secret_path, signed_json


def capture(project, compose_dir, port, count, outage_seconds, database_is_gated):
    if not project.startswith("eventguard-circuit-compare-"):
        raise ValueError("Use a dedicated eventguard-circuit-compare-* project.")

    def compose(*args):
        return subprocess.check_output(["docker", "compose", "-p", project, *args],
                                       cwd=compose_dir, text=True).strip()

    def sql(query):
        return compose("exec", "-T", "postgres", "psql", "-U", "eventguard", "-d",
                       "eventguard_docker", "-Atc", query)

    def rows(source):
        # source is constructed internally using a fixed prefix and UUID.
        return json.loads(sql(f"""
            SELECT coalesce(json_agg(row_to_json(data) ORDER BY data.event_key), '[]') FROM (
                SELECT e.id, e.event_key, e.status, e.created_at, e.attempt_count,
                       (SELECT count(*) FROM receiver.orders o
                        WHERE o.source=e.source AND o.event_key=e.event_key) AS orders,
                       (SELECT count(*) FROM receiver.processed_events p
                        WHERE p.source=e.source AND p.event_key=e.event_key) AS receipts,
                       (SELECT json_agg(a ORDER BY a.attempt_no) FROM delivery_attempts a
                        WHERE a.event_id=e.id) AS attempts
                FROM events e WHERE e.source='{source}'
            ) data;
        """))

    def await_terminal(source, expected):
        deadline = time.monotonic() + 105
        while time.monotonic() < deadline:
            items = rows(source)
            if len(items) == expected and all(row["status"] in ("DELIVERED", "FAILED") for row in items):
                return items
            time.sleep(.5)
        raise RuntimeError("Events did not reach a terminal status within the observation deadline.")

    def send(client, source, number):
        key = f"payment-{number:02d}"
        event = {"source": source, "event_key": key, "event_type": "payment.succeeded", "payload": {
            "order_id": f"{source}-{key}", "amount": 1500, "currency": "INR", "status": "payment_success",
        }}
        response = client.post("/api/events", **signed_json(event, key=load_key(secret_path(docker=True))))
        if response.status_code != 202:
            raise RuntimeError(f"Intake returned {response.status_code}")
        return {"request": event, "response": response.json(), "status": response.status_code}

    source = f"circuit-comparison-{uuid4().hex}"
    warm_source = f"warm-{uuid4().hex}"
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False) as client:
        send(client, warm_source, 1)
        warm, = await_terminal(warm_source, 1)
        assert warm["status"] == "DELIVERED"
        compose("stop", "--timeout", "3", "receiver")
        outage_at = datetime.now(UTC)
        end = time.monotonic() + outage_seconds
        try:
            submissions = [send(client, source, i + 1) for i in range(count)]
            time.sleep(max(0, end - time.monotonic() - 2))
            sampled_at = datetime.now(UTC)
            during = rows(source)
            circuit = None
            if database_is_gated:
                circuit = json.loads(sql("SELECT row_to_json(c) FROM (SELECT state, failure_count, "
                                         "next_probe_at FROM destination_circuits WHERE destination_id="
                                         "'order-confirmation') c"))
            time.sleep(max(0, end - time.monotonic()))
        finally:
            restart_requested_at = datetime.now(UTC)
            compose("start", "receiver")
        restarted_at = datetime.now(UTC)
        final_rows = await_terminal(source, count)

    actual = [a for item in final_rows for a in item["attempts"] or [] if a["outcome"] in ("DELIVERED", "FAILED")]
    successes = [a for a in actual if a["outcome"] == "DELIVERED"]
    completed = [datetime.fromisoformat(a["finished_at"]) for a in successes]
    origin = datetime.fromisoformat(min(row["created_at"] for row in final_rows))
    blocked = [row["id"] for row in during if row["status"] in ("PENDING", "RETRY_SCHEDULED")
               and (not row["attempts"] or (row["attempts"][-1]["next_attempt_at"] and datetime.fromisoformat(row["attempts"][-1]["next_attempt_at"]) <= sampled_at))]
    return {
        "project": project, "gated": database_is_gated, "submitted": count, "configured_outage_seconds": outage_seconds,
        "outage_at": outage_at, "restart_requested_at": restart_requested_at, "restart_returned_at": restarted_at,
        "measured_outage_to_restart_request_s": (restart_requested_at - outage_at).total_seconds(),
        "source": source, "submissions": submissions, "during_outage": during, "during_circuit": circuit,
        "sample_at": sampled_at,
        "accepted": len(final_rows), "actual_attempts": len(actual),
        "failures": len(actual) - len(successes), "successes": len(successes),
        "failed_events": sum(row["status"] == "FAILED" for row in final_rows),
        "deferred_at_sample": blocked if circuit and circuit["state"] == "OPEN" else [],
        "first_delivery_after_restart_request_s": (min(completed) - restart_requested_at).total_seconds() if completed else None,
        "all_deliveries_after_restart_request_s": (max(completed) - restart_requested_at).total_seconds() if completed else None,
        "batch_completion_s": (max(completed) - origin).total_seconds() if completed else None,
        "orders": sum(row["orders"] for row in final_rows), "receipts": sum(row["receipts"] for row in final_rows),
        "duplicate_orders": sum(max(0, row["orders"] - 1) for row in final_rows),
        "duplicate_receipts": sum(max(0, row["receipts"] - 1) for row in final_rows),
        "final_rows": final_rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("compose_dir", type=Path)
    parser.add_argument("port", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gated", action="store_true")
    parser.add_argument("--count", type=int, default=8, choices=range(2, 17))
    parser.add_argument("--outage-seconds", type=int, default=12, choices=range(5, 31))
    args = parser.parse_args()
    result = capture(args.project, args.compose_dir, args.port, args.count, args.outage_seconds, args.gated)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, default=str, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("gated", "accepted", "actual_attempts", "failures",
                                                  "successes", "batch_completion_s", "orders", "receipts")}))


if __name__ == "__main__":
    main()
