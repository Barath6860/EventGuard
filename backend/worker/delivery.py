import argparse
import asyncio
import sys
from uuid import UUID

import httpx
from pydantic import ValidationError
from sqlalchemy import Engine, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.event_schemas import EventSubmission
from backend.app.models import Event
from receiver.schemas import OrderConfirmation, delivery_key


HTTP_DEADLINE_SECONDS = 10
MAX_RESPONSE_BYTES = 4 * 1024


class DeliveryError(Exception):
    pass


async def send_to_receiver(event: EventSubmission, port: int) -> OrderConfirmation:
    headers = {
        "Idempotency-Key": delivery_key(event.source, event.event_key),
        "Accept-Encoding": "identity",
    }
    try:
        async with asyncio.timeout(HTTP_DEADLINE_SECONDS):
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(5.0, connect=2.0, pool=2.0),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "POST", f"http://127.0.0.1:{port}/demo/receive",
                    json=event.model_dump(), headers=headers,
                ) as response:
                    if response.status_code != 200:
                        raise DeliveryError(f"Receiver returned HTTP {response.status_code}.")

                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                            raise DeliveryError("Receiver response exceeded 4 KiB.")
                        body.extend(chunk)

                    result = OrderConfirmation.model_validate_json(body)
                    expected_order_id = event.payload.get("order_id")
                    if not isinstance(expected_order_id, str) or result.order_id != expected_order_id.strip():
                        raise DeliveryError("Receiver confirmed a different order.")
                    return result
    except (TimeoutError, httpx.TimeoutException) as error:
        raise DeliveryError("Delivery timed out.") from error
    except httpx.HTTPError as error:
        raise DeliveryError("Could not complete the HTTP request to the receiver.") from error
    except ValidationError as error:
        raise DeliveryError("Receiver returned an invalid confirmation.") from error


def deliver_event(event_id: UUID, database_engine: Engine, receiver_port: int) -> OrderConfirmation:
    with Session(database_engine) as session:
        event = session.get(Event, event_id)
        if event is None:
            raise DeliveryError("Event ID was not found.")
        if event.status not in ("PENDING", "DELIVERED"):
            raise DeliveryError(f"Cannot send an event with status {event.status}.")
        submission = EventSubmission.model_validate(event, from_attributes=True)

    result = asyncio.run(send_to_receiver(submission, receiver_port))

    with Session(database_engine) as session:
        session.execute(
            update(Event).where(Event.id == event_id, Event.status == "PENDING").values(status="DELIVERED")
        )
        session.commit()

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Send one EventGuard event to the local receiver.")
    parser.add_argument("event_id", type=UUID)
    parser.add_argument("--receiver-port", type=int, default=8001)
    args = parser.parse_args()
    if not 1 <= args.receiver_port <= 65535:
        parser.error("--receiver-port must be between 1 and 65535.")

    try:
        result = deliver_event(args.event_id, engine, args.receiver_port)
    except DeliveryError as error:
        print(str(error), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("Could not read or update the stored event.", file=sys.stderr)
        return 1

    print(result.model_dump_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
