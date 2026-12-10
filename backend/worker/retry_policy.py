import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from random import uniform


DEFAULT_RETRYABLE_HTTP_STATUSES = frozenset({429, 502, 503, 504})
MAX_RETRY_DELAY = timedelta(seconds=30)
JITTER_FRACTION = 0.25
LATEST_RETRY_TIME = datetime.max.replace(tzinfo=UTC)

DAY = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
LONG_DAY = r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
TIME = r"[0-9]{2}:[0-9]{2}:(?P<second>[0-9]{2})"
IMF_DATE = re.compile(rf"{DAY}, [0-9]{{2}} {MONTH} [0-9]{{4}} {TIME} GMT")
RFC850_DATE = re.compile(rf"{LONG_DAY}, [0-9]{{2}}-{MONTH}-(?P<year>[0-9]{{2}}) {TIME} GMT")
ASCTIME_DATE = re.compile(rf"{DAY} {MONTH} (?:[0-9]{{2}}| [0-9]) {TIME} [0-9]{{4}}")


def is_retryable(
    error_type: str,
    http_status: int | None,
    retryable_http_statuses: frozenset[int],
) -> bool:
    if error_type == "http_error":
        return http_status in retryable_http_statuses
    return error_type in ("connection_error", "timeout")


def backoff_delay(
    attempt_no: int,
    *,
    sample_jitter: Callable[[float, float], float] = uniform,
) -> timedelta:
    base_seconds = 2 ** (attempt_no - 1)
    jitter_seconds = sample_jitter(0, base_seconds * JITTER_FRACTION)
    return timedelta(seconds=min(base_seconds + jitter_seconds, MAX_RETRY_DELAY.total_seconds()))


def parse_http_date(value: str, now: datetime) -> datetime | None:
    for date_format in (IMF_DATE, RFC850_DATE, ASCTIME_DATE):
        match = date_format.fullmatch(value)
        if match is not None:
            break
    else:
        return None

    leap_second = match["second"] == "60"
    if leap_second:
        value = value[:match.start("second")] + "59" + value[match.end("second"):]

    if date_format is RFC850_DATE:
        # Choose the century relative to the current date for the obsolete two-digit year.
        year = now.year // 100 * 100 + int(match["year"])
        if year < now.year - 49:
            year += 100
        if year > now.year + 50:
            year -= 100
        value = value[:match.start("year")] + f"{year:04d}" + value[match.end("year"):]

    try:
        date = parsedate_to_datetime(value).replace(tzinfo=UTC)
    except ValueError:
        return None

    if date_format is RFC850_DATE and date.year == now.year + 50:
        date_position = (date.month, date.day, date.hour, date.minute, date.second)
        now_position = (now.month, now.day, now.hour, now.minute, now.second)
        if date_position > now_position:
            try:
                date = date.replace(year=date.year - 100)
            except ValueError:
                return None

    try:
        return date + timedelta(seconds=int(leap_second))
    except OverflowError:
        return LATEST_RETRY_TIME


def retry_not_before(header: str | None, now: datetime) -> datetime | None:
    if header is None:
        return None

    value = header.strip(" \t")
    if value.isascii() and value.isdecimal():
        try:
            return now + timedelta(seconds=int(value.lstrip("0") or "0"))
        except (ValueError, OverflowError):
            # An unrepresentable numeric wait must never turn into an early automatic send.
            return LATEST_RETRY_TIME

    date = parse_http_date(value, now)
    if date is not None and date > now:
        return date
    return None
