# Attempt budget

## Reusable walkthrough

Verify six automatic attempts, two manual slots, and a successful manual rescue separately.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Attempt budget**.

Choose Exhaust all eight attempts. After attempt six, click Open event details → Retry event → Confirm retry twice, awaiting completion each time. Click Verify ninth reservation is rejected. Then run Manual recovery and schedule one manual retry.

**Expected and pass criteria.** Eight failed attempts leave zero slots and a 409 ninth reservation. The separate manual recovery returns HTTP 200.

**Beginner explanation.** Verify six automatic attempts, two manual slots, and a successful manual rescue separately. Eight failed attempts leave zero slots and a 409 ninth reservation. The separate manual recovery returns HTTP 200.

**Interview question and answer.** Why can't frontend disabling enforce a budget by itself? Concurrent callers can bypass UI state. The backend serializes the reservation and checks counts.

**Source code.** backend/worker/queue.py: MAX_ATTEMPTS, MAX_MANUAL_ATTEMPTS; backend/app/manual_retry.py: schedule_retry

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Exhaust — PASSED

Run **6071a451-5cfd-4aae-90a1-ccec719c6238**. Source **testing-lab-6071a4515cfd4aae90a1ccec719c6238**. Verification completed

- **Pass** — Six automatic HTTP 503 attempts and two manual slots remain
- **Pass** — Five persisted delays respect the nominal backoff plus up to 25% jitter
- **Pass** — Eight HTTP 503 attempts, exactly two manual and no slot remaining
- **Pass** — Reservation returned 409 and eight attempts remain

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| dccefd45-e3f6-4d5f-ba37-280037a9ebf0 · payment-01 | FAILED | 0 / 0 | #1 auto 503 at 2026-12-11T18:43:40.698663Z (16 ms)<br>#2 auto 503 at 2026-12-11T18:43:42.044264Z (70 ms)<br>#3 auto 503 at 2026-12-11T18:43:44.171759Z (22 ms)<br>#4 auto 503 at 2026-12-11T18:43:49.268977Z (15 ms)<br>#5 auto 503 at 2026-12-11T18:43:59.383629Z (11 ms)<br>#6 auto 503 at 2026-12-11T18:44:17.268485Z (14 ms)<br>#7 manual 503 at 2026-12-11T18:44:19.599526Z (11 ms)<br>#8 manual 503 at 2026-12-11T18:44:21.363274Z (10 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-6071a4515cfd4aae90a1ccec719c6238",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6071a4515cfd4aae90a1ccec719c6238-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "dccefd45-e3f6-4d5f-ba37-280037a9ebf0",
      "status": "PENDING"
    }
  },
  {
    "label": "Attempt nine",
    "request": {
      "expected_attempt_count": 8
    },
    "status": 409,
    "response": {
      "detail": "Manual retry budget is exhausted."
    }
  }
]
~~~

</details>

[Chrome screenshot](media/budget_exhaust.png)

### Manual Recovery — PASSED

Run **002e0904-552a-40cc-b1ab-c669a3339f7c**. Source **testing-lab-002e0904552a40ccb1abc669a3339f7c**. Verification completed

- **Pass** — Six automatic HTTP 503 attempts and two manual slots remain
- **Pass** — Five persisted delays respect the nominal backoff plus up to 25% jitter
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — Only one manual slot was used on the original event

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 545913ed-bb15-42d0-bc6a-e2a0a6452bf9 · payment-01 | DELIVERED | 1 / 1 | #1 auto 503 at 2026-12-11T18:44:25.409872Z (7 ms)<br>#2 auto 503 at 2026-12-11T18:44:26.667513Z (10 ms)<br>#3 auto 503 at 2026-12-11T18:44:29.472202Z (20 ms)<br>#4 auto 503 at 2026-12-11T18:44:34.623378Z (112 ms)<br>#5 auto 503 at 2026-12-11T18:44:43.879224Z (46 ms)<br>#6 auto 503 at 2026-12-11T18:45:02.167282Z (47 ms)<br>#7 manual 200 at 2026-12-11T18:45:07.536978Z (284 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-002e0904552a40ccb1abc669a3339f7c",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-002e0904552a40ccb1abc669a3339f7c-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "545913ed-bb15-42d0-bc6a-e2a0a6452bf9",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-6071a4515cfd4aae90a1ccec719c6238', 'testing-lab-002e0904552a40ccb1abc669a3339f7c')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
