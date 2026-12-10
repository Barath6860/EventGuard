import argparse
import csv
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

from backend.ml.metrics import AttemptObservation, FEATURE_COLUMNS, WINDOW_LENGTH, summarize_window


WINDOWS_PER_RUN = 12
NORMAL_WINDOWS_BEFORE_FAULT = 3
ROW_KEY = ("run_id", "window_start")
SPLITS = ("train", "validation", "test")


@dataclass(frozen=True)
class TrafficProfile:
    latency_ms: tuple[int, int]
    failure_rate: float
    timeout_rate: float
    retry_rate: float


PROFILES = {
    "normal": TrafficProfile((80, 250), 0.03, 0.01, 0.03),
    "high_latency_success": TrafficProfile((1200, 3100), 0, 0, 0),
    "failure_spike": TrafficProfile((80, 320), 0.55, 0.01, 0.18),
    "timeout_spike": TrafficProfile((90, 300), 0.03, 0.43, 0.20),
    "combined": TrafficProfile((1100, 3400), 0.30, 0.32, 0.25),
}


def simulate_window(rng: Random, profile: TrafficProfile) -> list[AttemptObservation]:
    attempts = []
    for _ in range(rng.randint(20, 45)):
        attempt_no = 2 if rng.random() < profile.retry_rate else 1
        outcome = rng.random()
        if outcome < profile.timeout_rate:
            attempts.append(AttemptObservation(attempt_no, "FAILED", rng.randint(5000, 5500), None, "timeout"))
        elif outcome < profile.timeout_rate + profile.failure_rate:
            attempts.append(AttemptObservation(attempt_no, "FAILED", rng.randint(*profile.latency_ms), 503, "http_error"))
        else:
            attempts.append(AttemptObservation(attempt_no, "DELIVERED", rng.randint(*profile.latency_ms), 200, None))
    return attempts


def dataset_rows(split: str, seed: int):
    scenarios = ("normal",) if split == "train" else tuple(PROFILES)
    runs_per_scenario = 6 if split == "train" else 3
    first_day = datetime(2025, 1, 1, tzinfo=UTC) + timedelta(days=30 * SPLITS.index(split))
    for scenario_index, run_scenario in enumerate(scenarios):
        for run in range(runs_per_scenario):
            run_id = f"{split}-{run_scenario}-{run + 1}"
            rng = Random(f"{seed}:{run_id}")
            start = first_day + timedelta(days=scenario_index * runs_per_scenario + run)
            for number in range(WINDOWS_PER_RUN):
                scenario = "normal" if number < NORMAL_WINDOWS_BEFORE_FAULT else run_scenario
                metrics = summarize_window(simulate_window(rng, PROFILES[scenario]))
                key = {"run_id": run_id, "window_start": (start + number * WINDOW_LENGTH).isoformat()}
                features = {**key, **{column: getattr(metrics, column) for column in FEATURE_COLUMNS}}
                label = {**key, "scenario": scenario, "is_anomaly": int(scenario != "normal")}
                yield features, label


def write_datasets(directory: Path, seed: int) -> dict[str, int]:
    directory.mkdir(parents=True, exist_ok=True)
    row_counts = {}
    for split in SPLITS:
        with (
            (directory / f"{split}_features.csv").open("w", encoding="utf-8", newline="") as feature_file,
            (directory / f"{split}_labels.csv").open("w", encoding="utf-8", newline="") as label_file,
        ):
            features = csv.DictWriter(feature_file, fieldnames=[*ROW_KEY, *FEATURE_COLUMNS])
            labels = csv.DictWriter(label_file, fieldnames=[*ROW_KEY, "scenario", "is_anomaly"])
            features.writeheader()
            labels.writeheader()
            count = 0
            for row, label in dataset_rows(split, seed):
                features.writerow(row)
                labels.writerow(label)
                count += 1
            row_counts[split] = count

    manifest = {"seed": seed, "window_seconds": 60, "feature_columns": FEATURE_COLUMNS, "rows": row_counts}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return row_counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate independent synthetic EventGuard metric runs.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("datasets/generated"))
    args = parser.parse_args()
    for split, count in write_datasets(args.output, args.seed).items():
        print(f"{split}: {count} windows")


if __name__ == "__main__":
    main()
