# Automatic retries

## Reusable walkthrough

Show that scheduling survives outside the HTTP call.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Automatic retries**.

Run Temporary 503, Temporary timeout, and Temporary 429 separately. Watch the waiting status and open the timeline.

**Expected and pass criteria.** The worker records the first failure, then resumes at or after the scheduled time when the receiver is normal.

**Beginner explanation.** Show that scheduling survives outside the HTTP call. The worker records the first failure, then resumes at or after the scheduled time when the receiver is normal.

**Interview question and answer.** What does a zero countdown mean? The retry has become due. The worker still needs to claim it.

**Source code.** backend/worker/retry_policy.py: backoff_delay; backend/worker/queue.py: finish_claim

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Unavailable — PASSED

Run **7ac2aacf-6d93-4952-8329-53f7a187d204**. Source **testing-lab-7ac2aacf6d934952832953f7a187d204**. Verification completed

- **Pass** — First delivery returns HTTP 503
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 1abc1287-df4e-4303-8eab-829ffc75a74c · payment-01 | DELIVERED | 1 / 1 | #1 auto 503 at 2026-12-11T18:42:37.379793Z (19 ms)<br>#2 auto 200 at 2026-12-11T18:42:42.553113Z (121 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-7ac2aacf6d934952832953f7a187d204",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-7ac2aacf6d934952832953f7a187d204-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "1abc1287-df4e-4303-8eab-829ffc75a74c",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/automatic_unavailable.png)

### Timeout — PASSED

Run **42b10b94-6382-4a03-8ed4-889809d43656**. Source **testing-lab-42b10b9463824a038ed4889809d43656**. Verification completed

- **Pass** — First attempt is a transport timeout with no HTTP status
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 99bf9dbd-9b94-4416-9b78-699b33b53eed · payment-01 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T18:42:56.093660Z (5125 ms)<br>#2 auto timeout at 2026-12-11T18:43:03.478705Z (5028 ms)<br>#3 auto 200 at 2026-12-11T18:43:11.519354Z (39 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-42b10b9463824a038ed4889809d43656",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-42b10b9463824a038ed4889809d43656-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "99bf9dbd-9b94-4416-9b78-699b33b53eed",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Rate Limit — PASSED

Run **2a81ed10-f7f2-4007-be46-289dd736ae89**. Source **testing-lab-2a81ed10f7f24007be46289dd736ae89**. Verification completed

- **Pass** — First delivery returns HTTP 429
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — No retry before the stored Retry-After time

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| ec93673a-4dcf-4022-bb18-05acb79746aa · payment-01 | DELIVERED | 1 / 1 | #1 auto 429 at 2026-12-11T18:43:25.449937Z (11 ms)<br>#2 auto 200 at 2026-12-11T18:43:35.598466Z (16 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-2a81ed10f7f24007be46289dd736ae89",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-2a81ed10f7f24007be46289dd736ae89-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "ec93673a-4dcf-4022-bb18-05acb79746aa",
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
WHERE e.source IN ('testing-lab-7ac2aacf6d934952832953f7a187d204', 'testing-lab-42b10b9463824a038ed4889809d43656', 'testing-lab-2a81ed10f7f24007be46289dd736ae89')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
