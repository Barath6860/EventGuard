from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.event_payload import payload_hash
from backend.app.event_schemas import EventAccepted, EventSubmission
from backend.app.models import Event
from backend.app.webhook_auth import SignedWebhookRoute
from source.webhook import SIGNATURE_HEADER, TIMESTAMP_HEADER


router = APIRouter(route_class=SignedWebhookRoute)


@router.post(
    "/events",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"description": "Webhook signature or timestamp authentication failed."},
        413: {"description": "Local webhook exceeds 1 MiB."},
        408: {"description": "Webhook upload timed out."},
        409: {"description": "This source and event key identify a different event."},
        503: {"description": "Service busy or storage unavailable. Retry with the same key."},
    },
    openapi_extra={"parameters": [
        {"name": TIMESTAMP_HEADER, "in": "header", "required": True, "schema": {"type": "string"},
         "description": "Unix time in whole seconds, included in the signed message."},
        {"name": SIGNATURE_HEADER, "in": "header", "required": True, "schema": {"type": "string"},
         "description": "v1= plus the HMAC-SHA256 digest of timestamp + dot + raw body."},
    ]},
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
