import numpy as np
import pandas as pd

from backend.ml import anomaly_model, evaluate
from backend.ml.metrics import FEATURE_COLUMNS


def test_fit_uses_training_and_validation_only(monkeypatch):
    load = anomaly_model.load_split
    seen = []

    def observe(split, seed):
        seen.append(split)
        return load(split, seed)

    monkeypatch.setattr(anomaly_model, "load_split", observe)
    model = anomaly_model.fit_model()
    assert seen == ["train", "validation"]
    assert tuple(model.configuration["feature_columns"]) == FEATURE_COLUMNS
    assert model.forest.n_features_in_ == 5
    assert model.configuration["training_windows"] == 72


def test_validation_cutoff_uses_lower_scores_and_f1():
    scores = np.array([0.3, 0.2, -0.1, -0.2])
    labels = np.array([False, False, True, True])
    assert anomaly_model.choose_threshold(scores, labels) == -0.1
    assert anomaly_model.classification_metrics(labels, scores <= -0.1)["f1"] == 1.0


def test_evaluation_loads_test_after_selecting_both_policies(monkeypatch):
    load = anomaly_model.load_split
    seen = []

    def observe(split, seed):
        seen.append(split)
        return load(split, seed)

    monkeypatch.setattr(anomaly_model, "load_split", observe)
    monkeypatch.setattr(evaluate, "load_split", observe)
    report = evaluate.evaluate()
    assert seen == ["train", "validation", "validation", "test"]
    assert report["test_windows"] == 180 and report["test_runs"] == 15
    assert report["test_anomalies"] == 108
    for method in ("isolation_forest", "baseline"):
        result = report[method]
        assert result["true_positives"] + result["missed_anomalies"] == 108
        assert set(result["scenarios"]) == {
            "normal", "high_latency_success", "failure_spike", "timeout_spike", "combined"
        }


def test_model_version_and_scores_are_reproducible():
    one = anomaly_model.fit_model()
    two = anomaly_model.fit_model()
    examples, _ = anomaly_model.load_split("test", 42)
    assert one.version == two.version and one.threshold == two.threshold
    np.testing.assert_array_equal(one.score(examples), two.score(examples))


def test_detection_delay_ignores_early_flags_and_counts_missed_runs():
    labels = pd.DataFrame([
        {"run_id": "one", "window_start": "2025-01-01T12:00:00Z", "is_anomaly": 0},
        {"run_id": "one", "window_start": "2025-01-01T12:01:00Z", "is_anomaly": 1},
        {"run_id": "one", "window_start": "2025-01-01T12:02:00Z", "is_anomaly": 1},
        {"run_id": "two", "window_start": "2025-01-02T12:01:00Z", "is_anomaly": 1},
    ])
    result = evaluate.detection_delay(labels, np.array([True, False, True, False]))
    assert result == {
        "detected_runs": 1, "missed_runs": 1,
        "median_seconds": 120.0, "min_seconds": 120.0, "max_seconds": 120.0,
    }
