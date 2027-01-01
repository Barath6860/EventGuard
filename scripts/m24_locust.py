"""Called only by scripts.m24_load with a disposable key and loopback target."""

import itertools
import os
import time
from pathlib import Path

from locust import HttpUser, between, events, task

from source.webhook import signed_json

profile = os.environ["M24_PROFILE"]
root = Path(os.environ["M24_TEMP"])
sequence = itertools.count()
journal = (root / "journal").open("w", buffering=1)
target = "http://127.0.0.1:8094"


@events.test_start.add_listener
def schedule(environment, **kwargs):
    global deadline
    deadline = time.monotonic() + int(os.environ["M24_DURATION"])


class Payment(HttpUser):
    host = target
    wait_time = between(18, 22) if profile in ("soak", "fresh") else between(2, 4)

    if profile in ("steady", "gradual"):
        wait_time = between(25, 35)

    def on_start(self):
        if self.host != target:
            raise RuntimeError("Loopback only")
        self.client.trust_env = False

    @task
    def payment(self):
        # Leave five seconds after scheduling ends for outstanding requests.
        if time.monotonic() >= deadline:
            return
        key = str(next(sequence))
        message = signed_json(
            {
                "source": "locust",
                "event_key": key,
                "event_type": "payment.succeeded",
                "payload": {
                    "order_id": "ORD-" + key,
                    "amount": 2000,
                    "currency": "INR",
                    "status": "payment_success",
                },
            }
        )
        if profile == "fresh":
            message["headers"]["Connection"] = "close"
        begin = time.perf_counter()
        print("start", key, file=journal)
        with self.client.post(
            "/api/events",
            data=message["content"],
            headers=message["headers"],
            timeout=30,
            catch_response=True,
            allow_redirects=False,
        ) as response:
            print(
                "end",
                key,
                response.status_code,
                (time.perf_counter() - begin) * 1000,
                file=journal,
            )
            if response.status_code != 202:
                response.failure(
                    f"HTTP {response.status_code}"
                    if response.status_code
                    else str(response.error)
                )
