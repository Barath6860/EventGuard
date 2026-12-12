# Idempotency

## Reusable walkthrough

Protect intake and the business operation separately.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Idempotency**.

Run Duplicate intake. Then run Duplicate delivery. Compare the intake IDs, stable key, delivery timeline, order and receipt counts.

**Expected and pass criteria.** The same submission returns the original ID. A post-commit timeout leads to another attempt and still leaves one order and receipt.

**Beginner explanation.** Protect intake and the business operation separately. The same submission returns the original ID. A post-commit timeout leads to another attempt and still leaves one order and receipt.

**Interview question and answer.** Does this guarantee exactly-once network delivery? No. The receiver protects the business effect even if delivery is repeated.

**Source code.** backend/app/events.py: accept_event; receiver/main.py: confirm_payment; receiver/schemas.py: delivery_key

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Duplicate Intake — PASSED

Run **78a28d3f-41ec-47f1-9f7f-7058a21db61d**. Source **testing-lab-78a28d3f41ec47f19f7f7058a21db61d**. Verification completed

- **Pass** — Second intake response is HTTP 202
- **Pass** — Both submissions returned the original event ID
- **Pass** — Original event and payment retained, one intake row and one attempt
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 104320b0-660c-4900-b52b-c865eeac25a5 · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:42:17.196567Z (18 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-78a28d3f41ec47f19f7f7058a21db61d",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-78a28d3f41ec47f19f7f7058a21db61d-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "104320b0-660c-4900-b52b-c865eeac25a5",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-78a28d3f41ec47f19f7f7058a21db61d",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-78a28d3f41ec47f19f7f7058a21db61d-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "104320b0-660c-4900-b52b-c865eeac25a5",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/idempotency_duplicate_intake.png)

### Duplicate Receiver — PASSED

Run **10cd0667-18f1-434e-8022-2868b1234cd7**. Source **testing-lab-10cd066718f1434e80222868b1234cd7**. Verification completed

- **Pass** — First attempt is a transport timeout with no HTTP status
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Receiver committed before the client-side timeout
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| c64ce97a-48d7-4cf5-976d-5616ed9cc0c6 · payment-01 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T18:42:19.652807Z (5041 ms)<br>#2 auto 200 at 2026-12-11T18:42:25.831074Z (57 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-10cd066718f1434e80222868b1234cd7",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-10cd066718f1434e80222868b1234cd7-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "c64ce97a-48d7-4cf5-976d-5616ed9cc0c6",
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
WHERE e.source IN ('testing-lab-78a28d3f41ec47f19f7f7058a21db61d', 'testing-lab-10cd066718f1434e80222868b1234cd7')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
