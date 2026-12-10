from datetime import timedelta


DEFAULT_RETRYABLE_HTTP_STATUSES = frozenset({429, 502, 503, 504})
FIXED_RETRY_DELAY = timedelta(seconds=2)


def retry_delay(
    error_type: str,
    http_status: int | None,
    retryable_http_statuses: frozenset[int],
) -> timedelta | None:
    if error_type == "http_error" and http_status in retryable_http_statuses:
        return FIXED_RETRY_DELAY
    if error_type in ("connection_error", "timeout"):
        return FIXED_RETRY_DELAY
    return None
