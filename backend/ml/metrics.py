from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil


WINDOW_LENGTH = timedelta(seconds=60)
MIN_ATTEMPTS = 5
FEATURE_COLUMNS = ("attempt_count", "error_rate", "timeout_rate", "p95_latency_ms", "retry_rate")
TRANSPORT_ERRORS = {"timeout", "connection_error", "transport_error"}


@dataclass(frozen=True)
class AttemptObservation:
    attempt_no: int
    outcome: str
    duration_ms: int | None
    http_status: int | None
    error_type: str | None


@dataclass(frozen=True)
class WindowMetrics:
    attempt_count: int
    error_rate: float | None
    timeout_rate: float | None
    p95_latency_ms: int | None
    retry_rate: float | None
    abandoned_count: int


def window_start(timestamp: datetime) -> datetime:
    return timestamp.astimezone(UTC).replace(second=0, microsecond=0)


def summarize_window(attempts: Iterable[AttemptObservation]) -> WindowMetrics:
    durations = []
    errors = timeouts = retries = abandoned = 0

    for attempt in attempts:
        if attempt.outcome == "ABANDONED":
            abandoned += 1
            continue
        if attempt.outcome not in ("DELIVERED", "FAILED") or attempt.duration_ms is None:
            continue
        if attempt.http_status is None and attempt.error_type not in TRANSPORT_ERRORS:
            continue

        durations.append(attempt.duration_ms)
        errors += attempt.outcome == "FAILED"
        timeouts += attempt.error_type == "timeout"
        retries += attempt.attempt_no > 1

    count = len(durations)
    if count == 0:
        return WindowMetrics(0, None, None, None, None, abandoned)

    p95 = sorted(durations)[ceil(0.95 * count) - 1] if count >= MIN_ATTEMPTS else None
    return WindowMetrics(count, errors / count, timeouts / count, p95, retries / count, abandoned)
