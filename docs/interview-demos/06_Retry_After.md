# Retry-After

## Reusable walkthrough

Compare a scheduled retry and a hold that stops automatic attempts.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Retry-After**.

Run Within the cap with 10 seconds. Run Above the cap with 35 seconds. Click Verify early retry is rejected promptly. After the hold, click Open event details → Retry event → Confirm retry.

**Expected and pass criteria.** The worker never retries before the stored time. The above-cap case returns 409 on the early request and recovers after manual retry.

**Beginner explanation.** Compare a scheduled retry and a hold that stops automatic attempts. The worker never retries before the stored time. The above-cap case returns 409 on the early request and recovers after manual retry.

**Interview question and answer.** How is Retry-After different from backoff? The receiver sets a minimum time. Backoff is the worker's own spacing policy.

**Source code.** backend/worker/retry_policy.py: retry_not_before; backend/worker/queue.py: finish_claim

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Within Cap — PASSED

Run **a04a911f-a492-4f72-a198-c462a56bd518**. Source **testing-lab-a04a911fa4924f72a198c462a56bd518**. Verification completed

- **Pass** — First delivery returns HTTP 429
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — No retry before the stored Retry-After time

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| c53f8827-1c31-4205-8e49-ebd032f697a4 · payment-01 | DELIVERED | 1 / 1 | #1 auto 429 at 2026-12-11T18:51:38.562333Z (14 ms)<br>#2 auto 200 at 2026-12-11T18:51:48.726652Z (35 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-a04a911fa4924f72a198c462a56bd518",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-a04a911fa4924f72a198c462a56bd518-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "c53f8827-1c31-4205-8e49-ebd032f697a4",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/retry_after_within_cap.png)

### Above Cap — PASSED

Run **d0c8ba64-1e55-4c27-9f2f-c535676c7121**. Source **testing-lab-d0c8ba641e554c279f2fc535676c7121**. Verification completed

- **Pass** — HTTP 429 stops automatic scheduling above the 30-second cap
- **Pass** — Early manual retry was rejected with HTTP 409 and no slot consumed
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — No retry before the stored Retry-After time
- **Pass** — Attempt two was manual

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 353a8e79-f3a9-4a37-9ab5-4e02487c1ab3 · payment-01 | DELIVERED | 1 / 1 | #1 auto 429 at 2026-12-11T18:51:53.828292Z (13 ms)<br>#2 manual 200 at 2026-12-11T18:52:33.504874Z (94 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-d0c8ba641e554c279f2fc535676c7121",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d0c8ba641e554c279f2fc535676c7121-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "353a8e79-f3a9-4a37-9ab5-4e02487c1ab3",
      "status": "PENDING"
    }
  },
  {
    "label": "Early retry",
    "request": {
      "expected_attempt_count": 1
    },
    "status": 409,
    "response": {
      "detail": "Retry-After hold is still active."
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
WHERE e.source IN ('testing-lab-a04a911fa4924f72a198c462a56bd518', 'testing-lab-d0c8ba641e554c279f2fc535676c7121')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
