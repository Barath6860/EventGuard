# Healthy traffic during retry wait

## Reusable walkthrough

Show that a delayed retry does not block other due work.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Healthy traffic during retry wait**.

Run Healthy payments during a hold. Open Worker completion order and compare finish times with the held payment's due time.

**Expected and pass criteria.** Three healthy payments finish before the held payment is due. The held event later recovers.

**Beginner explanation.** Show that a delayed retry does not block other due work. Three healthy payments finish before the held payment is due. The held event later recovers.

**Interview question and answer.** Does the worker deliver everything concurrently? No. It can choose other due work instead of sleeping for one waiting event.

**Source code.** backend/worker/queue.py: claim_due_event; backend/worker/worker.py: run_once

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Scheduled Wait — PASSED

Run **c6f002c9-abb7-494e-8977-533eab26efdc**. Source **testing-lab-c6f002c9abb7494e8977533eab26efdc**. Verification completed

- **Pass** — Three unrelated healthy payments finished before the scheduled retry was due
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — No retry before the stored Retry-After time

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| e1b6aed3-af90-4029-80b8-950d0233075c · payment-01 | DELIVERED | 1 / 1 | #1 auto 429 at 2026-12-11T18:56:34.962573Z (650 ms)<br>#2 auto 200 at 2026-12-11T18:56:58.408993Z (48 ms) |
| fda41cd8-d37c-47dd-aa98-e50f740c14b9 · payment-02 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:56:36.661645Z (109 ms) |
| a519427e-0bfc-4e5a-aa12-8735c3394a5b · payment-03 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:56:36.845066Z (14 ms) |
| e3405ba5-d4c4-4ad9-a919-b822e7e7872c · payment-04 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:56:36.873586Z (18 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-c6f002c9abb7494e8977533eab26efdc",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c6f002c9abb7494e8977533eab26efdc-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "e1b6aed3-af90-4029-80b8-950d0233075c",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c6f002c9abb7494e8977533eab26efdc",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c6f002c9abb7494e8977533eab26efdc-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "fda41cd8-d37c-47dd-aa98-e50f740c14b9",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c6f002c9abb7494e8977533eab26efdc",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c6f002c9abb7494e8977533eab26efdc-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a519427e-0bfc-4e5a-aa12-8735c3394a5b",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c6f002c9abb7494e8977533eab26efdc",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c6f002c9abb7494e8977533eab26efdc-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "e3405ba5-d4c4-4ad9-a919-b822e7e7872c",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/healthy_scheduled_wait.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-c6f002c9abb7494e8977533eab26efdc')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
