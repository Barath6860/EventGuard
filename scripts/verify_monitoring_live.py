"""Verify the five monitoring/retry endpoints in the running EventGuard dev stack."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import httpx

from backend.ml.metrics import FEATURE_COLUMNS
from receiver.schemas import delivery_key
from scripts import verify_phase_13a_live as demo


BASE = "http://127.0.0.1:8000"
RECEIVER = "http://127.0.0.1:8001"
MODEL = "if-v2-d98e52d236ac428c"


def post_retry(client, event_id, attempt_count):
    return client.post(f"{BASE}/events/{event_id}/retry", json={"expected_attempt_count": attempt_count})


def detail(client, event_id):
    response = client.get(f"{BASE}/events/{event_id}")
    response.raise_for_status()
    return response.json()


def finished(client, event_id, attempts, status):
    value = detail(client, event_id)
    return value if value["attempt_count"] == attempts and value["status"] == status else None


def one_winning_schedule(event_id, attempt_count):
    barrier = Barrier(2)

    def submit():
        with httpx.Client(timeout=8, trust_env=False) as client:
            barrier.wait(timeout=5)
            response = post_retry(client, event_id, attempt_count)
            return {"status": response.status_code, "body": response.json()}

    with ThreadPoolExecutor(max_workers=2) as executor:
        replies = [executor.submit(submit), executor.submit(submit)]
        results = [future.result(timeout=12) for future in replies]
    assert sorted(reply["status"] for reply in results) == [202, 409]
    return results


def read_monitoring(client, performance):
    healthy, *rest = performance
    terminal_error = next(row for row in rest if row["scenario"] == "http400")
    history_id = terminal_error["requests"][0]["response"]["event_id"]
    assert post_retry(client, history_id, 1).status_code == 409

    params = {"source": healthy["run_id"], "status": "DELIVERED", "limit": 2}
    first = client.get(f"{BASE}/events", params=params)
    second = client.get(f"{BASE}/events", params={**params, "offset": 2})
    assert first.status_code == second.status_code == 200
    assert first.json()["has_more"] and len(first.json()["items"]) == len(second.json()["items"]) == 2
    first_ids = {row["id"] for row in first.json()["items"]}
    assert first_ids.isdisjoint(row["id"] for row in second.json()["items"])
    event = detail(client, first.json()["items"][0]["id"])
    assert event["attempts"][0]["http_status"] == 200 and "payload" not in event
    assert client.get(f"{BASE}/events/{uuid4()}").status_code == 404
    assert client.get(f"{BASE}/events?limit=101").status_code == 422
    assert client.get(f"{BASE}/events/not-a-uuid").status_code == 422

    params = {"destination": demo.DESTINATION, "model_version": MODEL, "limit": 100}
    metric_response = client.get(f"{BASE}/metrics", params=params)
    metric_response.raise_for_status()
    metrics = {row["id"]: row for row in metric_response.json()["items"]}
    for test in performance:
        row = metrics[test["window_id"]]
        assert row["eligible"] and row["anomaly_score"]["model_version"] == MODEL
        assert row["anomaly_score"]["score"] == test["historical_v2"]["score"]
    alerts_response = client.get(f"{BASE}/alerts", params={**params, "active": "true"})
    alerts_response.raise_for_status()
    alerts = {row["window_id"]: row for row in alerts_response.json()["items"]}
    for test in performance:
        if test["historical_v2"]["alert_active"]:
            alert = alerts[test["window_id"]]
            assert alert["active"] and alert["threshold"] == demo.THRESHOLD
            assert all(alert["evidence"][name] == value for name, value in zip(FEATURE_COLUMNS, test["features"], strict=True))
    older = client.get(f"{BASE}/alerts", params={"model_version": "if-3eed57f24e1005ca", "limit": 2})
    older.raise_for_status()
    historic_count = demo.read("""
        SELECT count(*) FROM public.anomaly_alerts a JOIN public.anomaly_scores s ON s.id = a.score_id
        WHERE s.model_version = 'if-3eed57f24e1005ca'
    """)[0]["count"]
    assert len(older.json()["items"]) == min(2, historic_count)
    first_new = min(datetime.fromisoformat(test["window_start"]) for test in performance)
    historical = [row for row in alerts.values() if datetime.fromisoformat(row["window_start"]) < first_new]
    assert historical and all(row["model_version"] == MODEL for row in historical)
    return {"paged_statuses": [first.status_code, second.status_code], "example_detail": event,
            "matching_metric_windows": len(performance), "matching_phase_13a_alerts": sum(
                test["window_id"] in alerts for test in performance
            ), "historical_phase_13a_alerts": len(historical), "historical_milestone_12_alerts": historic_count,
            "unretryable_http_400": 409, "unknown_event": 404, "invalid_input": 422}


def exercise_retries(client, report):
    source = f"monitoring-live-{uuid4().hex[:12]}"
    report["source"] = source
    key = source + "-hold"
    fault = {"mode": "rate_limit", "source": source, "event_key": key, "retry_after": 35}
    configured = client.post(demo.FAULT_CONTROL, json=fault)
    configured.raise_for_status()
    hold = demo.submit(client, source, key)
    hold_id = hold["response"]["event_id"]
    failed = demo.wait_for(lambda: finished(client, hold_id, 1, "FAILED"), "held HTTP 429")
    assert failed["attempts"][0]["http_status"] == 429 and failed["retry_not_before"]
    rejected = post_retry(client, hold_id, 1)
    assert rejected.status_code == 409 and "Retry-After" in rejected.json()["detail"]
    report["held"] = {"request": hold, "fault": fault, "first_failure": failed, "hold_status": rejected.status_code}
    report["unknown_retry"] = post_retry(client, str(uuid4()), 1).status_code
    assert report["unknown_retry"] == 404

    key = source + "-exhaust"
    fault = demo.configure(client, "unavailable", source, key)
    exhausted = demo.submit(client, source, key)
    exhausted_id = exhausted["response"]["event_id"]
    six = demo.wait_for(lambda: finished(client, exhausted_id, 6, "FAILED"), "six automatic attempts", 75, 0.5)
    assert [attempt["attempt_no"] for attempt in six["attempts"]] == list(range(1, 7))
    assert all(a["http_status"] == 503 and not a["is_manual"] for a in six["attempts"])
    for count in (6, 7):
        assert post_retry(client, exhausted_id, count).status_code == 202
        final = demo.wait_for(lambda: finished(client, exhausted_id, count + 1, "FAILED"), f"manual attempt {count + 1}")
    limit = post_retry(client, exhausted_id, 8)
    assert limit.status_code == 409 and "budget" in limit.json()["detail"]
    assert final["manual_retry_count"] == 2 and final["next_attempt_at"] is None
    assert [a["is_manual"] for a in final["attempts"]] == [False] * 6 + [True, True]
    report["budget"] = {"request": exhausted, "fault": fault, "final": final, "ninth_rejected": 409}
    demo.configure(client, "normal")

    earliest = datetime.fromisoformat(failed["retry_not_before"])
    demo.wait_for(lambda: demo.db_now() >= earliest, "expiration of Retry-After hold", 40)
    concurrent = one_winning_schedule(hold_id, 1)
    recovered = demo.wait_for(lambda: finished(client, hold_id, 2, "DELIVERED"), "manual recovery")
    manual = recovered["attempts"][1]
    assert manual["is_manual"] and manual["http_status"] == 200
    assert datetime.fromisoformat(manual["started_at"]) >= earliest
    assert post_retry(client, hold_id, 2).status_code == 409
    payload = hold["request"]
    replay = client.post(f"{RECEIVER}/demo/receive", json=payload, headers={
        "Idempotency-Key": delivery_key(source, payload["event_key"]),
    })
    assert replay.status_code == 200 and replay.json()["order_id"] == payload["payload"]["order_id"]
    proof = demo.read("""
        SELECT (SELECT count(*) FROM receiver.orders WHERE source=:source AND event_key=:key) AS orders,
               (SELECT count(*) FROM receiver.processed_events WHERE source=:source AND event_key=:key) AS receipts
    """, source=source, key=payload["event_key"])
    assert proof == [{"orders": 1, "receipts": 1}]
    report["held"].update({"concurrent_responses": concurrent, "recovered": recovered,
                           "receiver_replay_status": replay.status_code, "receiver_records": proof[0]})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    performance = json.loads((args.directory / "test.json").read_text(encoding="utf-8"))
    report = {}
    with httpx.Client(timeout=8, trust_env=False) as client:
        try:
            report["monitoring"] = read_monitoring(client, performance)
            print("Live monitoring reads, filters, alert evidence and error responses passed.", flush=True)
            exercise_retries(client, report)
            print("Live Retry-After, 6+2 budget, concurrent manual retry and duplicate-safe recovery passed.", flush=True)
        finally:
            report["receiver_reset"] = demo.configure(client, "normal")
            (args.directory / "monitoring.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            demo.ENGINE.dispose()


if __name__ == "__main__":
    main()
