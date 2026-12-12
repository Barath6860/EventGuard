import os
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import get_session
from backend.app.event_payload import payload_hash
from backend.app.event_schemas import EventSubmission
from receiver.faults import FaultConfig, after_confirmation, before_confirmation, fault_for
from receiver.faults import router as fault_router
from receiver.models import Order, ProcessedEvent
from receiver.schemas import OrderConfirmation, PaymentDetails, delivery_key


router = APIRouter()


@router.post(
    "/demo/receive",
    responses={409: {"description": "The event identity or order conflicts with an existing record."}},
)
def receive_payment(
    request: Request,
    event: EventSubmission,
    idempotency_key: Annotated[str, Header()],
    session: Annotated[Session, Depends(get_session)],
) -> OrderConfirmation:
    if idempotency_key != delivery_key(event.source, event.event_key):
        raise HTTPException(422, "Idempotency-Key does not match the event identity.")

    fingerprint = payload_hash(event)
    fault = fault_for(request, event)
    before_confirmation(fault)
    try:
        with session.begin():
            confirmation, created = confirm_payment(session, event, fingerprint)
    except DataError as error:
        raise HTTPException(422, "Event contains values PostgreSQL cannot store.") from error
    except SQLAlchemyError as error:
        raise HTTPException(503, "Order storage is temporarily unavailable.") from error

    after_confirmation(fault, created)
    return confirmation


def confirm_payment(
    session: Session, event: EventSubmission, fingerprint: str
) -> tuple[OrderConfirmation, bool]:
    claim = (
        insert(ProcessedEvent)
        .values(
            source=event.source,
            event_key=event.event_key,
            event_type=event.event_type,
            payload_hash=fingerprint,
            business_result={},
        )
        .on_conflict_do_nothing()
        .returning(ProcessedEvent.source)
    )
    if session.scalar(claim) is None:
        original = session.get_one(ProcessedEvent, (event.source, event.event_key))
        if original.event_type != event.event_type or original.payload_hash != fingerprint:
            raise HTTPException(409, "This key already identifies a different event.")
        return OrderConfirmation.model_validate(original.business_result), False

    if event.event_type != "payment.succeeded":
        raise HTTPException(422, "Expected a payment.succeeded event.")
    try:
        payment = PaymentDetails.model_validate(event.payload)
    except ValidationError as error:
        raise HTTPException(422, "Expected a valid paid order.") from error

    confirmation = OrderConfirmation(order_id=payment.order_id, status="CONFIRMED")
    order = (
        insert(Order)
        .values(
            order_id=payment.order_id,
            source=event.source,
            event_key=event.event_key,
            amount=payment.amount,
            currency=payment.currency,
            status=confirmation.status,
        )
        .on_conflict_do_nothing(index_elements=[Order.order_id])
        .returning(Order.order_id)
    )
    if session.scalar(order) is None:
        raise HTTPException(409, "This order already has a confirmation.")

    # The claim, order and saved response all commit together.
    session.execute(
        update(ProcessedEvent)
        .where(ProcessedEvent.source == event.source, ProcessedEvent.event_key == event.event_key)
        .values(business_result=confirmation.model_dump())
    )
    return confirmation, True


def create_app(*, enable_faults: bool = False) -> FastAPI:
    receiver = FastAPI(title="EventGuard order receiver")
    receiver.state.fault = FaultConfig()
    receiver.state.fault_owner = None
    receiver.state.fault_wide = False
    receiver.state.fault_until = 0.0
    receiver.state.fault_lock = Lock()
    receiver.include_router(router)
    if enable_faults:
        receiver.include_router(fault_router)
    return receiver


app = create_app(enable_faults=os.getenv("EVENTGUARD_DEMO_FAULTS") == "1")
