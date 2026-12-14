import argparse
import asyncio
import sys
from contextlib import nullcontext
from time import perf_counter
from uuid import UUID

import httpx
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.runtime import in_cloud, in_container
from backend.app.database import engine
from backend.app.event_schemas import EventSubmission
from backend.app.models import Event
from backend.worker.queue import Claim, claim_due_event, finish_claim
from backend.worker.retry_policy import DEFAULT_RETRYABLE_HTTP_STATUSES, is_retryable
from receiver.models import ProcessedEvent
from receiver.schemas import OrderConfirmation, delivery_key


HTTP_DEADLINE_SECONDS = 10
MAX_RESPONSE_BYTES = 4 * 1024


class DeliveryError(Exception):
    def __init__(
        self,
        message: str,
        *,
        error_type: str = "delivery_error",
        http_status: int | None = None,
        retry_after: str | None = None,
    ):
        super().__init__(message)
        self.error_type = error_type
        self.http_status = http_status
        self.retry_after = retry_after


def receiver_url(port: int) -> str:
    host = "receiver" if in_container() and not in_cloud() else "127.0.0.1"
    return f"http://{host}:{port}/demo/receive"


def create_http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(5.0, connect=2.0, pool=2.0),
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        follow_redirects=False,
        trust_env=False,
    )


class DeliverySession:
    """Reuse one HTTP pool on one event loop for the lifetime of a worker."""

    def __init__(self) -> None:
        self.runner = asyncio.Runner()
        self.client: httpx.AsyncClient | None = None

    def get_client(self) -> httpx.AsyncClient:
        if self.client is None:
            self.client = create_http_client()
        return self.client

    def send(self, event: EventSubmission, port: int) -> OrderConfirmation:
        try:
            return self.runner.run(send_to_receiver(event, port, delivery_session=self))
        finally:
            if self.client is not None:
                # Keep connection state, but never carry receiver cookies into another event.
                self.client.cookies.clear()

    def close(self) -> None:
        try:
            if self.client is not None:
                self.runner.run(self.client.aclose())
        finally:
            self.runner.close()


async def send_to_receiver(
    event: EventSubmission, port: int, *, delivery_session: DeliverySession | None = None,
) -> OrderConfirmation:
    headers = {
        "Idempotency-Key": delivery_key(event.source, event.event_key),
        "Accept-Encoding": "identity",
    }
    http_status = None
    try:
        async with asyncio.timeout(HTTP_DEADLINE_SECONDS):
            # Lazy construction keeps cold setup inside the timed first delivery.
            client_context = nullcontext(delivery_session.get_client()) if delivery_session else create_http_client()
            async with client_context as client:
                async with client.stream(
                    "POST", receiver_url(port),
                    json=event.model_dump(), headers=headers,
                ) as response:
                    http_status = response.status_code
                    if http_status != 200:
                        hints = response.headers.get_list("Retry-After")
                        raise DeliveryError(
                            f"Receiver returned HTTP {http_status}.",
                            error_type="http_error",
                            retry_after=hints[0] if len(hints) == 1 else None,
                            http_status=http_status,
                        )

                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                            raise DeliveryError(
                                "Receiver response exceeded 4 KiB.",
                                error_type="invalid_response",
                                http_status=http_status,
                            )
                        body.extend(chunk)

                    result = OrderConfirmation.model_validate_json(body)
                    expected_order_id = event.payload.get("order_id")
                    if not isinstance(expected_order_id, str) or result.order_id != expected_order_id.strip():
                        raise DeliveryError(
                            "Receiver confirmed a different order.",
                            error_type="invalid_response",
                            http_status=http_status,
                        )
                    return result
    except (TimeoutError, httpx.TimeoutException) as error:
        raise DeliveryError(
            "Delivery timed out.", error_type="timeout", http_status=http_status
        ) from error
    except httpx.NetworkError as error:
        raise DeliveryError(
            "Could not complete the connection to the receiver.",
            error_type="connection_error",
            http_status=http_status,
        ) from error
    except httpx.HTTPError as error:
        raise DeliveryError(
            "Could not complete the HTTP request to the receiver.",
            error_type="transport_error",
            http_status=http_status,
        ) from error
    except ValidationError as error:
        raise DeliveryError(
            "Receiver returned an invalid confirmation.",
            error_type="invalid_response",
            http_status=http_status,
        ) from error


def process_claim(
    claim: Claim,
    database_engine: Engine,
    receiver_port: int,
    retryable_http_statuses: frozenset[int] = DEFAULT_RETRYABLE_HTTP_STATUSES,
    *, delivery_session: DeliverySession | None = None,
) -> OrderConfirmation:
    result = None
    failure = None
    started = perf_counter()
    try:
        submission = EventSubmission.model_validate(claim.submission)
        if delivery_session is None:
            result = asyncio.run(send_to_receiver(submission, receiver_port))
        else:
            result = delivery_session.send(submission, receiver_port)
    except ValidationError:
        failure = DeliveryError("Stored event is invalid.", error_type="invalid_event")
    except DeliveryError as error:
        failure = error

    duration_ms = round((perf_counter() - started) * 1000)
    retryable = failure is not None and is_retryable(
        failure.error_type, failure.http_status, retryable_http_statuses
    )
    saved = finish_claim(
        database_engine,
        claim,
        duration_ms=duration_ms,
        http_status=200 if failure is None else failure.http_status,
        error_type=None if failure is None else failure.error_type,
        error_message=None if failure is None else str(failure),
        retryable=retryable,
        retry_after=None if failure is None else failure.retry_after,
    )
    if not saved:
        raise DeliveryError("Result discarded because the delivery lease is no longer valid.")
    if failure is not None:
        raise failure
    return result


def deliver_event(event_id: UUID, database_engine: Engine, receiver_port: int) -> OrderConfirmation:
    claim = claim_due_event(database_engine, event_id, destination=receiver_url(receiver_port))
    if claim is not None:
        return process_claim(claim, database_engine, receiver_port)

    with Session(database_engine) as session:
        event = session.get(Event, event_id)
        if event is None:
            raise DeliveryError("Event ID was not found.")
        if event.status != "DELIVERED":
            raise DeliveryError(f"Event is not available for delivery. Current status: {event.status}.")
        receipt = session.get(ProcessedEvent, (event.source, event.event_key))
        if receipt is None:
            raise DeliveryError("Stored receiver confirmation was not found.")
        return OrderConfirmation.model_validate(receipt.business_result)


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
