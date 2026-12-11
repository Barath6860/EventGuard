"""Collect live workloads and frozen-model evidence through the existing local services."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from time import perf_counter, sleep
from uuid import uuid4

import httpx

from scripts import verify_phase_13a_live as live


PLAN = (
    ("normal_low", 6, 1), ("slow", 6, 1), ("normal_medium", 20, 4),
    ("timeout", 5, 1), ("normal_high", 40, 8), ("http400", 7, 1), ("combined", 6, 1),
) * 2 + (("sparse_control", 3, 1),)
EXPECTED = {
    "normal": (200, None), "slow": (200, None),
    "bad_request": (400, "http_error"), "timeout": (None, "timeout"),
}
BACKLOG = """
SELECT status, count(*) AS count FROM events WHERE source = :source GROUP BY status
"""
BUSINESS = """
SELECT (SELECT count(*) FROM receiver.orders WHERE source = :source) AS orders,
       (SELECT count(*) FROM receiver.processed_events WHERE source = :source) AS receipts
"""


def read_queue(source, started):
    counts = {row["status"]: row["count"] for row in live.read(BACKLOG, source=source)}
    return {
        "elapsed_s": round(perf_counter() - started, 3),
        "pending": counts.get("PENDING", 0),
        "in_progress": counts.get("IN_PROGRESS", 0),
        "scheduled": counts.get("RETRY_SCHEDULED", 0),
        "delivered": counts.get("DELIVERED", 0),
        "failed": counts.get("FAILED", 0),
    }


def send_timed(client, source, key):
    started = perf_counter()
    request = live.submit(client, source, key)
    request["response_clock"] = perf_counter()
    request["intake_ms"] = round((request["response_clock"] - started) * 1000, 3)
    return request


def normal_batch(client, source, count, concurrency):
    started = perf_counter()
    backlog = []
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(send_timed, client, source, f"{source}-{index:02}")
                   for index in range(count)]
        while not all(future.done() for future in futures):
            backlog.append(read_queue(source, started))
            sleep(0.08)
        requests = [future.result() for future in futures]
    accepted_seconds = max(item["response_clock"] for item in requests) - started
    attempts = None
    for _ in range(200):
        backlog.append(read_queue(source, started))
        attempts = live.completed(source, count)
        if attempts:
            break
        sleep(0.1)
    if not attempts:
        raise RuntimeError(f"Normal batch {source} did not complete")
    return requests, attempts, backlog, accepted_seconds


def modes(name, count):
    if name == "combined":
        return ("slow", "bad_request", "timeout") * 2
    return ({"slow": "slow", "http400": "bad_request", "timeout": "timeout"}[name],) * count


def fault_batch(client, source, scenario, count):
    requests = []
    for index, mode in enumerate(modes(scenario, count)):
        key = f"{source}-{index:02}"
        command = live.configure(client, mode, source, key)
        onset = live.db_now()
        request = send_timed(client, source, key)
        requests.append({**request, "fault": command, "onset": onset})
        first, = live.wait_for(lambda: live.first_attempts(source, key, 1), f"{source}/{key}", 18)
        assert (first["http_status"], first["error_type"]) == EXPECTED[mode], first
        if mode == "slow":
            assert first["duration_ms"] >= 1900
        live.configure(client, "normal")
    completed = live.wait_for(lambda: live.completed(source, count), f"{source} terminal", 45)
    return requests, completed


def collect(path):
    assert live.read("SELECT current_database() AS name")[0]["name"] == "eventguard_dev"
    if path.exists():
        raise FileExistsError(path)
    report = {"workloads": PLAN, "cases": []}
    run = uuid4().hex[:10]
    last = live.minute(live.db_now()) - timedelta(minutes=1)
    with httpx.Client(timeout=8, trust_env=False) as client:
        try:
            live.configure(client, "normal")
            for index, (scenario, count, concurrency) in enumerate(PLAN, 1):
                start = live.new_slot(last)
                source = f"m16-{run}-{index:02}-{scenario}"
                expected = scenario in {"slow", "http400", "timeout", "combined"}
                print(f"{index}/{len(PLAN)} {scenario} {count} at {start.isoformat()} source={source}", flush=True)
                if expected:
                    requests, attempts = fault_batch(client, source, scenario, count)
                    backlog, intake_seconds = [], None
                else:
                    requests, attempts, backlog, intake_seconds = normal_batch(client, source, count, concurrency)
                    assert all(a["http_status"] == 200 and a["attempt_no"] == 1 for a in attempts), attempts
                orders = live.read(BUSINESS, source=source)[0]
                delivered = sum(attempt["event_status"] == "DELIVERED" and attempt["outcome"] == "DELIVERED"
                                for attempt in attempts)
                assert orders["orders"] == orders["receipts"] == delivered
                report["cases"].append({
                    "scenario": scenario, "source": source, "concurrency": concurrency,
                    "expected_anomaly": expected, "planned_start": start, "requests": requests,
                    "attempts": attempts, "business": orders, "backlog": backlog,
                    "acceptance_seconds": intake_seconds,
                })
                last = max(live.minute(item["finished_at"]) for item in attempts)
                live_json(path, report)
        finally:
            live.configure(client, "normal")
        # Score evidence is queried separately so database read time cannot consume the next slot.
        for case in report["cases"]:
            case["windows"] = live.assess(case["source"], case["attempts"])
            print(case["source"], [(row["attempt_count"], row["score"], row["isolated"]) for row in case["windows"]],
                  flush=True)
            live_json(path, report)



def mixed_load(path):
    if path.exists():
        raise FileExistsError(path)
    run = "m16-mixed-" + uuid4().hex[:10]
    key = run + "-fault"
    with httpx.Client(timeout=8, trust_env=False) as client:
        try:
            response = client.post(live.FAULT_CONTROL, json={
                "mode": "rate_limit", "source": run + "-retry", "event_key": key, "retry_after": 10,
            })
            response.raise_for_status()
            failed_request = send_timed(client, run + "-retry", key)
            first, = live.wait_for(lambda: live.first_attempts(run + "-retry", key, 1), "rate-limit result", 12)
            assert first["http_status"] == 429 and first["next_attempt_at"]
            live.configure(client, "normal")
            requests, normal, backlog, acceptance = normal_batch(client, run + "-normal", 20, 4)
            assert all(row["event_status"] == "DELIVERED" and row["attempt_no"] == 1 for row in normal)
            retry = live.wait_for(lambda: live.completed(run + "-retry", 1), "mixed-load retry", 25)
            assert [row["http_status"] for row in retry] == [429, 200]
            assert retry[1]["started_at"] >= first["next_attempt_at"]
            orders = live.read(BUSINESS, source=run + "-normal")[0]
            assert orders == {"orders": 20, "receipts": 20}
            before_due = sum(row["finished_at"] < first["next_attempt_at"] for row in normal)
            live_json(path, {
                "run": run, "requests": requests, "faulted_request": failed_request, "normal_attempts": normal,
                "retried_attempts": retry, "business": orders, "queue": backlog,
                "acceptance_seconds": acceptance, "normal_completed_before_due": before_due,
            })
            print(f"Mixed load: {before_due}/20 normal delivered before the retried payment was due.", flush=True)
        finally:
            live.configure(client, "normal")

def live_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mixed-load", action="store_true")
    args = parser.parse_args()
    if args.mixed_load:
        mixed_load(args.output)
    else:
        collect(args.output)
