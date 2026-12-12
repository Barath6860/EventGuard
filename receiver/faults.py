import hmac
import os
from datetime import UTC
from email.utils import format_datetime, parsedate_to_datetime
from ipaddress import ip_address
from pathlib import Path
from time import monotonic, sleep
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.event_schemas import EventLabel, EventSubmission
from backend.app.runtime import in_container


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


class OwnedFault(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: UUID
    fault: FaultConfig
    wide_mode: Literal["unavailable", "bad_request", "slow", "post_commit_timeout"] | None = None

    @model_validator(mode="after")
    def wide_scope_is_exclusive(self) -> Self:
        if self.wide_mode and self.fault.mode != "normal":
            raise ValueError("Choose either a targeted fault or a destination-wide fault.")
        return self
    ttl_seconds: Annotated[int, Field(strict=True, ge=5, le=45)] = 30


def local_fault(state) -> FaultConfig:
    # Call under the receiver's lock. Expiry uses a monotonic clock.
    if state.fault_owner is not None and state.fault_until <= monotonic():
        state.fault = FaultConfig()
        state.fault_owner = None
        state.fault_wide = False
    return state.fault


def check_lab_credential(request: Request) -> None:
    path = os.getenv("EVENTGUARD_LAB_TOKEN_FILE")
    token = request.headers.get("X-EventGuard-Lab", "")
    if path and (is_loopback(request) or in_container()):
        try:
            expected = Path(path).read_bytes().strip()
            if len(expected) == 64 and hmac.compare_digest(token.encode("latin-1"), expected):
                return
        except (OSError, UnicodeEncodeError):
            pass
    raise HTTPException(404, "Not found.")


@router.get("/demo/lab-fault", include_in_schema=False)
def lab_fault_status(request: Request) -> dict:
    check_lab_credential(request)
    state = request.app.state
    with state.fault_lock:
        config = local_fault(state)
        return {"available": True, "mode": config.mode, "owned": state.fault_owner is not None}


@router.post("/demo/lab-fault", include_in_schema=False)
def set_lab_fault(request: Request, change: OwnedFault) -> dict:
    check_lab_credential(request)
    state = request.app.state
    with state.fault_lock:
        current = local_fault(state)
        mode = change.wide_mode or change.fault.mode
        if mode == "normal" and state.fault_owner != change.owner:
            if current.mode == "normal":
                return {"mode": "normal"}
            raise HTTPException(409, "Only the owner can clear the active fault.")
        if state.fault_owner != change.owner and current.mode != "normal":
            raise HTTPException(409, "Another operation owns the receiver fault.")
        state.fault = FaultConfig.model_construct(mode=mode) if change.wide_mode else change.fault
        state.fault_wide = change.wide_mode is not None
        state.fault_owner = None if mode == "normal" else change.owner
        state.fault_until = monotonic() + change.ttl_seconds
        return {"mode": state.fault.mode}


@router.post("/demo/fault-mode")
def configure_fault(request: Request, config: FaultConfig) -> FaultConfig:
    if not is_loopback(request):
        raise HTTPException(404, "Not found.")
    if config.mode == "rate_limit" and config.retry_after is None:
        config = config.model_copy(update={"retry_after": DEFAULT_RETRY_AFTER_SECONDS})
    state = request.app.state
    with state.fault_lock:
        local_fault(state)
        if state.fault_owner is not None:
            raise HTTPException(409, "Testing Lab owns the receiver fault.")
        state.fault = config
    return config


def fault_for(request: Request, event: EventSubmission) -> FaultConfig:
    state = request.app.state
    with state.fault_lock:
        config = local_fault(state)
        wide = state.fault_owner is not None and state.fault_wide
    local_demo = is_loopback(request) or (in_container() and os.getenv("EVENTGUARD_DEMO_FAULTS") == "1")
    if local_demo and (wide or (config.source == event.source and config.event_key == event.event_key)):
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
