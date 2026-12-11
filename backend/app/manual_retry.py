from ipaddress import ip_address
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.auth import require_dashboard_session, require_same_origin
from backend.app.database import get_session
from backend.app.models import DeliveryAttempt, Event
from backend.app.monitoring_schemas import RetryAccepted, RetryRequest
from backend.worker.queue import MAX_ATTEMPTS, MAX_MANUAL_ATTEMPTS
from backend.worker.retry_policy import DEFAULT_RETRYABLE_HTTP_STATUSES, is_retryable


router = APIRouter(tags=["manual retry"])


def require_loopback(request: Request) -> None:
    try:
        if request.client is not None and ip_address(request.client.host).is_loopback:
            return
    except ValueError:
        pass
    raise HTTPException(404, "Not found.")


def last_failure_is_retryable(attempt: DeliveryAttempt | None) -> bool:
    if attempt is None or attempt.finished_at is None:
        return False
    if attempt.outcome == "ABANDONED":
        return attempt.error_type == "lease_expired"
    if attempt.outcome != "FAILED":
        return False
    if attempt.retryable is not None:
        return attempt.retryable
    # Older attempts lack a recorded policy. Apply the default, including terminal HTTP 500.
    return is_retryable(attempt.error_type, attempt.http_status, DEFAULT_RETRYABLE_HTTP_STATUSES)


@router.post(
    "/events/{event_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_loopback), Depends(require_dashboard_session), Depends(require_same_origin)],
    responses={
        404: {"description": "Unknown event or request outside loopback."},
        409: {"description": "The event changed or is ineligible for manual retry."},
        503: {"description": "Event storage is temporarily unavailable."},
    },
)
def schedule_retry(
    event_id: UUID, request: RetryRequest, session: Annotated[Session, Depends(get_session)],
) -> RetryAccepted:
    try:
        with session.begin():
            event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
            if event is None:
                raise HTTPException(404, "Event ID was not found.")

            if (
                event.status != "FAILED"
                or event.attempt_count != request.expected_attempt_count
                or event.lease_token is not None
                or event.lease_until is not None
                or event.next_attempt_at is not None
            ):
                raise HTTPException(409, "Event changed or is not available for manual retry.")
            if (
                event.manual_retry_count >= MAX_MANUAL_ATTEMPTS
                or event.attempt_count >= MAX_ATTEMPTS + MAX_MANUAL_ATTEMPTS
            ):
                raise HTTPException(409, "Manual retry budget is exhausted.")

            last_attempt = session.scalar(select(DeliveryAttempt).where(
                DeliveryAttempt.event_id == event.id,
                DeliveryAttempt.attempt_no == event.attempt_count,
            ))
            if not last_failure_is_retryable(last_attempt):
                raise HTTPException(409, "The last attempt does not allow a manual retry.")

            now = session.scalar(select(func.clock_timestamp()))
            if event.retry_not_before is not None and now < event.retry_not_before:
                raise HTTPException(409, "Retry-After hold is still active.")

            event.status = "RETRY_SCHEDULED"
            event.next_attempt_at = now
            event.manual_retry_count += 1
            return RetryAccepted(
                event_id=event.id, next_attempt_at=now, attempt_count=event.attempt_count,
                manual_retry_count=event.manual_retry_count,
            )
    except SQLAlchemyError as error:
        raise HTTPException(503, "Event storage is temporarily unavailable.") from error
