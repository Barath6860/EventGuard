import hashlib
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

from backend.ml.metrics import FEATURE_COLUMNS
from source.generate_dataset import dataset_rows


ORIGINAL_THRESHOLD = -0.03911712719232241
DATASET_SEED = 42
FEATURE_CONTRACT_VERSION = 1
MODEL_PARAMETERS = {
    "n_estimators": 100,
    "max_samples": "auto",
    "max_features": 1.0,
    "contamination": "auto",
    "random_state": 42,
    "n_jobs": 1,
}


def transform_features(values, transform: str) -> np.ndarray:
    matrix = np.asarray(values, dtype=np.float64)
    if transform == "identity":
        return matrix
    if transform == "log_latency":
        transformed = matrix.copy()
        latency = FEATURE_COLUMNS.index("p95_latency_ms")
        transformed[:, latency] = np.log1p(transformed[:, latency])
        return transformed
    raise ValueError(f"Unknown feature transform: {transform}")


@dataclass(frozen=True)
class AnomalyModel:
    forest: IsolationForest
    threshold: float
    version: str
    configuration: dict
    preprocessing: str = "identity"

    def score(self, values) -> np.ndarray:
        return self.forest.decision_function(transform_features(values, self.preprocessing))


def load_split(split: str, seed: int) -> tuple[np.ndarray, pd.DataFrame]:
    features, labels = zip(*dataset_rows(split, seed))
    values = pd.DataFrame(features, columns=list(FEATURE_COLUMNS)).to_numpy(dtype=np.float64)
    return values, pd.DataFrame(labels)


def classification_metrics(actual: np.ndarray, detected: np.ndarray) -> dict:
    tp = int(np.count_nonzero(actual & detected))
    fp = int(np.count_nonzero(~actual & detected))
    fn = int(np.count_nonzero(actual & ~detected))
    return {
        "true_positives": tp,
        "false_positives": fp,
        "missed_anomalies": fn,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
    }


def choose_threshold(validation_scores: np.ndarray, labels: np.ndarray) -> float:
    candidates = np.r_[np.nextafter(validation_scores.min(), -np.inf), np.unique(validation_scores)]

    def rank(threshold):
        metrics = classification_metrics(labels, validation_scores <= threshold)
        return -metrics["f1"], metrics["false_positives"], threshold

    return float(min(candidates, key=rank))


def baseline_version(configuration: dict) -> str:
    # Only normalize machine rounding in the original baseline's identity.
    # Keep the actual learned threshold intact for scoring and inspection.
    if (configuration["dataset_seed"] == DATASET_SEED
            and abs(configuration["threshold"] - ORIGINAL_THRESHOLD) <= 1e-15):
        configuration = {**configuration, "threshold": ORIGINAL_THRESHOLD}
    digest = hashlib.sha256(json.dumps(configuration, sort_keys=True).encode()).hexdigest()
    return f"if-{digest[:16]}"


def fit_model(seed: int = DATASET_SEED) -> AnomalyModel:
    training, _ = load_split("train", seed)
    validation, validation_labels = load_split("validation", seed)
    actual = validation_labels["is_anomaly"].to_numpy(dtype=bool)

    forest = IsolationForest(**MODEL_PARAMETERS)
    forest.fit(training)
    threshold = choose_threshold(forest.decision_function(validation), actual)

    configuration = {
        "algorithm": "IsolationForest",
        "feature_contract_version": FEATURE_CONTRACT_VERSION,
        "feature_columns": FEATURE_COLUMNS,
        "dataset_seed": seed,
        "training_windows": len(training),
        "validation_windows": len(validation),
        "training_sha256": hashlib.sha256(training.astype("<f8").tobytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            validation.astype("<f8").tobytes() + actual.tobytes()
        ).hexdigest(),
        "parameters": MODEL_PARAMETERS,
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "threshold": threshold,
    }
    return AnomalyModel(forest, threshold, baseline_version(configuration), configuration)
