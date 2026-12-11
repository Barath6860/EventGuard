import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

from backend.ml.anomaly_model import AnomalyModel, FEATURE_CONTRACT_VERSION, transform_features
from backend.ml.metrics import FEATURE_COLUMNS, MIN_ATTEMPTS
from source.optimization_dataset import DATASET_SEED, rows_for_split


SELECTION_PATH = Path(__file__).with_name("optimized_selection.json")


def load_optimization_split(split, training_size=500):
    features, labels = zip(*rows_for_split(split, training_size))
    values = pd.DataFrame(features, columns=list(FEATURE_COLUMNS)).to_numpy(dtype=np.float64)
    if not np.isfinite(values).all() or (values[:, 0] < MIN_ATTEMPTS).any():
        raise ValueError("The optimization dataset must contain complete eligible windows.")
    return values, pd.DataFrame(labels)


def training_digest(values):
    return hashlib.sha256(values.astype("<f8").tobytes()).hexdigest()


def selected_version(configuration):
    canonical = json.dumps(configuration, sort_keys=True).encode()
    return f"if-v2-{hashlib.sha256(canonical).hexdigest()[:16]}"


def configuration_for(training, validation, labels, parameters, preprocessing, threshold):
    return {
        "algorithm": "IsolationForest",
        "generator": "independent-synthetic-runs-v2",
        "feature_contract_version": FEATURE_CONTRACT_VERSION,
        "feature_columns": list(FEATURE_COLUMNS),
        "dataset_seed": DATASET_SEED,
        "training_windows": len(training),
        "validation_windows": len(validation),
        "training_sha256": training_digest(training),
        "validation_sha256": hashlib.sha256(
            validation.astype("<f8").tobytes() + labels.tobytes()
        ).hexdigest(),
        "parameters": parameters,
        "preprocessing": preprocessing,
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "threshold": threshold,
    }


def read_selection(path=SELECTION_PATH):
    selection = json.loads(path.read_text(encoding="utf-8"))
    configuration = selection["configuration"]
    if configuration["feature_columns"] != list(FEATURE_COLUMNS):
        raise ValueError("Frozen selection uses a different feature order.")
    if selected_version(configuration) != selection["version"]:
        raise ValueError("Frozen selection version does not match its configuration.")
    if (configuration["sklearn_version"], configuration["numpy_version"]) != (sklearn.__version__, np.__version__):
        raise ValueError("Installed libraries do not match the calibrated model version.")
    return selection


def fit_selected_model(selection_path=SELECTION_PATH) -> AnomalyModel:
    selection = read_selection(selection_path)
    config = selection["configuration"]
    values, _ = load_optimization_split("train", config["training_windows"])
    if training_digest(values) != config["training_sha256"]:
        raise ValueError("Normal training data differs from the frozen selection.")
    forest = IsolationForest(**config["parameters"]).fit(transform_features(values, config["preprocessing"]))
    return AnomalyModel(forest, config["threshold"], selection["version"], config, config["preprocessing"])
