"""Publish only selected fields from committed synthetic Testing Lab evidence."""
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = (
    ("milestone-17d-evidence/default-recheck", "Default breaker recheck"),
    ("milestone-17d-evidence/default", "Default breaker"),
    ("milestone-17d-evidence/telemetry", "Isolated telemetry rehearsal"),
    ("milestone-17d-evidence/legacy", "Isolated legacy higher-threshold breaker"),
    ("milestone-17-evidence/docker-lab", "Docker operator Lab"),
)
ATTEMPT_FIELDS = (
    "attempt_no", "started_at", "finished_at", "duration_ms", "http_status", "outcome",
    "error_type", "next_attempt_at", "retry_not_before", "is_manual", "retryable",
    "circuit_generation", "is_circuit_probe",
)
WINDOW_FIELDS = (
    "window_start", "window_end", "attempt_count", "error_rate", "timeout_rate",
    "p95_latency_ms", "retry_rate", "abandoned_count", "other_attempts", "eligible",
)
TOTAL_FIELDS = (
    "submitted", "accepted", "unique_events", "delivered", "failed", "pending",
    "attempts", "automatic_retries", "manual_retries", "confirmed_orders",
    "receipts", "median_ms", "p95_ms",
)
OBSERVATION_FIELDS = frozenset({
    "state", "generation", "failure_count", "status", "attempts", "attempt_count",
    "duration_ms", "orders", "receipts", "actual", "expected", "http_status",
    "count", "retryable", "eligible", "is_anomaly", "active", "delay_ms",
    "hold", "next_attempt_at", "retry_starts", "completions", "threshold", "score",
    "circuit_generation", "is_circuit_probe", "retry_after", "retry_not_before",
})
OBSERVATION_TEXT = re.compile(
    r"(?:CLOSED|OPEN|HALF_OPEN|DELIVERED|FAILED|PENDING|IN_PROGRESS|RETRY_SCHEDULED|ABANDONED"
    r"|timeout|connection_error|transport_error|http_error|lease_expired|in progress"
    r"|\d{4}-\d\d-\d\dT[0-9:.+Z-]{8,30})"
)


def fields(row, keys):
    return {key: row[key] for key in keys if key in row}


def public_observation(value, depth=0):
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if isinstance(value, str) and OBSERVATION_TEXT.fullmatch(value):
        return value
    if depth < 3 and isinstance(value, list):
        return [item for value in value[:16] if (item := public_observation(value, depth + 1)) is not None]
    if depth < 3 and isinstance(value, dict):
        return {key: public_observation(item, depth + 1)
                for key, item in value.items() if key in OBSERVATION_FIELDS}
    return None


def public_run(name, raw, profile):
    events = []
    order_aliases = {}
    key_aliases = {}
    for number, row in enumerate(raw["events"], 1):
        event = fields(row, ("status", "attempt_count", "created_at", "manual_retry_count",
                             "confirmed_orders", "lease_until", "next_attempt_at", "retry_not_before"))
        receipt = row.get("receipt")
        event.update(id=f"event-{number}", event_key=f"Payment {number}",
                     order_id=f"order-{order_aliases.setdefault(row['order_id'], len(order_aliases) + 1)}",
                     idempotency_key=f"stable-key-{key_aliases.setdefault(row['idempotency_key'], len(key_aliases) + 1)}",
                     receipt=fields(receipt, ("processed_at",)) if receipt else None,
                     attempts=[fields(attempt, ATTEMPT_FIELDS) for attempt in row["attempts"]])
        events.append(event)
    windows = []
    for index, row in enumerate(raw["windows"], 1):
        window = fields(row, WINDOW_FIELDS)
        score, alert = row.get("anomaly_score"), row.get("alert")
        window.update(id=f"window-{index}", anomaly_score=fields(
            score, ("score", "threshold", "model_version", "is_anomaly", "scored_at")
        ) if score else None, alert=fields(alert, ("active", "detected_at", "delay_ms")) | {
            "id": f"alert-{index}"
        } if alert else None)
        windows.append(window)

    def responses(entries):
        return [{"status": entry["status"]} for entry in entries]

    return {
        **fields(raw, ("started_at", "finished_at", "status")),
        "id": name, "options": fields(raw["options"], ("group", "case")), "profile": profile,
        "events": events, "windows": windows, "summary": fields(raw["summary"], TOTAL_FIELDS),
        "submissions": responses(raw["submissions"]), "probe": responses(raw["probe"]), "snapshots": {},
        "checks": [{"expected": check["expected"], "passed": check["passed"],
                    "observed": public_observation(check.get("observed"))} for check in raw["checks"]],
    }


def main():
    runs = {}
    for directory, profile in EVIDENCE:
        path = ROOT / "docs" / directory / "chrome-results.json"
        for name, row in json.loads(path.read_text(encoding="utf-8-sig"))["results"].items():
            if "options" in row and name not in runs:
                runs[name] = public_run(name, row, profile)
    target = ROOT / "frontend/src/data/recruiter-evidence.json"
    target.write_text(json.dumps(runs, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                      encoding="utf-8", newline="\n")
    print(f"Exported {len(runs)} recorded scenarios ({target.stat().st_size} bytes).")


if __name__ == "__main__":
    main()
