"""Calibrate a frozen Isolation Forest with independent live and synthetic traffic runs."""

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

from backend.ml.anomaly_model import (
    FEATURE_CONTRACT_VERSION, MODEL_PARAMETERS, AnomalyModel, classification_metrics, load_split, transform_features,
)
from backend.ml.evaluate import baseline_predictions
from backend.ml.metrics import FEATURE_COLUMNS, MIN_ATTEMPTS
from backend.ml.optimization import ORIGINAL_THRESHOLD, ORIGINAL_VERSION, summarize
from backend.ml.optimized_model import fit_selected_model, load_optimization_split, training_digest
from source.optimization_dataset import SCENARIOS, simulate_run


LIVE_SELECTION_PATH = Path(__file__).with_name("live_selection.json")
TRAINING_MIXES = ((0, 1), (250, 12), (500, 24), (1000, 24))
TREE_LAYOUTS = ((64, 64), (128, 128), (128, 256))
TRANSFORMS = ("identity", "log_latency")
RULE_LIMITS = (
    (300, 500, 650, 800, 1000, 1250, 1500, 1900, 2400, 2800),
    (0.08, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50),
    (0.02, 0.05, 0.10, 0.20, 0.30),
)
SYNTHETIC_SELECTION_TOLERANCE = 0.04
SYNTHETIC_DEPLOY_TOLERANCE = 0.02
SLOW = ("slow", "high_latency_success")


def read_live(directory, split):
    rows = json.loads((directory / f"{split}.json").read_text(encoding="utf-8"))
    values = np.asarray([row["features"] for row in rows], dtype=np.float64)
    labels = pd.DataFrame(
        {name: row[name] for name in ("run_id", "window_start", "scenario", "is_anomaly")} for row in rows
    )
    if not len(rows) or any(row["split"] != split for row in rows):
        raise ValueError(f"Invalid live {split} identity.")
    if not labels["run_id"].is_unique or not labels["window_start"].is_unique:
        raise ValueError("Live run and minute identities must be unique.")
    if values.shape != (len(rows), len(FEATURE_COLUMNS)) or not np.isfinite(values).all():
        raise ValueError("Invalid live feature matrix.")
    if (values[:, 0] < MIN_ATTEMPTS).any() or (split == "train" and labels["is_anomaly"].any()):
        raise ValueError("Live training requires eligible normal windows.")
    return values, labels, rows


def assert_independent(left, right):
    for key in ("run_id", "window_start"):
        if set(left[key]) & set(right[key]):
            raise ValueError(f"Overlapping live dataset by {key}.")


def identities(labels):
    return {column: labels[column].tolist() for column in ("run_id", "window_start")}


def mix_training(live_values, synthetic_count, repeats):
    live = np.repeat(live_values, repeats, axis=0)
    if synthetic_count:
        synthetic, _ = load_optimization_split("train", synthetic_count)
        return np.concatenate((synthetic, live), axis=0)
    return live


def compute_version(config):
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    return f"if-v3-{digest[:16]}"


def fit_live_model(path=LIVE_SELECTION_PATH):
    selection = json.loads(path.read_text(encoding="utf-8"))
    config = selection["configuration"]
    if (
        selection["version"] != compute_version(config)
        or config["feature_columns"] != list(FEATURE_COLUMNS)
        or config["feature_contract_version"] != FEATURE_CONTRACT_VERSION
        or (config["sklearn_version"], config["numpy_version"]) != (sklearn.__version__, np.__version__)
    ):
        raise ValueError("Frozen live calibration is incompatible with this worker.")
    training = mix_training(np.asarray(config["live_training_features"], dtype=np.float64),
                            config["synthetic_windows"], config["live_repeats"])
    if training_digest(training) != config["training_sha256"]:
        raise ValueError("Live calibration training features do not match their digest.")
    forest = IsolationForest(**config["parameters"]).fit(transform_features(training, config["preprocessing"]))
    return AnomalyModel(forest, config["threshold"], selection["version"], config, config["preprocessing"])


def outcome(labels, predictions):
    y = labels["is_anomaly"].to_numpy(dtype=bool)
    stats = classification_metrics(y, predictions)
    slow = y & labels["scenario"].isin(SLOW).to_numpy()
    stats["slow_hits"] = int(np.count_nonzero(predictions & slow))
    stats["slow_windows"] = int(slow.sum())
    return stats


def ranking(live, synthetic, v2_live, v2_synthetic):
    # Keep sensitivity on controlled faults and cap the synthetic validation loss.
    guard = (
        live["recall"] >= v2_live["recall"]
        and live["slow_hits"] >= v2_live["slow_hits"]
        and synthetic["slow_hits"] >= v2_synthetic["slow_hits"] - 1
        and synthetic["f1"] >= v2_synthetic["f1"] - SYNTHETIC_SELECTION_TOLERANCE
    )
    return (not guard, -(live["f1"] + synthetic["f1"]) / 2, live["false_positives"], -synthetic["f1"])


def threshold_for(scores, labels, references):
    candidates = np.unique(np.concatenate(scores))
    candidates = np.r_[np.nextafter(candidates[0], -np.inf), candidates]
    best = None
    for threshold in candidates:
        live, synthetic = (outcome(group, group_scores <= threshold)
                           for group, group_scores in zip(labels, scores, strict=True))
        rank = (*ranking(live, synthetic, *references), float(threshold))
        if best is None or rank < best[0]:
            best = (rank, live, synthetic)
    rank, live, synthetic = best
    return rank[-1], live, synthetic, rank[:-1]


def calibrate_baseline(values, labels):
    # Give fixed rules the same validation domains and equal domain weight.
    def rank(limits):
        live, synthetic = (outcome(group, baseline_predictions(matrix, limits))
                           for group, matrix in zip(labels, values, strict=True))
        return (-(live["f1"] + synthetic["f1"]) / 2, live["false_positives"], -synthetic["f1"], limits)

    return min(product(*RULE_LIMITS), key=rank)


def select_model(directory):
    live_train, training_labels, _ = read_live(directory, "train")
    live_val, live_labels, _ = read_live(directory, "validation")
    assert_independent(identities(training_labels), identities(live_labels))
    synthetic_val, synthetic_labels = load_optimization_split("validation")
    values = (live_val, synthetic_val)
    labels = (live_labels, synthetic_labels)
    v2 = fit_selected_model()
    reference = tuple(outcome(group, v2.score(matrix) <= v2.threshold)
                      for group, matrix in zip(labels, values, strict=True))
    trials = []
    winner = None
    for synthetic_count, repeats in TRAINING_MIXES:
        training = mix_training(live_train, synthetic_count, repeats)
        layouts = sorted({(trees, min(samples, len(training))) for trees, samples in TREE_LAYOUTS})
        for (trees, sample_count), transform in product(layouts, TRANSFORMS):
            parameters = {**MODEL_PARAMETERS, "n_estimators": trees, "max_samples": sample_count}
            started = perf_counter()
            forest = IsolationForest(**parameters).fit(transform_features(training, transform))
            fit_seconds = perf_counter() - started
            scores = tuple(forest.decision_function(transform_features(matrix, transform)) for matrix in values)
            threshold, live, synthetic, rank = threshold_for(scores, labels, reference)
            trials.append({
                "synthetic_windows": synthetic_count, "live_repeats": repeats, "training_windows": len(training),
                "parameters": parameters, "preprocessing": transform, "threshold": threshold,
                "live": live, "synthetic": synthetic, "passed_validation_guards": not rank[0],
                "fit_seconds": fit_seconds,
            })
            full_rank = (*rank, trees, len(training))
            if winner is None or full_rank < winner[0]:
                winner = (full_rank, trials[-1], training_digest(training))

    _, best, digest = winner
    configuration = {
        "algorithm": "IsolationForest", "feature_contract_version": FEATURE_CONTRACT_VERSION,
        "feature_columns": list(FEATURE_COLUMNS), "synthetic_source": "independent-synthetic-runs-v2",
        "synthetic_windows": best["synthetic_windows"], "live_repeats": best["live_repeats"],
        "live_training_features": live_train.tolist(), "training_windows": best["training_windows"],
        "training_sha256": digest, "parameters": best["parameters"], "preprocessing": best["preprocessing"],
        "sklearn_version": sklearn.__version__, "numpy_version": np.__version__, "threshold": best["threshold"],
    }
    selection = {
        "configuration": configuration, "version": compute_version(configuration),
        "baseline": calibrate_baseline(values, labels),
        "data_identity": {"train": identities(training_labels), "validation": identities(live_labels)},
        "validation": {"selected": best, "v2_live": reference[0], "v2_synthetic": reference[1]},
    }
    return selection, trials


def new_synthetic_holdout():
    # This run identity was never used for prior synthetic tuning or evaluation.
    rows = []
    start = datetime(2025, 9, 1, tzinfo=UTC)
    number = 0
    for case in SCENARIOS:
        for run in range(8 if case == "normal" else 6):
            rows.extend(simulate_run("live-calibration-holdout", case, run, start + timedelta(days=number), 12))
            number += 1
    features, labels = zip(*rows)
    return pd.DataFrame(features, columns=list(FEATURE_COLUMNS)).to_numpy(dtype=np.float64), pd.DataFrame(labels)


def fit_historical_reference():
    training, _ = load_split("train", 42)
    forest = IsolationForest(**MODEL_PARAMETERS).fit(training)
    return AnomalyModel(forest, ORIGINAL_THRESHOLD, ORIGINAL_VERSION, {})


def measured_model(loader):
    started = perf_counter()
    model = loader()
    return model, perf_counter() - started


def evaluate(directory, selection_path):
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    models = {
        "original": measured_model(fit_historical_reference),
        "phase_13a": measured_model(fit_selected_model),
        "live_calibrated": measured_model(lambda: fit_live_model(selection_path)),
    }
    # Neither holdout is loaded until all detector settings have been frozen.
    live_values, live_labels, live_rows = read_live(directory, "test")
    for identity in selection["data_identity"].values():
        assert_independent(identity, identities(live_labels))
    synthetic_values, synthetic_labels = new_synthetic_holdout()
    results = {}
    for domain, values, labels in (("live", live_values, live_labels), ("synthetic", synthetic_values, synthetic_labels)):
        stats = {}
        detail = []
        for name in (*models, "fixed_rules"):
            started = perf_counter()
            if name == "fixed_rules":
                flags = baseline_predictions(values, selection["baseline"])
                scores, threshold, version, fit_seconds = None, None, "fixed-threshold", 0.0
            else:
                model, fit_seconds = models[name]
                scores = model.score(values)
                flags = scores <= model.threshold
                threshold, version = model.threshold, model.version
            stats[name] = {
                **summarize(labels, flags, fit_seconds, perf_counter() - started),
                **outcome(labels, flags), "version": version, "threshold": threshold,
            }
            negatives = int((~labels["is_anomaly"].to_numpy(dtype=bool)).sum())
            stats[name]["false_positive_rate"] = stats[name]["false_positives"] / negatives
            if domain == "live":
                for index, row in enumerate(live_rows):
                    detail.append({
                        "method": name, "scenario": row["scenario"], "run_id": row["run_id"],
                        "window_start": row["window_start"], "features": row["features"],
                        "expected": row["is_anomaly"], "predicted": bool(flags[index]),
                        "score": float(scores[index]) if scores is not None else None, "threshold": threshold,
                    })
        results[domain] = {"windows": len(values), "methods": stats, "decisions": detail}

    live = results["live"]["methods"]
    synthetic = results["synthetic"]["methods"]
    passed = (
        selection["validation"]["selected"]["passed_validation_guards"]
        and live["live_calibrated"]["f1"] > live["phase_13a"]["f1"]
        and live["live_calibrated"]["false_positives"] < live["phase_13a"]["false_positives"]
        and live["live_calibrated"]["recall"] >= live["phase_13a"]["recall"]
        and live["live_calibrated"]["slow_hits"] >= live["phase_13a"]["slow_hits"]
        and synthetic["live_calibrated"]["slow_hits"] >= synthetic["phase_13a"]["slow_hits"] - 1
        and synthetic["live_calibrated"]["f1"] >= synthetic["phase_13a"]["f1"] - SYNTHETIC_DEPLOY_TOLERANCE
    )
    return {"selection": selection, "results": results, "deployment_supported": bool(passed)}


def save(path, contents):
    path.write_text(json.dumps(contents, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("select", "evaluate"))
    parser.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    selection_path = args.directory / "selection.json"
    if args.stage == "select":
        if selection_path.exists():
            raise FileExistsError(selection_path)
        selection, trials = select_model(args.directory)
        save(selection_path, selection)
        save(args.directory / "validation_experiment.json", trials)
        print(selection["version"], selection["validation"])
    else:
        path = args.directory / "evaluation.json"
        if path.exists():
            raise FileExistsError(path)
        result = evaluate(args.directory, selection_path)
        save(path, result)
        print(path, "deployment supported:", result["deployment_supported"])


if __name__ == "__main__":
    main()
