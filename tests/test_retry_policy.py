import asyncio
import sys
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from backend.app.event_schemas import EventSubmission
from backend.worker import delivery, worker
from backend.worker.retry_policy import (
    DEFAULT_RETRYABLE_HTTP_STATUSES,
    LATEST_RETRY_TIME,
    MAX_RETRY_DELAY,
    backoff_delay,
    is_retryable,
    retry_not_before,
)


@pytest.mark.parametrize(
    "status, retryable",
    [(429, True), (502, True), (503, True), (504, True), (500, False), (400, False),
     (409, False), (401, False), (403, False), (404, False), (422, False), (302, False)],
)
def test_default_http_policy(status, retryable):
    eligible = is_retryable("http_error", status, DEFAULT_RETRYABLE_HTTP_STATUSES)
    assert eligible is retryable


@pytest.mark.parametrize(
    "exception, error_type, retryable",
    [
        (httpx.ConnectError, "connection_error", True),
        (httpx.ReadError, "connection_error", True),
        (httpx.ReadTimeout, "timeout", True),
        (httpx.UnsupportedProtocol, "transport_error", False),
    ],
)
def test_httpx_errors_are_classified(exception, error_type, retryable, monkeypatch):
    event = EventSubmission(
        source="test", event_key="one", event_type="payment.succeeded", payload={"order_id": "one"}
    )
    async_client = httpx.AsyncClient

    def fail_request(request):
        raise exception("simulated failure", request=request)

    transport = httpx.MockTransport(fail_request)
    monkeypatch.setattr(
        delivery.httpx, "AsyncClient", lambda **kwargs: async_client(transport=transport, **kwargs)
    )
    with pytest.raises(delivery.DeliveryError) as failure:
        asyncio.run(delivery.send_to_receiver(event, 8001))

    assert failure.value.error_type == error_type and failure.value.http_status is None
    eligible = is_retryable(error_type, None, DEFAULT_RETRYABLE_HTTP_STATUSES)
    assert eligible is retryable


@pytest.mark.parametrize("arguments", [[], ["--retry-http-500"]])
def test_worker_flag_controls_http_500(arguments, monkeypatch):
    monkeypatch.setattr(worker.QueueWakeup, "listen", lambda self: None)
    monkeypatch.setattr(sys, "argv", ["worker", "--workers", "1", *arguments])
    observed = []

    def stop_after_reading_policy(engine, port, retryable_http_statuses, delivery_session, check_recovery):
        observed.append(is_retryable("http_error", 500, retryable_http_statuses))
        raise KeyboardInterrupt

    monkeypatch.setattr(worker, "run_once", stop_after_reading_policy)
    monkeypatch.setattr(worker, "load_anomaly_model", lambda: None)
    assert worker.main() == 0
    assert observed == [bool(arguments)]


@pytest.mark.parametrize("attempt_no, base", [(1, 1), (2, 2), (3, 4), (4, 8), (5, 16)])
def test_exponential_base_and_jitter_bounds(attempt_no, base):
    samples = []

    def maximum(low, high):
        samples.append((low, high))
        return high

    assert backoff_delay(attempt_no, sample_jitter=lambda low, high: low) == timedelta(seconds=base)
    assert backoff_delay(attempt_no, sample_jitter=maximum) == timedelta(seconds=base * 1.25)
    assert samples == [(0, base / 4)]


def test_backoff_is_capped_even_with_maximum_jitter():
    assert backoff_delay(6, sample_jitter=lambda low, high: high) == MAX_RETRY_DELAY
    assert backoff_delay(10, sample_jitter=lambda low, high: low) == MAX_RETRY_DELAY


@pytest.mark.parametrize(
    "value, seconds",
    [
        ("5", 5),
        (" 00030 ", 30),
        ("0", 0),
        ("Thu, 10 Dec 2026 12:00:12 GMT", 12),
        ("Thursday, 10-Dec-26 12:00:12 GMT", 12),
        ("Thu Dec 10 12:00:12 2026", 12),
        ("Thu, 10 Dec 2026 12:00:60 GMT", 60),
    ],
)
def test_retry_after_formats(value, seconds):
    now = datetime(2026, 12, 10, 12, tzinfo=UTC)
    assert retry_not_before(value, now) == now + timedelta(seconds=seconds)


@pytest.mark.parametrize(
    "value",
    [None, "", "-1", "0.5", "invalid", "Thursday, 10-Dec-77 12:00:12 GMT",
     "Thu, 10 Dec 2026 11:59:59 GMT", "Thu, 10 Dec 2026 12:00:12 GMT extra"],
)
def test_invalid_or_expired_header_has_no_wait_hint(value):
    assert retry_not_before(value, datetime(2026, 12, 10, 12, tzinfo=UTC)) is None


def test_unrepresentably_large_wait_never_becomes_an_early_retry():
    assert retry_not_before("9" * 5000, datetime(2026, 12, 10, 12, tzinfo=UTC)) == LATEST_RETRY_TIME
