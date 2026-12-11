"""Independent synthetic runs for the Phase 13A comparison."""

from datetime import UTC, datetime, timedelta
from random import Random

from backend.ml.metrics import AttemptObservation, FEATURE_COLUMNS, WINDOW_LENGTH, summarize_window


DATASET_SEED = 20261211
TRAINING_SIZES = (250, 500, 1000)
SCENARIOS = ("normal", "high_latency_success", "failure_spike", "timeout_spike", "combined")


def simulate_run(split: str, scenario: str, number: int, start: datetime, windows: int):
    run_id = f"v2-{split}-{scenario}-{number}"
    rng = Random(f"{DATASET_SEED}:{run_id}")
    high_traffic = number % 4 == 0
    typical_volume = rng.randint(85, 130) if high_traffic else rng.randint(24, 82)
    typical_latency = rng.uniform(75, 205) + typical_volume * 0.8
    normal_error = rng.uniform(0.005, 0.045)
    normal_timeout = rng.uniform(0.001, 0.012)
    subtle = number % 3 == 0
    previous_retryable_rate = 0.0

    for minute in range(windows):
        active = scenario if minute >= 4 else "normal"
        volume = max(18, round(typical_volume * rng.uniform(0.8, 1.2)))
        latency = typical_latency * rng.uniform(0.75, 1.3)
        if high_traffic and minute % 3 == 0:
            latency += rng.uniform(30, 140)

        failure = normal_error * rng.uniform(0.6, 1.4)
        timeout = normal_timeout * rng.uniform(0.5, 1.5)
        if active == "high_latency_success":
            latency += rng.uniform(180, 520) if subtle else rng.uniform(750, 1650)
            failure = timeout = 0.0
        elif active == "failure_spike":
            failure += rng.uniform(0.11, 0.24) if subtle else rng.uniform(0.28, 0.55)
        elif active == "timeout_spike":
            timeout += rng.uniform(0.06, 0.13) if subtle else rng.uniform(0.15, 0.34)
        elif active == "combined":
            latency += rng.uniform(100, 300) if subtle else rng.uniform(250, 580)
            failure += rng.uniform(0.07, 0.21)
            timeout += rng.uniform(0.025, 0.09)

        attempts = []
        retryable = elapsed_ms = 0
        for index in range(volume):
            retry_chance = min(0.5, previous_retryable_rate * 0.5 + retryable / max(1, index) * 0.4)
            attempt_no = 2 if rng.random() < retry_chance else 1
            outcome = rng.random()
            duration = int(latency * rng.uniform(0.65, 1.6))
            if outcome < timeout:
                observation = AttemptObservation(attempt_no, "FAILED", rng.randint(5000, 5500), None, "timeout")
            elif outcome < timeout + failure:
                status = 503 if rng.random() < 0.75 else 400
                observation = AttemptObservation(attempt_no, "FAILED", duration, status, "http_error")
            else:
                observation = AttemptObservation(attempt_no, "DELIVERED", duration, 200, None)

            # A single sequential worker has a finite amount of delivery time per minute.
            elapsed_ms += observation.duration_ms
            if elapsed_ms > 60_000:
                break
            attempts.append(observation)
            retryable += observation.http_status in (None, 503)

        previous_retryable_rate = retryable / len(attempts)
        metrics = summarize_window(attempts)
        identity = {"run_id": run_id, "window_start": (start + minute * WINDOW_LENGTH).isoformat()}
        yield (
            {**identity, **{name: getattr(metrics, name) for name in FEATURE_COLUMNS}},
            {**identity, "scenario": active, "is_anomaly": int(active != "normal")},
        )


def rows_for_split(split: str, training_size: int = 500):
    if split == "train":
        if training_size not in TRAINING_SIZES:
            raise ValueError("Choose 250, 500 or 1000 normal training windows.")
        start = datetime(2025, 1, 1, tzinfo=UTC)
        for number in range(training_size // 10):
            yield from simulate_run(split, "normal", number, start + timedelta(days=number), 10)
        return

    start = {"validation": datetime(2025, 5, 1, tzinfo=UTC), "test": datetime(2025, 7, 1, tzinfo=UTC)}[split]
    day = 0
    for scenario in SCENARIOS:
        for number in range(8 if scenario == "normal" else 6):
            yield from simulate_run(split, scenario, number, start + timedelta(days=day), 12)
            day += 1
