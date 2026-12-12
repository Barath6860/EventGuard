# Changed-content conflict

## Reusable walkthrough

Detect a changed payment under an existing identity.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Changed-content conflict**.

Run Different amount. Open both intake responses and the generated event.

**Expected and pass criteria.** 1500 is accepted with 202. A valid request with amount 2500 and the same identity returns 409. The original payment stays at 1500.

**Beginner explanation.** Detect a changed payment under an existing identity. 1500 is accepted with 202. A valid request with amount 2500 and the same identity returns 409. The original payment stays at 1500.

**Interview question and answer.** Why use a canonical hash? Equivalent JSON has the same fingerprint regardless of object key order.

**Source code.** backend/app/events.py: accept_event; backend/app/event_payload.py: payload_hash

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Changed Content — PASSED

Run **2679cf6a-e223-468a-bb36-86fb73fd4573**. Source **testing-lab-2679cf6ae223468abb3686fb73fd4573**. Verification completed

- **Pass** — Second intake response is HTTP 409
- **Pass** — Original event and payment retained, one intake row and one attempt
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 6081f12a-4e37-4fe2-b432-24d528d51e9e · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:42:32.667872Z (126 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-2679cf6ae223468abb3686fb73fd4573",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-2679cf6ae223468abb3686fb73fd4573-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "6081f12a-4e37-4fe2-b432-24d528d51e9e",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-2679cf6ae223468abb3686fb73fd4573",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-2679cf6ae223468abb3686fb73fd4573-payment-01",
        "amount": 2500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 409,
    "response": {
      "detail": "This source and event key already identify a different event."
    }
  }
]
~~~

</details>

[Chrome screenshot](media/conflict_changed_content.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-2679cf6ae223468abb3686fb73fd4573')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
