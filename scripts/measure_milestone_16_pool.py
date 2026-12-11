"""Compare equal duplicate-safe HTTP replay workloads with the real receiver."""

import argparse
import asyncio
import json
from math import ceil
from pathlib import Path
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine
from backend.app.event_schemas import EventSubmission
from backend.app.models import Event
from backend.worker import delivery
from scripts.profile_delivery_pool import measure


def pooled(event, port):
    pool = delivery.DeliverySession()
    try:
        return measure(lambda payload: pool.send(payload, port), event)
    finally:
        pool.close()


def summarize(runs):
    elapsed = [sample for run in runs for sample in run["delivery_samples_ms"]]
    warm = [sample for run in runs for sample in run["delivery_samples_ms"][1:]]
    return {
        "samples": len(elapsed), "clients_created": sum(run["clients_created"] for run in runs),
        "client_setup_run_median_ms": median(run["client_creation_median_ms"] for run in runs),
        "first_delivery_ms": median(run["first_delivery_ms"] for run in runs),
        "delivery_median_ms": median(elapsed), "p95_ms": sorted(elapsed)[ceil(.95 * len(elapsed)) - 1],
        "warm_median_ms": median(warm), "serial_deliveries_per_s": len(elapsed) / (sum(elapsed) / 1000),
        "delivery_samples_ms": elapsed, "runs": runs,
    }


def main(source, port, path):
    engine = create_database_engine("eventguard_dev")
    try:
        with Session(engine) as session:
            row = session.scalar(select(Event).where(Event.source == source, Event.status == "DELIVERED")
                                 .order_by(Event.created_at).limit(1))
            event = EventSubmission.model_validate(row, from_attributes=True)
        methods = {
            "fresh": lambda: measure(lambda payload: asyncio.run(delivery.send_to_receiver(payload, port)), event),
            "pooled": lambda: pooled(event, port),
        }
        runs = {mode: [] for mode in methods}
        for order in (("fresh", "pooled"), ("pooled", "fresh")):
            for mode in order:
                runs[mode].append(methods[mode]())
        result = {mode: summarize(runs[mode]) for mode in runs}
        result["source"] = source
        result["event_key"] = event.event_key
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Use a completed synthetic experiment source.")
    parser.add_argument("--receiver-port", type=int, default=8001)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    main(args.source, args.receiver_port, args.output)
