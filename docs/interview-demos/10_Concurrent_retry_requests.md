# Concurrent retry reservations

## Reusable walkthrough

Race two authenticated reservation requests and check a stale count.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Concurrent retry reservations**.

Choose Competing reservations and run. When the operator prompt appears, click Send competing retry requests and expand HTTP evidence.

**Expected and pass criteria.** One concurrent request returns 202, the other 409, and the stale count returns 409. Only one manual attempt executes.

**Beginner explanation.** Race two authenticated reservation requests and check a stale count. One concurrent request returns 202, the other 409, and the stale count returns 409. Only one manual attempt executes.

**Interview question and answer.** Why does one request win? Both lock the same event row. The second sees the state that the first already committed.

**Source code.** backend/app/testing_lab.py: verify; backend/app/manual_retry.py: schedule_retry

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Retry Race — PASSED

Run **f8add4f5-1504-480f-8be9-2a49a2bd8305**. Source **testing-lab-f8add4f51504480f8be92a49a2bd8305**. Verification completed

- **Pass** — Six automatic HTTP 503 attempts and two manual slots remain
- **Pass** — Five persisted delays respect the nominal backoff plus up to 25% jitter
- **Pass** — Two concurrent reservations returned 202 and 409, and the stale request returned 409
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — Only one manual slot was used on the original event

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 1a6d24b8-4a44-4af4-821e-3c5dacaae7ef · payment-01 | DELIVERED | 1 / 1 | #1 auto 503 at 2026-12-11T18:49:10.406494Z (54 ms)<br>#2 auto 503 at 2026-12-11T18:49:12.521749Z (43 ms)<br>#3 auto 503 at 2026-12-11T18:49:15.601831Z (221 ms)<br>#4 auto 503 at 2026-12-11T18:49:21.507504Z (37 ms)<br>#5 auto 503 at 2026-12-11T18:49:31.408806Z (14 ms)<br>#6 auto 503 at 2026-12-11T18:49:49.729246Z (12 ms)<br>#7 manual 200 at 2026-12-11T18:49:53.837473Z (59 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-f8add4f51504480f8be92a49a2bd8305",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-f8add4f51504480f8be92a49a2bd8305-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "1a6d24b8-4a44-4af4-821e-3c5dacaae7ef",
      "status": "PENDING"
    }
  },
  {
    "label": "Request A",
    "request": {
      "expected_attempt_count": 6
    },
    "status": 409,
    "response": {
      "detail": "Event changed or is not available for manual retry."
    }
  },
  {
    "label": "Request B",
    "request": {
      "expected_attempt_count": 6
    },
    "status": 202,
    "response": {
      "event_id": "1a6d24b8-4a44-4af4-821e-3c5dacaae7ef",
      "status": "RETRY_SCHEDULED",
      "next_attempt_at": "2026-12-11T18:49:53.611877Z",
      "attempt_count": 6,
      "manual_retry_count": 1
    }
  },
  {
    "label": "Stale request",
    "request": {
      "expected_attempt_count": 5
    },
    "status": 409,
    "response": {
      "detail": "Event changed or is not available for manual retry."
    }
  }
]
~~~

</details>

[Chrome screenshot](media/concurrent_retry_race.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-f8add4f51504480f8be92a49a2bd8305')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
