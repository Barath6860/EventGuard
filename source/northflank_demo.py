"""Seed real synthetic evidence through the private cloud routes."""

import os
from datetime import UTC, datetime
import time
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.models import AnomalyScore, DestinationCircuit, Event, MetricWindow
from backend.app.runtime import in_cloud
from source.webhook import signed_json


def wait_for(check, seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if result := check():
            return result
        time.sleep(0.5)
    raise RuntimeError("Demo evidence did not become ready within the time limit.")


def statuses(ids):
    with Session(engine) as session:
        return dict(session.execute(select(Event.id, Event.status).where(Event.id.in_(ids))).all())


def demo_windows(start):
    with Session(engine) as session:
        return session.execute(
            select(MetricWindow, AnomalyScore)
            .join(AnomalyScore, AnomalyScore.window_id == MetricWindow.id)
            .where(MetricWindow.window_start >= start, MetricWindow.attempt_count >= 5)
            .order_by(MetricWindow.window_start)
        ).all()


def main():
    if not in_cloud() or os.getenv("EVENTGUARD_DEMO_FAULTS") != "1":
        raise SystemExit("Run inside the private cloud service with the owned demo controls enabled.")

    token = Path(os.environ["EVENTGUARD_LAB_TOKEN_FILE"]).read_text(encoding="ascii").strip()
    owner = str(uuid4())
    source = f"cloud-demo-{owner}"
    start = datetime.now(UTC).replace(second=0, microsecond=0)
    counter = 0

    with httpx.Client(timeout=4, trust_env=False) as client:
        def fault(mode="normal", event_key=None, *, wide=False):
            config = {"mode": mode, "source": source, "event_key": event_key} if event_key else {"mode": "normal"}
            response = client.post("http://127.0.0.1:8001/demo/lab-fault",
                                   headers={"X-EventGuard-Lab": token},
                                   json={"owner": owner, "ttl_seconds": 45, "fault": config,
                                         "wide_mode": mode if wide else None})
            if response.status_code != 200:
                raise RuntimeError(f"Private receiver control returned HTTP {response.status_code}.")

        def submit():
            nonlocal counter
            counter += 1
            key = f"payment-{counter:02d}"
            body = {"source": source, "event_type": "payment.succeeded", "event_key": key,
                    "payload": {"order_id": f"{source}-{key}", "amount": 1500, "currency": "INR",
                                "status": "payment_success"}}
            response = client.post("http://127.0.0.1:8000/events", **signed_json(body))
            if response.status_code != 202:
                raise RuntimeError(f"Private intake returned HTTP {response.status_code}.")
            return UUID(response.json()["event_id"])

        def settle(ids, state):
            wait_for(lambda: list(statuses(ids).values()).count(state) == len(ids), 45)

        # Keep fast and slow deliveries in independent completed metric windows.
        if time.time() % 60 > 32:
            time.sleep(61 - time.time() % 60)
        normal = [submit() for _ in range(6)]
        settle(normal, "DELIVERED")
        time.sleep(61 - time.time() % 60)
        try:
            fault("slow", wide=True)
            slow = [submit() for _ in range(6)]
            settle(slow, "DELIVERED")
            fault("bad_request", f"payment-{counter + 1:02d}")
            rejected = submit()
            settle([rejected], "FAILED")
            fault("unavailable", wide=True)
            delayed = [submit() for _ in range(3)]
            def circuit_open():
                with Session(engine) as session:
                    return session.get_one(DestinationCircuit, "order-confirmation").state == "OPEN"
            wait_for(circuit_open, 20)
        finally:
            fault()
        settle(delayed, "DELIVERED")

    def evidence():
        rows = demo_windows(start)
        return rows if len(rows) >= 2 and any(score.is_anomaly for _, score in rows) else None
    windows = wait_for(evidence, 120)
    print(f"Seed source {source}: 15 delivered, 1 failed.")
    print("Observed windows:", [(w.attempt_count, w.p95_latency_ms, s.is_anomaly) for w, s in windows])


if __name__ == "__main__":
    main()
