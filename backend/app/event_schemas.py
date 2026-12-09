from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, JsonValue, StringConstraints


EventLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class EventSubmission(BaseModel):
    source: EventLabel
    event_key: EventLabel
    event_type: EventLabel
    payload: dict[str, JsonValue]


class EventAccepted(BaseModel):
    event_id: UUID
    status: str
