import numpy as np
import pandas as pd
import pytest

from backend.ml import optimization
from backend.ml.anomaly_model import ORIGINAL_THRESHOLD, baseline_version, fit_model, transform_features
from backend.ml.metrics import FEATURE_COLUMNS
from backend.ml.optimized_model import load_optimization_split, read_selection
from backend.worker.worker import load_anomaly_model


def test_synthetic_splits_have_independent_runs_and_realistic_features():
    splits = {split: load_optimization_split(split, 1000) for split in ("train", "validation", "test")}
    train, train_labels = splits["train"]
    assert len(train) == 1000 and not train_labels.is_anomaly.any()
    assert (train[:, 0] > 85).any()
    for size in (250, 500):
        smaller, _ = load_optimization_split("train", size)
        np.testing.assert_array_equal(smaller, train[:size])
    for split in ("validation", "test"):
        values, labels = splits[split]
        assert len(values) == 384 and labels.is_anomaly.sum() == 192
        slow = values[labels.scenario == "high_latency_success"]
        assert len(slow) == 48 and not slow[:, 1:3].any()
        assert set(labels.scenario) == {"normal", "high_latency_success", "failure_spike", "timeout_spike", "combined"}
    seen_runs, seen_windows = set(), set()
    for values, labels in splits.values():
        assert not seen_runs.intersection(labels.run_id)
        assert not seen_windows.intersection(labels.window_start)
        assert np.all(values[:, 2] <= values[:, 1])
        seen_runs.update(labels.run_id)
        seen_windows.update(labels.window_start)
    values, labels = load_optimization_split("validation")
    np.testing.assert_array_equal(values, splits["validation"][0])
    pd.testing.assert_frame_equal(labels, splits["validation"][1])


def test_selection_reads_only_training_and_validation(monkeypatch):
    reads = []

    def read_split(split, size=500):
        assert split != "test"
        reads.append(split)
        return load_optimization_split(split, size)

    monkeypatch.setattr(optimization, "load_optimization_split", read_split)
    monkeypatch.setattr(optimization, "TRAINING_SIZES", (250,))
    monkeypatch.setattr(optimization, "TREE_LAYOUTS", ((16, 64, 1.0),))
    selection, report = optimization.select_configuration()
    assert set(reads) == {"train", "validation"}
    assert report["families"] == 2 and report["trained_forests"] == 6
    config = selection["configuration"]
    assert config["parameters"]["random_state"] == 42
    assert config["threshold"] == selection["validation_seeds"][0]["threshold"]


def test_worker_loads_reproducible_frozen_model_and_preserves_original():
    selection = read_selection()
    model, restarted = load_anomaly_model(), load_anomaly_model()
    assert model.version == restarted.version == selection["version"]
    assert model.threshold == restarted.threshold == selection["configuration"]["threshold"]
    assert model.configuration["feature_columns"] == list(FEATURE_COLUMNS)
    values = np.array([[30, 0.0, 0.0, 1710, 0.0], [42, 0.05, 0.0, 180, 0.02]])
    np.testing.assert_array_equal(model.score(values), restarted.score(values))
    np.testing.assert_array_equal(
        model.score(values),
        model.forest.decision_function(transform_features(values, model.preprocessing)),
    )
    original = fit_model()
    assert original.version == "if-3eed57f24e1005ca"
    assert original.threshold == pytest.approx(-0.03911712719232241)


def test_baseline_version_tolerates_only_tiny_threshold_drift():
    config = {"dataset_seed": 42, "threshold": ORIGINAL_THRESHOLD}
    drift = {**config, "threshold": -0.0391171271923223}
    assert baseline_version(drift) == baseline_version(config)
    assert drift["threshold"] != ORIGINAL_THRESHOLD
    assert baseline_version(dict(config, threshold=ORIGINAL_THRESHOLD + 1e-12)) != baseline_version(config)
    assert baseline_version(dict(config, dataset_seed=43)) != baseline_version(config)
