# Worker crash recovery

## Reusable walkthrough

Observe a durable unfinished attempt, lease recovery and duplicate-safe replay.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Worker crash recovery**.

Stop the ordinary worker in its own terminal first. Run the external observer and type INTERRUPT DEMO WORKER. Then choose External worker restart and run. The observer interrupts only its child and starts a replacement.

**Expected and pass criteria.** The first attempt remains unfinished until lease expiry. The replacement writes an abandoned attempt and retries successfully, with one order and receipt.

**Beginner explanation.** Observe a durable unfinished attempt, lease recovery and duplicate-safe replay. The first attempt remains unfinished until lease expiry. The replacement writes an abandoned attempt and retries successfully, with one order and receipt.

**Interview question and answer.** What stops a stale worker from finalizing? Both the ownership token and unexpired lease must still match.

**Source code.** scripts/observe_lab_worker.py; backend/worker/queue.py: claim_due_event, recover_expired_lease, finish_claim

~~~powershell
.\.venv\Scripts\python.exe -m scripts.observe_lab_worker
~~~

Browser-only interruption is unavailable. The external observer requires confirmation and terminates only its own child worker. The isolated verification accesses eventguard_test. Normal demonstrations use eventguard_dev.

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### External Restart — PASSED

Run **c72a8217-a88a-49e0-9682-38da3aa17657**. Source **testing-lab-c72a8217a88a49e0968238da3aa17657**. Verification completed

- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — An unfinished attempt was observed and later abandoned after its lease expired

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 783bd89e-79e9-4efc-89ad-f8b10cfde77b · payment-01 | DELIVERED | 1 / 1 | #1 auto lease_expired at 2026-12-11T18:53:33.147308Z (None ms)<br>#2 auto 200 at 2026-12-11T18:54:03.514835Z (3243 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-c72a8217a88a49e0968238da3aa17657",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c72a8217a88a49e0968238da3aa17657-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "783bd89e-79e9-4efc-89ad-f8b10cfde77b",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/durability/durability_external_restart.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-c72a8217a88a49e0968238da3aa17657')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
