import asyncio
import json
import socket
from statistics import median
from time import perf_counter
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine
from backend.app.event_payload import payload_hash
from backend.app.event_schemas import EventSubmission
from backend.app.models import Event
from receiver.main import confirm_payment
from receiver.schemas import delivery_key

engine = create_database_engine("eventguard_dev")
with Session(engine) as session:
    stored = session.scalar(select(Event).where(Event.source == "ml-v2-normal").limit(1))
    payload = EventSubmission.model_validate(stored, from_attributes=True)
headers = {"Idempotency-Key": delivery_key(payload.source, payload.event_key)}
url = "http://127.0.0.1:8001/demo/receive"

async def profile_http():
    new_client, new_post, pooled_post = [], [], []
    for _ in range(8):
        start = perf_counter()
        async with httpx.AsyncClient(trust_env=False, timeout=5.0) as client:
            ready = perf_counter()
            response = await client.post(url, json=payload.model_dump(), headers=headers)
            response.raise_for_status()
            new_client.append((ready - start) * 1000)
            new_post.append((perf_counter() - ready) * 1000)
    async with httpx.AsyncClient(trust_env=False, timeout=5.0) as client:
        for _ in range(8):
            start = perf_counter()
            response = await client.post(url, json=payload.model_dump(), headers=headers)
            response.raise_for_status()
            pooled_post.append((perf_counter() - start) * 1000)
    return {"fresh_client_init_ms": new_client, "fresh_post_ms": new_post, "reused_post_ms": pooled_post}

results = asyncio.run(profile_http())
results["tcp_connect_ms"] = []
results["warmed_confirmation_rollback_ms"] = []
for _ in range(8):
    started = perf_counter()
    with socket.create_connection(("127.0.0.1", 8001), timeout=2):
        results["tcp_connect_ms"].append((perf_counter() - started) * 1000)
    key = uuid4().hex
    new = payload.model_copy(update={"source": "ml-v3-timing-rollback", "event_key": key,
                                    "payload": {**payload.payload, "order_id": key}})
    with Session(engine) as session:
        started = perf_counter()
        confirm_payment(session, new, payload_hash(new))
        session.rollback()
        results["warmed_confirmation_rollback_ms"].append((perf_counter() - started) * 1000)
print(json.dumps({k: {"median": round(median(v), 3), "samples": [round(a, 3) for a in v]}
                  for k, v in results.items()}, indent=2))
engine.dispose()
