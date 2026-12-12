from collections import Counter
from datetime import timedelta
from math import ceil
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.models import AnomalyAlert, DeliveryAttempt, Event
from backend.app.monitoring import event_detail, list_metrics
from backend.ml.metrics import TRANSPORT_ERRORS
from receiver.models import Order, ProcessedEvent
from receiver.schemas import delivery_key


MODEL_VERSION = "if-v2-d98e52d236ac428c"


def evidence(source):
    with Session(engine) as db:
        events = db.scalars(select(Event).where(Event.source == source).order_by(Event.created_at)).all()
        return [
            {
                **event_detail(event.id, db).model_dump(mode="json"),
                "order_id": event.payload.get("order_id"),
                "payment": event.payload,
                "idempotency_key": delivery_key(source, event.event_key),
                "lease_until": event.lease_until,
                "confirmed_orders": db.scalar(select(func.count()).select_from(Order).where(
                    Order.source == source, Order.event_key == event.event_key,
                )),
                "receipt": db.execute(select(ProcessedEvent.processed_at, ProcessedEvent.business_result).where(
                    ProcessedEvent.source == source, ProcessedEvent.event_key == event.event_key,
                )).mappings().first(),
            }
            for event in events
        ]


def summarize(events, submissions):
    statuses = Counter(event["status"] for event in events)
    attempts = [attempt for event in events for attempt in event["attempts"]]
    observed = sorted(
        attempt["duration_ms"] for attempt in attempts
        if attempt["duration_ms"] is not None and attempt["outcome"] in ("DELIVERED", "FAILED")
        and (attempt["http_status"] is not None or attempt["error_type"] in TRANSPORT_ERRORS)
    )
    return {
        "submitted": len(submissions), "accepted": sum(item["status"] == 202 for item in submissions),
        "unique_events": len(events), "delivered": statuses["DELIVERED"], "failed": statuses["FAILED"],
        "pending": len(events) - statuses["DELIVERED"] - statuses["FAILED"],
        "attempts": len(attempts),
        "automatic_retries": sum(a["attempt_no"] > 1 and not a["is_manual"] for a in attempts),
        "manual_retries": sum(a["is_manual"] for a in attempts),
        "confirmed_orders": sum(event["confirmed_orders"] for event in events),
        "receipts": sum(event["receipt"] is not None for event in events),
        "median_ms": median(observed) if observed else None,
        "p95_ms": observed[ceil(.95 * len(observed)) - 1] if observed else None,
    }


def window_evidence(destination, start, source):
    end = start + timedelta(minutes=1)
    with Session(engine) as db:
        items = list_metrics(db, destination=destination, model_version=MODEL_VERSION,
                             start_at=start, end_at=end, limit=1, offset=0).items
        if not items:
            return None
        window = items[0]
        outside = db.scalar(select(func.count()).select_from(DeliveryAttempt).join(Event).where(
            Event.source != source, DeliveryAttempt.destination == destination,
            DeliveryAttempt.finished_at >= start, DeliveryAttempt.finished_at < end,
        ))
        score = window.anomaly_score
        alert = db.get(AnomalyAlert, score.id) if score else None
        return {
            **window.model_dump(mode="json"), "other_attempts": outside,
            "alert": {
                "id": str(alert.score_id), "active": alert.active,
                "detected_at": alert.first_detected_at,
                "delay_ms": round((alert.first_detected_at - end).total_seconds() * 1000, 3),
            } if alert else None,
        }
