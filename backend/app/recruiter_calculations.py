"""Bounded calculations for fixed public Lab examples. No database or network I/O."""
from datetime import UTC, datetime
from secrets import token_bytes

from backend.ml.metrics import AttemptObservation, MIN_ATTEMPTS, summarize_window
from backend.worker.retry_policy import (
    DEFAULT_RETRYABLE_HTTP_STATUSES,
    MAX_RETRY_DELAY,
    backoff_delay,
    is_retryable,
    retry_not_before,
)
from source.webhook import signature, signature_matches


RETRY_EXAMPLES = {
    "temporary-503": (503, "http_error", None),
    "transport-timeout": (None, "timeout", None),
    "permanent-400": (400, "http_error", None),
    "retry-within-cap": (429, "http_error", "10"),
    "retry-above-cap": (429, "http_error", "35"),
}
WINDOW_COUNTS = {"window-empty": 0, "window-sparse": 3, "window-eligible": 6}
CASES = frozenset((*RETRY_EXAMPLES, *WINDOW_COUNTS, "signature-valid", "signature-tampered"))


def retry_example(case: str) -> dict:
    status, error, header = RETRY_EXAMPLES[case]
    now = datetime.now(UTC)
    retryable = is_retryable(error, status, DEFAULT_RETRYABLE_HTTP_STATUSES)
    hold = retry_not_before(header, now)
    delays = [round(backoff_delay(attempt).total_seconds(), 3) for attempt in range(1, 6)]
    automatic = retryable and (hold is None or hold - now <= MAX_RETRY_DELAY)
    initial_delay = max(delays[0], (hold - now).total_seconds() if hold else 0) if automatic else None
    return {
        "Example HTTP status": status, "Example error": error, "Retry-After (s)": header,
        "Retryable": retryable, "Sampled backoff delays (s)": delays if retryable else None,
        "Automatic retry allowed": automatic, "First scheduled wait (s)": initial_delay,
        "Earliest permitted retry (UTC)": hold.isoformat() if hold else None,
    }


def window_example(case: str) -> dict:
    # Fixed inputs include both a timeout and a successful retry when enough observations exist.
    observations = [
        AttemptObservation(1, "DELIVERED", 120, 200, None),
        AttemptObservation(1, "FAILED", 5000, None, "timeout"),
        AttemptObservation(2, "DELIVERED", 160, 200, None),
        AttemptObservation(1, "DELIVERED", 240, 200, None),
        AttemptObservation(1, "FAILED", 135, 400, "http_error"),
        AttemptObservation(1, "DELIVERED", 190, 200, None),
    ]
    metrics = summarize_window(observations[:WINDOW_COUNTS[case]])
    return {
        "Observed attempts": metrics.attempt_count, "Error rate": metrics.error_rate,
        "Timeout rate": metrics.timeout_rate, "P95 (ms)": metrics.p95_latency_ms,
        "Retry rate": metrics.retry_rate,
        "Eligible to score": metrics.attempt_count >= MIN_ATTEMPTS,
        "Anomaly score": None,
    }


def calculate(case: str) -> dict:
    if case in RETRY_EXAMPLES:
        return retry_example(case)
    if case in WINDOW_COUNTS:
        return window_example(case)
    # An ephemeral key and a fixed synthetic body demonstrate the shared HMAC protocol.
    key = token_bytes(32)
    timestamp = "1800000000"
    body = b'{"amount":1500}'
    supplied = signature(key, timestamp, body)
    received = body if case == "signature-valid" else b'{"amount":1750}'
    return {
        "Signed bytes": body.decode("ascii"), "Received bytes": received.decode("ascii"),
        "Signature matches": signature_matches(key, timestamp, received, supplied),
        "Scope": "Message integrity only. No intake, freshness check or payment.",
    }
