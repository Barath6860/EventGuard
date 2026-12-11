import argparse
import json
from itertools import product
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
from sklearn.ensemble import IsolationForest

from backend.ml.anomaly_model import (
    AnomalyModel, MODEL_PARAMETERS, choose_threshold, classification_metrics, load_split, transform_features,
)
from backend.ml.evaluate import BASELINE_FEATURES, baseline_predictions, choose_baseline, report_method
from backend.ml.optimized_model import (
    SELECTION_PATH, configuration_for, fit_selected_model, load_optimization_split, selected_version,
)
from source.optimization_dataset import TRAINING_SIZES


MODEL_SEEDS = (42, 101, 211)
TREE_LAYOUTS = ((64, 128, 1.0), (128, 256, 1.0), (128, 128, 0.8), (192, 256, 0.8))
TRANSFORMS = ("identity", "log_latency")
ORIGINAL_VERSION = "if-3eed57f24e1005ca"
ORIGINAL_THRESHOLD = -0.03911712719232241
ORIGINAL_BASELINE = (300, 0.30, 0.30)
FRESH_BASELINE_CANDIDATES = (
    (250, 300, 350, 500, 650, 800, 1000, 1500, 2500),
    (0.08, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50),
    (0.02, 0.05, 0.10, 0.20, 0.30),
)


def select_configuration():
    validation, feedback = load_optimization_split("validation")
    actual = feedback["is_anomaly"].to_numpy(dtype=bool)
    training_sets = {size: load_optimization_split("train", size)[0] for size in TRAINING_SIZES}
    results = []
    for size, layout, preprocessing in product(TRAINING_SIZES, TREE_LAYOUTS, TRANSFORMS):
        trees, samples, features = layout
        seed_results = []
        training = transform_features(training_sets[size], preprocessing)
        calibration = transform_features(validation, preprocessing)
        for seed in MODEL_SEEDS:
            parameters = {
                **MODEL_PARAMETERS, "n_estimators": trees, "max_samples": min(samples, size),
                "max_features": features, "random_state": seed,
            }
            started = perf_counter()
            forest = IsolationForest(**parameters).fit(training)
            fit_seconds = perf_counter() - started
            scores = forest.decision_function(calibration)
            threshold = choose_threshold(scores, actual)
            seed_results.append({
                "parameters": parameters, "threshold": threshold, "fit_seconds": fit_seconds,
                **classification_metrics(actual, scores <= threshold),
            })
        results.append({
            "training_windows": size, "preprocessing": preprocessing, "seeds": seed_results,
            "mean_f1": mean(row["f1"] for row in seed_results),
            "mean_false_positives": mean(row["false_positives"] for row in seed_results),
        })

    # Rank families over three seeds. Seed 42 is fixed for deployment before any evaluation.
    best = min(results, key=lambda row: (
        -row["mean_f1"], row["mean_false_positives"], row["seeds"][0]["parameters"]["n_estimators"],
        row["training_windows"],
    ))
    chosen = best["seeds"][0]
    configuration = configuration_for(
        training_sets[best["training_windows"]], validation, actual, chosen["parameters"],
        best["preprocessing"], chosen["threshold"],
    )
    limits = choose_baseline(validation, actual, FRESH_BASELINE_CANDIDATES)
    selection = {
        "version": selected_version(configuration),
        "configuration": configuration,
        "validation_mean_f1": best["mean_f1"],
        "validation_seeds": [
            {key: row[key] for key in (
                "parameters", "threshold", "precision", "recall", "f1", "false_positives", "missed_anomalies"
            )}
            for row in best["seeds"]
        ],
        "recalibrated_baseline": dict(zip(BASELINE_FEATURES, limits)),
    }
    return selection, {
        "families": len(results),
        "trained_forests": len(results) * len(MODEL_SEEDS),
        "experiments": results,
        "selection": selection,
    }


def summarize(labels, flags, fit_seconds, score_seconds):
    stats = report_method(labels, flags)
    tn = len(labels) - stats["true_positives"] - stats["false_positives"] - stats["missed_anomalies"]
    return {
        **stats, "true_negatives": tn,
        "accuracy": (stats["true_positives"] + tn) / len(labels),
        "confusion_matrix": [[tn, stats["false_positives"]], [stats["missed_anomalies"], stats["true_positives"]]],
        "training_seconds": fit_seconds,
        "scoring_seconds": score_seconds,
    }


def evaluate_selection(selection_path):
    started = perf_counter()
    original_training, _ = load_split("train", 42)
    original = IsolationForest(**MODEL_PARAMETERS).fit(original_training)
    original_time = perf_counter() - started
    legacy = AnomalyModel(original, ORIGINAL_THRESHOLD, ORIGINAL_VERSION, {})

    started = perf_counter()
    selected = fit_selected_model(selection_path)
    selected_time = perf_counter() - started
    selection = json.loads(selection_path.read_text(encoding="utf-8"))

    # Open the fresh held-out split only after both policies are already fixed.
    test, labels = load_optimization_split("test")
    comparison = {}
    for name, model, training_time in (
        ("original_isolation_forest", legacy, original_time),
        ("optimized_isolation_forest", selected, selected_time),
    ):
        started = perf_counter()
        flags = model.score(test) <= model.threshold
        comparison[name] = summarize(labels, flags, training_time, perf_counter() - started)

    for name, limits in (
        ("original_baseline", ORIGINAL_BASELINE),
        ("recalibrated_baseline", tuple(selection["recalibrated_baseline"][name] for name in BASELINE_FEATURES)),
    ):
        started = perf_counter()
        flags = baseline_predictions(test, limits)
        comparison[name] = summarize(labels, flags, 0.0, perf_counter() - started)

    return {
        "test_windows": len(test), "test_runs": int(labels["run_id"].nunique()),
        "test_anomalies": int(labels["is_anomaly"].sum()),
        "selection": selection, "comparison": comparison,
    }


def main():
    parser = argparse.ArgumentParser(description="Select on validation or evaluate on the fresh holdout.")
    parser.add_argument("phase", choices=("select", "evaluate"))
    parser.add_argument("--selection", type=Path, default=SELECTION_PATH)
    args = parser.parse_args()
    directory = Path("datasets/generated/optimization")
    directory.mkdir(parents=True, exist_ok=True)
    if args.phase == "select":
        if args.selection.exists():
            parser.error("This selection is frozen. Use a new --selection path for a separate experiment.")
        selection, report = select_configuration()
        args.selection.parent.mkdir(parents=True, exist_ok=True)
        args.selection.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
        output = directory / "validation.json"
    else:
        report = evaluate_selection(args.selection)
        output = directory / "held_out.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
