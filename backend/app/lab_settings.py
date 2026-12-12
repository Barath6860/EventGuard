import os
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.worker.delivery import receiver_url
from receiver.schemas import PaymentDetails


GROUPS = {
    "receiver": ("normal", "unavailable", "slow", "timeout", "rate_limit", "bad_request", "post_commit", "invalid"),
    "idempotency": ("duplicate_intake", "duplicate_receiver"),
    "conflict": ("changed_content",),
    "automatic": ("unavailable", "timeout", "rate_limit"),
    "budget": ("exhaust", "manual_recovery"),
    "retry_after": ("within_cap", "above_cap"),
    "rollback": ("same_order",),
    "anomaly": ("slow", "errors", "timeouts", "combined"),
    "durability": ("external_restart",),
    "concurrent": ("retry_race",),
    "healthy": ("scheduled_wait",),
    "eligibility": ("empty", "sparse", "normal", "abnormal"),
    "circuit": ("closed", "opens", "deferred", "recovers", "reopens", "neutral", "retry_after",
                "concurrent", "crash", "default_budget"),
    "webhook_security": ("valid", "missing", "invalid_signature", "tampered", "expired", "future",
                         "duplicate", "invalid_payload", "conflict"),
}
TRAFFIC_GROUPS = ("anomaly", "eligibility")
MAX_RUN_SECONDS = 240


class RunOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: str
    case: str
    count: Annotated[int, Field(strict=True, ge=5, le=8)] | None = None
    retry_after: Annotated[int, Field(strict=True, ge=5, le=55)] | None = None

    @model_validator(mode="after")
    def check_scenario(self):
        if self.case not in GROUPS.get(self.group, ()):
            raise ValueError("Unknown demonstration or subtest.")
        if self.count is not None and (
            self.group not in TRAFFIC_GROUPS or self.case in ("empty", "sparse")
        ):
            raise ValueError("Event count is only configurable for eligible traffic batches.")
        supports_delay = self.case in ("rate_limit", "within_cap", "above_cap")
        if self.retry_after is not None and not supports_delay:
            raise ValueError("This subtest does not accept a Retry-After setting.")
        if self.retry_after is not None and (self.retry_after > 30) != (self.case == "above_cap"):
            raise ValueError("Choose 5–30 seconds within the cap, or 31–55 seconds above it.")
        return self


def destination():
    port = int(os.getenv("EVENTGUARD_LAB_RECEIVER_PORT", "8001"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid local receiver port.")
    return receiver_url(port)


def token_headers():
    path = os.getenv("EVENTGUARD_LAB_TOKEN_FILE")
    if not path:
        raise ValueError("The local lab credential is missing.")
    token = Path(path).read_text(encoding="ascii").strip()
    if len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        raise ValueError("Invalid local lab credential.")
    return {"X-EventGuard-Lab": token}


def payment_for(source, number, *, order=None, invalid=False):
    key = f"payment-{number:02d}"
    data = PaymentDetails(
        order_id=order or f"{source}-{key}", amount=1500, currency="INR", status="payment_success",
    ).model_dump()
    if invalid:
        del data["status"]
    return {"source": source, "event_key": key, "event_type": "payment.succeeded", "payload": data}
