import asyncio
import sys

import httpx
import pytest

from backend.app.event_schemas import EventSubmission
from backend.worker import delivery, worker
from backend.worker.retry_policy import DEFAULT_RETRYABLE_HTTP_STATUSES, FIXED_RETRY_DELAY, retry_delay


@pytest.mark.parametrize(
    "status, retryable",
    [(429, True), (502, True), (503, True), (504, True), (500, False), (400, False),
     (409, False), (401, False), (403, False), (404, False), (422, False), (302, False)],
)
def test_default_http_policy(status, retryable):
    delay = retry_delay("http_error", status, DEFAULT_RETRYABLE_HTTP_STATUSES)
    assert delay == (FIXED_RETRY_DELAY if retryable else None)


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
    delay = retry_delay(error_type, None, DEFAULT_RETRYABLE_HTTP_STATUSES)
    assert delay == (FIXED_RETRY_DELAY if retryable else None)


@pytest.mark.parametrize("arguments", [[], ["--retry-http-500"]])
def test_worker_flag_controls_http_500(arguments, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["worker", *arguments])
    observed = []

    def stop_after_reading_policy(engine, port, retryable_http_statuses):
        observed.append(retry_delay("http_error", 500, retryable_http_statuses))
        raise KeyboardInterrupt

    monkeypatch.setattr(worker, "run_once", stop_after_reading_policy)
    assert worker.main() == 0
    assert observed == [FIXED_RETRY_DELAY if arguments else None]
