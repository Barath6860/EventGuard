from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.ml import live_calibration as calibration
from backend.ml.optimized_model import load_optimization_split


def make_split(split):
    values = np.array([
        [6, 0, 0, 775, 0], [18, 0, 0, 810, 0], [27, 0.04, 0, 790, 0.04],
        [6, 0, 0, 2740, 0], [7, 1, 0, 780, 0], [8, 0.5, 0.5, 5600, 0.5],
    ], dtype=float)
    scenarios = ["normal_low", "normal_medium", "normal_high", "slow", "http400", "timeout"]
    if split == "train":
        values, scenarios = values[:3], scenarios[:3]
    labels = pd.DataFrame({
        "run_id": [f"{split}-{i}" for i in range(len(values))],
        "window_start": [f"{split}-window-{i}" for i in range(len(values))],
        "scenario": scenarios, "is_anomaly": [not name.startswith("normal") for name in scenarios],
    })
    return values, labels, []


def test_selection_does_not_read_holdout_and_model_is_reproducible(monkeypatch, tmp_path):
    reads = []

    def read_only_development(directory, split):
        assert split in ("train", "validation")
        reads.append(split)
        return make_split(split)

    monkeypatch.setattr(calibration, "read_live", read_only_development)
    monkeypatch.setattr(calibration, "TRAINING_MIXES", ((0, 1), (250, 2)))
    monkeypatch.setattr(calibration, "TREE_LAYOUTS", ((8, 32),))
    selection, candidates = calibration.select_model(Path(tmp_path))
    assert reads == ["train", "validation"] and len(candidates) == 4
    path = tmp_path / "selection.json"
    calibration.save(path, selection)
    first = calibration.fit_live_model(path)
    second = calibration.fit_live_model(path)
    assert first.version == second.version == selection["version"]
    np.testing.assert_array_equal(first.score(make_split("validation")[0]),
                                  second.score(make_split("validation")[0]))
    selection["configuration"]["threshold"] += 0.01
    calibration.save(path, selection)
    with pytest.raises(ValueError, match="incompatible"):
        calibration.fit_live_model(path)


@pytest.mark.parametrize("identity", ["run_id", "window_start"])
def test_rejects_overlap_between_real_runs(identity):
    left = {"run_id": ["first"], "window_start": ["2026-12-10 20:00:00+00:00"]}
    right = {"run_id": ["second"], "window_start": ["2026-12-10 20:01:00+00:00"]}
    right[identity] = left[identity]
    with pytest.raises(ValueError, match=identity):
        calibration.assert_independent(left, right)


def test_synthetic_holdout_is_disjoint_from_previous_experiments():
    held_out, labels = calibration.new_synthetic_holdout()
    assert held_out.shape == (384, 5)
    for previous in ("train", "validation", "test"):
        _, seen = load_optimization_split(previous, 1000)
        calibration.assert_independent(calibration.identities(labels), calibration.identities(seen))
