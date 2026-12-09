from datetime import UTC
from email.utils import format_datetime, parsedate_to_datetime
from ipaddress import ip_address
from time import sleep
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.event_schemas import EventLabel, EventSubmission


FaultMode = Literal["normal", "unavailable", "bad_request", "rate_limit", "slow", "timeout", "post_commit_timeout"]
SLOW_SECONDS = 2
TIMEOUT_SECONDS = 6
DEFAULT_RETRY_AFTER_SECONDS = 5
FAILURE_RESPONSES = {
    "unavailable": (503, "Simulated receiver outage."),
    "bad_request": (400, "Simulated bad request."),
    "rate_limit": (429, "Simulated rate limit."),
}
router = APIRouter()


class FaultConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: FaultMode = "normal"
    source: EventLabel | None = None
    event_key: EventLabel | None = None
    retry_after: Annotated[int, Field(strict=True, ge=0, le=86400)] | str | None = None

    @field_validator("retry_after")
    @classmethod
    def normalize_retry_after(cls, value: int | str | None) -> int | str | None:
        if not isinstance(value, str):
            return value
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                raise ValueError("Missing time zone.")
            return format_datetime(date.astimezone(UTC), usegmt=True)
        except (ValueError, OverflowError) as error:
            raise ValueError("Use seconds or an HTTP date with a time zone.") from error

    @model_validator(mode="after")
    def check_target_and_header(self) -> Self:
        if self.mode == "normal":
            if self.source is not None or self.event_key is not None:
                raise ValueError("Reset to normal without specifying an event.")
        elif self.source is None or self.event_key is None:
            raise ValueError("A fault requires both source and event_key.")

        if self.retry_after is not None and self.mode not in ("rate_limit", "unavailable"):
            raise ValueError("Retry-After applies to rate_limit and unavailable modes.")
        return self


def is_loopback(request: Request) -> bool:
    if request.client is None:
        return False
    try:
        return ip_address(request.client.host).is_loopback
    except ValueError:
        return False


@router.post("/demo/fault-mode")
def configure_fault(request: Request, config: FaultConfig) -> FaultConfig:
    if not is_loopback(request):
        raise HTTPException(404, "Not found.")
    if config.mode == "rate_limit" and config.retry_after is None:
        config = config.model_copy(update={"retry_after": DEFAULT_RETRY_AFTER_SECONDS})
    request.app.state.fault = config
    return config


def fault_for(request: Request, event: EventSubmission) -> FaultConfig:
    config = request.app.state.fault
    if config.source == event.source and config.event_key == event.event_key and is_loopback(request):
        return config
    return FaultConfig()


def before_confirmation(fault: FaultConfig) -> None:
    if fault.mode == "slow":
        sleep(SLOW_SECONDS)
    elif fault.mode == "timeout":
        sleep(TIMEOUT_SECONDS)
        raise HTTPException(503, "Simulated timeout before order confirmation.")
    elif fault.mode in FAILURE_RESPONSES:
        status, detail = FAILURE_RESPONSES[fault.mode]
        headers = None if fault.retry_after is None else {"Retry-After": str(fault.retry_after)}
        raise HTTPException(status, detail, headers=headers)


def after_confirmation(fault: FaultConfig, created: bool) -> None:
    if fault.mode == "post_commit_timeout" and created:
        sleep(TIMEOUT_SECONDS)
