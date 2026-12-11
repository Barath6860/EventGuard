"""Compare fresh and pooled worker HTTP delivery against one saved confirmation."""

import asyncio
import json
from statistics import median
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine
from backend.app.event_schemas import EventSubmission
from backend.app.models import Event
from backend.worker import delivery


def measure(send, payment):
    setup, elapsed = [], []
    create_client = delivery.create_http_client

    def tracked_client():
        started = perf_counter()
        client = create_client()
        setup.append((perf_counter() - started) * 1000)
        return client

    with patch.object(delivery, "create_http_client", tracked_client):
        for _ in range(8):
            started = perf_counter()
            assert send(payment).status == "CONFIRMED"
            elapsed.append((perf_counter() - started) * 1000)
    return {
        "clients_created": len(setup), "client_creation_median_ms": median(setup),
        "delivery_median_ms": median(elapsed), "first_delivery_ms": elapsed[0],
        "subsequent_delivery_median_ms": median(elapsed[1:]), "delivery_samples_ms": elapsed,
    }


def main():
    engine = create_database_engine("eventguard_dev")
    try:
        with Session(engine) as session:
            stored = session.scalar(select(Event).where(Event.source == "ml-v2-normal").limit(1))
            payment = EventSubmission.model_validate(stored, from_attributes=True)
        fresh = measure(lambda event: asyncio.run(delivery.send_to_receiver(event, 8001)), payment)
        pool = delivery.DeliverySession()
        try:
            pooled = measure(lambda event: pool.send(event, 8001), payment)
        finally:
            pool.close()
        print(json.dumps({"fresh": fresh, "pooled": pooled}, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
