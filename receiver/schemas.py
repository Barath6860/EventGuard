import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.event_schemas import EventLabel


def delivery_key(source: str, event_key: str) -> str:
    # Encode the pair unambiguously, then hash it into an ASCII HTTP header value.
    identity = json.dumps([source, event_key], separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(identity).hexdigest()


class PaymentDetails(BaseModel):
    order_id: EventLabel
    amount: Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    status: Literal["payment_success"]


class OrderConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: EventLabel
    status: Literal["CONFIRMED"]
