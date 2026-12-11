import argparse
import json
from itertools import product
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from backend.ml.anomaly_model import DATASET_SEED, classification_metrics, fit_model, load_split
from backend.ml.metrics import FEATURE_COLUMNS, WINDOW_LENGTH


BASELINE_FEATURES = ("p95_latency_ms", "error_rate", "timeout_rate")
BASELINE_CANDIDATES = (
    (300, 500, 750, 1000, 1500, 2500),
    (0.10, 0.20, 0.30, 0.40, 0.50),
    (0.05, 0.10, 0.20, 0.30),
)


def baseline_predictions(values: np.ndarray, limits: tuple) -> np.ndarray:
    columns = [FEATURE_COLUMNS.index(name) for name in BASELINE_FEATURES]
    return (values[:, columns] >= limits).any(axis=1)


def choose_baseline(validation: np.ndarray, labels: np.ndarray, candidates=BASELINE_CANDIDATES) -> tuple:
    def rank(limits):
        metrics = classification_metrics(labels, baseline_predictions(validation, limits))
        return -metrics["f1"], metrics["false_positives"], tuple(-limit for limit in limits)

    return min(product(*candidates), key=rank)


def detection_delay(labels: pd.DataFrame, flags: np.ndarray) -> dict:
    delays = []
    missed_runs = 0
    for _, run in labels.assign(flagged=flags).groupby("run_id"):
        fault_windows = run.loc[run["is_anomaly"] == 1].sort_values("window_start")
        if fault_windows.empty:
            continue
        detected = fault_windows.loc[fault_windows["flagged"]]
        if detected.empty:
            missed_runs += 1
            continue
        onset = pd.Timestamp(fault_windows.iloc[0]["window_start"])
        first_closed = pd.Timestamp(detected.iloc[0]["window_start"]) + WINDOW_LENGTH
        delays.append((first_closed - onset).total_seconds())

    return {
        "detected_runs": len(delays),
        "missed_runs": missed_runs,
        "median_seconds": median(delays) if delays else None,
        "min_seconds": min(delays) if delays else None,
        "max_seconds": max(delays) if delays else None,
    }


def report_method(labels: pd.DataFrame, flags: np.ndarray) -> dict:
    actual = labels["is_anomaly"].to_numpy(dtype=bool)
    scenarios = {}
    for scenario in labels["scenario"].unique():
        selection = labels["scenario"].to_numpy() == scenario
        scenarios[scenario] = {"windows": int(selection.sum()), **classification_metrics(
            actual[selection], flags[selection]
        )}
    return {
        **classification_metrics(actual, flags),
        "detection_delay": detection_delay(labels, flags),
        "scenarios": scenarios,
    }


def evaluate(seed: int = DATASET_SEED) -> dict:
    model = fit_model(seed)
    validation, validation_labels = load_split("validation", seed)
    limits = choose_baseline(validation, validation_labels["is_anomaly"].to_numpy(dtype=bool))
    test, labels = load_split("test", seed)
    return {
        "model_version": model.version,
        "model_configuration": model.configuration,
        "baseline_thresholds": dict(zip(BASELINE_FEATURES, limits)),
        "test_windows": len(test),
        "test_anomalies": int(labels["is_anomaly"].sum()),
        "test_runs": int(labels["run_id"].nunique()),
        "isolation_forest": report_method(labels, model.score(test) <= model.threshold),
        "baseline": report_method(labels, baseline_predictions(test, limits)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate both EventGuard detectors on held-out runs.")
    parser.add_argument("--output", type=Path, default=Path("datasets/generated/evaluation.json"))
    args = parser.parse_args()
    report = json.dumps(evaluate(), indent=2) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()
