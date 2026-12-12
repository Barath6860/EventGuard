# Transaction rollback

## Reusable walkthrough

Prove atomicity with an actual unique order conflict.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Transaction rollback**.

Run Repeat the order ID. Expand the recorded checkpoints and both generated events.

**Expected and pass criteria.** Two distinct events are accepted. The receiver returns 409 for the second and rolls back its new receipt. The first order and receipt remain.

**Beginner explanation.** Prove atomicity with an actual unique order conflict. Two distinct events are accepted. The receiver returns 409 for the second and rolls back its new receipt. The first order and receipt remain.

**Interview question and answer.** Why is the second intake record still present? It was committed in a separate transaction that the receiver rollback cannot undo.

**Source code.** receiver/main.py: receive_payment, confirm_payment; receiver/models.py: Order, ProcessedEvent

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Same Order — PASSED

Run **f62f16e8-fa0a-461e-a1bb-ca2e6fa53cb5**. Source **testing-lab-f62f16e8fa0a461ea1bbca2e6fa53cb5**. Verification completed

- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — Receiver returns 409 and rolls back the second receipt while the intake and failed attempt remain

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 4518a23d-728f-42d7-90d8-8fbf83c1b41f · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:49:04.053105Z (192 ms) |
| 1c75b515-5721-4a1a-9037-4b3423bef0a7 · payment-02 | FAILED | 0 / 0 | #1 auto 409 at 2026-12-11T18:49:05.280015Z (34 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-f62f16e8fa0a461ea1bbca2e6fa53cb5",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-f62f16e8fa0a461ea1bbca2e6fa53cb5-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "4518a23d-728f-42d7-90d8-8fbf83c1b41f",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-f62f16e8fa0a461ea1bbca2e6fa53cb5",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-f62f16e8fa0a461ea1bbca2e6fa53cb5-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "1c75b515-5721-4a1a-9037-4b3423bef0a7",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/rollback_same_order.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-f62f16e8fa0a461ea1bbca2e6fa53cb5')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
