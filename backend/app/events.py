import hashlib
import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.event_schemas import EventAccepted, EventSubmission
from backend.app.models import Event


MAX_PAYLOAD_BYTES = 64 * 1024
router = APIRouter()


def payload_hash(event: EventSubmission) -> str:
    try:
        encoded = json.dumps(
            event.payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except ValueError as error:
        raise HTTPException(422, "Payload must contain valid JSON values.") from error

    if len(encoded) > MAX_PAYLOAD_BYTES:
        raise HTTPException(422, "Payload must be at most 64 KiB when encoded as JSON.")

    return hashlib.sha256(encoded).hexdigest()


@router.post(
    "/events",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        409: {"description": "This source and event key identify a different event."},
        503: {"description": "Event storage is temporarily unavailable."},
    },
)
def accept_event(
    event: EventSubmission, session: Annotated[Session, Depends(get_session)]
) -> EventAccepted:
    fingerprint = payload_hash(event)
    statement = (
        insert(Event)
        .values(
            source=event.source,
            event_key=event.event_key,
            event_type=event.event_type,
            payload=event.payload,
            payload_hash=fingerprint,
        )
        .on_conflict_do_nothing(index_elements=[Event.source, Event.event_key])
        .returning(Event.id, Event.status)
    )

    try:
        inserted = session.execute(statement).one_or_none()
        if inserted is not None:
            session.commit()
            return EventAccepted(event_id=inserted.id, status=inserted.status)

        # PostgreSQL has resolved the insert conflict. Read the row it kept.
        existing = session.execute(
            select(Event.id, Event.status, Event.event_type, Event.payload_hash).where(
                Event.source == event.source, Event.event_key == event.event_key
            )
        ).one()

        if existing.event_type != event.event_type or existing.payload_hash != fingerprint:
            raise HTTPException(409, "This source and event key already identify a different event.")

        return EventAccepted(event_id=existing.id, status=existing.status)
    except DataError as error:
        session.rollback()
        raise HTTPException(422, "Event contains values PostgreSQL cannot store.") from error
    except SQLAlchemyError as error:
        session.rollback()
        raise HTTPException(503, "Event storage is temporarily unavailable.") from error
