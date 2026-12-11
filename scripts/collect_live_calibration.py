"""Collect independent live EventGuard runs; the holdout has a separate output file."""

import argparse
import json
from collections import Counter
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import text

from backend.ml.metrics import FEATURE_COLUMNS
from scripts import verify_phase_13a_live as demo


PLANS = {
    "train": (
        ("normal_low", 6), ("normal_medium", 15), ("normal_high", 29),
        ("normal_low", 9), ("normal_medium_recovery", 18), ("normal_high_recovery", 34),
    ),
    "validation": (
        ("normal_low", 7), ("normal_medium_recovery", 16), ("normal_high", 32),
        ("slow", 6), ("http400", 7), ("timeout", 4), ("combined", 6),
    ),
    "test": (
        ("normal_medium", 20), ("slow", 7), ("normal_low", 8), ("timeout", 5),
        ("normal_high_recovery", 37), ("http400", 8), ("combined", 6),
    ),
}
LAB_NORMAL_P95_LIMIT_MS = 1500


def expected_modes(scenario, count):
    if scenario.startswith("normal"):
        return ["unavailable"] + ["normal"] * (count - 1) if scenario.endswith("recovery") else ["normal"] * count
    if scenario == "combined":
        return ["slow", "bad_request", "timeout"] * 2
    return [{"slow": "slow", "http400": "bad_request", "timeout": "timeout"}[scenario]] * count


def collect_case(client, split, batch, case, count, last):
    start = demo.new_slot(last)
    source = f"ml-v3-{batch}-{split}-{case}-{start:%H%M}"
    print(f"{split}: {case} ({count}) starting {start.isoformat()}", flush=True)
    requests = []
    for number, mode in enumerate(expected_modes(case, count), 1):
        key = f"{batch}-{split}-{case}-{start:%H%M}-{number}"
        fault = demo.configure(client, mode, source, key) if mode != "normal" else None
        requests.append({"mode": mode, "fault": fault, **demo.submit(client, source, key)})
        if fault is not None:
            demo.wait_for(lambda: demo.first_attempts(source, key, 1), f"{key} first attempt", 19)
            demo.configure(client, "normal")

    attempts = demo.wait_for(lambda: demo.completed(source, count), f"{source} completion", 54)
    windows = demo.assess(source, attempts)
    decisions = {row["request"]["event_key"]: row["mode"] for row in requests}
    originals = {attempt["event_key"]: attempt for attempt in attempts if attempt["attempt_no"] == 1}
    expected = {
        "normal": (200, None), "unavailable": (503, "http_error"), "slow": (200, None),
        "bad_request": (400, "http_error"), "timeout": (None, "timeout"),
    }
    if not all(
        (a["http_status"], a["error_type"]) == expected[decisions[key]]
        and (decisions[key] != "slow" or a["duration_ms"] >= 2000)
        for key, a in originals.items()
    ):
        raise RuntimeError(f"Unexpected first outcome in {source}")

    closed = [w for w in windows if w["attempt_count"] >= 5 and w["isolated"]]
    if len(windows) != 1 or len(closed) != 1:
        raise RuntimeError(f"Independent run spilled into another minute in {source}")
    window, = closed
    normal = case.startswith("normal")
    if normal and (
        window["p95_latency_ms"] > LAB_NORMAL_P95_LIMIT_MS or window["timeout_rate"] != 0
        or window["error_rate"] > 0.15 or any(a["event_status"] != "DELIVERED" for a in attempts)
    ):
        raise RuntimeError(f"Normal label failed its declared local service criteria in {source}: "
                           f"P95={window['p95_latency_ms']} ms, error={window['error_rate']}")
    frequencies = dict(Counter(str(a["http_status"]) if a["http_status"] else a["error_type"] for a in attempts))
    print(f"{split}: {case}, {[window[k] for k in FEATURE_COLUMNS]}, HTTP outcomes={frequencies}", flush=True)
    return {
        "run_id": source, "split": split, "scenario": case, "is_anomaly": not normal,
        "window_start": window["window_start"], "window_end": window["window_end"],
        "features": [window[k] for k in FEATURE_COLUMNS], "destination": demo.DESTINATION,
        "window_id": window["window_id"], "window_revision": window["revision"],
        "historical_v2": {k: window[k] for k in ("score", "threshold", "is_anomaly", "alert_active")},
        "requests": requests, "attempts": attempts,
    }, window["window_start"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--splits", nargs="+", choices=PLANS, required=True)
    args = parser.parse_args()
    delta = demo.read("SELECT current_database() AS name")[0]["name"]
    if delta != "eventguard_dev":
        raise RuntimeError("Expected eventguard_dev")
    args.directory.mkdir(parents=True, exist_ok=True)
    batch = uuid4().hex[:10]
    with httpx.Client(timeout=8, trust_env=False) as client:
        demo.configure(client, "normal")
        last = demo.minute(demo.db_now()) - demo.timedelta(minutes=1)
        try:
            for split in args.splits:
                path = args.directory / f"{split}.json"
                if path.exists():
                    raise FileExistsError(path)
                rows = []
                for case, count in PLANS[split]:
                    row, last = collect_case(client, split, batch, case, count, last)
                    rows.append(row)
                    path.write_text(json.dumps(rows, default=str, indent=2) + "\n", encoding="utf-8")
                print(f"Finished independent {split} runs: {path}", flush=True)
        finally:
            demo.configure(client, "normal")
            demo.ENGINE.dispose()


if __name__ == "__main__":
    main()
