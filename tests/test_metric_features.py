import csv
from datetime import UTC, datetime, timedelta

from backend.ml.metrics import AttemptObservation, FEATURE_COLUMNS, summarize_window, window_start
from source.generate_dataset import PROFILES, SPLITS, dataset_rows, write_datasets


def test_metric_formulas_use_observed_attempts():
    attempts = [
        AttemptObservation(
            2 if number <= 5 else 1,
            "FAILED" if number <= 4 else "DELIVERED",
            number * 100,
            None if number <= 2 else (503 if number <= 4 else 200),
            "timeout" if number <= 2 else ("http_error" if number <= 4 else None),
        )
        for number in range(1, 21)
    ]
    attempts.extend([
        AttemptObservation(1, "ABANDONED", None, None, "lease_expired"),
        AttemptObservation(1, "STARTED", None, None, None),
        AttemptObservation(1, "FAILED", 10, None, "invalid_event"),
    ])

    window = summarize_window(attempts)

    assert (window.attempt_count, window.abandoned_count) == (20, 1)
    assert (window.error_rate, window.timeout_rate, window.retry_rate) == (0.20, 0.10, 0.25)
    assert window.p95_latency_ms == 1900


def test_sparse_and_empty_windows_keep_unavailable_values():
    sparse = summarize_window([AttemptObservation(2, "FAILED", 5000, None, "timeout")])
    empty = summarize_window([AttemptObservation(1, "ABANDONED", None, None, "lease_expired")])
    assert (sparse.attempt_count, sparse.error_rate, sparse.timeout_rate, sparse.retry_rate) == (1, 1, 1, 1)
    assert sparse.p95_latency_ms is None
    assert (empty.attempt_count, empty.abandoned_count) == (0, 1)
    assert all(getattr(empty, name) is None for name in FEATURE_COLUMNS[1:])


def test_minimum_attempts_and_utc_floor():
    attempts = [AttemptObservation(1, "DELIVERED", value, 200, None) for value in range(1, 6)]
    assert summarize_window(attempts[:4]).p95_latency_ms is None
    assert summarize_window(attempts).p95_latency_ms == 5
    instant = datetime.fromisoformat("2026-12-10T05:30:59.999999+05:30")
    assert window_start(instant) == datetime(2026, 12, 10, tzinfo=UTC)
    assert window_start(instant + timedelta(microseconds=1)) == datetime(2026, 12, 10, 0, 1, tzinfo=UTC)


def test_dataset_runs_are_reproducible_separate_and_cover_scenarios(tmp_path):
    sizes = write_datasets(tmp_path / "first", 42)
    assert sizes == {"train": 72, "validation": 180, "test": 180}
    write_datasets(tmp_path / "second", 42)
    for file in (tmp_path / "first").iterdir():
        assert file.read_bytes() == (tmp_path / "second" / file.name).read_bytes()

    runs = set()
    for split in SPLITS:
        rows = list(dataset_rows(split, 42))
        split_runs = {features["run_id"] for features, label in rows}
        assert runs.isdisjoint(split_runs)
        runs.update(split_runs)
        scenarios = {label["scenario"] for _, label in rows}
        assert scenarios == ({"normal"} if split == "train" else set(PROFILES))
        for features, label in rows:
            assert tuple(features) == ("run_id", "window_start", *FEATURE_COLUMNS)
            assert features["run_id"] == label["run_id"]
            assert features["window_start"] == label["window_start"]
            if label["scenario"] == "high_latency_success":
                assert features["error_rate"] == 0 and features["p95_latency_ms"] >= 1200

    with (tmp_path / "first" / "test_labels.csv").open(encoding="utf-8", newline="") as file:
        assert len(list(csv.DictReader(file))) == sizes["test"]
    assert list(dataset_rows("test", 42)) != list(dataset_rows("test", 43))
