# Receiver modes

## Reusable walkthrough

Explore the real receiver simulator and payment validation.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Receiver modes**.

Run each subtest separately from Normal payment through Invalid payment (422).

**Expected and pass criteria.** HTTP 200 succeeds, 400 and 422 stop, 503 and 429 can recover, and transport timeout has no status code.

**Beginner explanation.** Explore the real receiver simulator and payment validation. HTTP 200 succeeds, 400 and 422 stop, 503 and 429 can recover, and transport timeout has no status code.

**Interview question and answer.** How is a receiver 422 different from an intake 422? Intake accepts a valid envelope. The receiver separately requires payload.status.

**Source code.** receiver/faults.py: before_confirmation, after_confirmation; receiver/main.py: confirm_payment

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Normal — PASSED

Run **d43086cd-85ae-4523-aff2-c536a695c52a**. Source **testing-lab-d43086cd85ae4523aff2c536a695c52a**. Verification completed

- **Pass** — First delivery returns HTTP 200
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — One automatic delivery

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| f764a4ca-bd1e-4c17-a2c2-f9c8221ccb44 · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:41:00.930266Z (290 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-d43086cd85ae4523aff2c536a695c52a",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d43086cd85ae4523aff2c536a695c52a-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "f764a4ca-bd1e-4c17-a2c2-f9c8221ccb44",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/receiver_normal.png)

### Unavailable — PASSED

Run **f06442df-99b2-46bf-84ed-9554a921509e**. Source **testing-lab-f06442df99b246bf84ed9554a921509e**. Verification completed

- **Pass** — First delivery returns HTTP 503
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 7fb013c8-4278-4cdb-adef-54f5d250e90d · payment-01 | DELIVERED | 1 / 1 | #1 auto 503 at 2026-12-11T18:41:04.357659Z (15 ms)<br>#2 auto 200 at 2026-12-11T18:41:09.522271Z (142 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-f06442df99b246bf84ed9554a921509e",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-f06442df99b246bf84ed9554a921509e-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "7fb013c8-4278-4cdb-adef-54f5d250e90d",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Slow — PASSED

Run **f62dc410-8704-49f2-90de-9a367baa2310**. Source **testing-lab-f62dc410870449f290de9a367baa2310**. Verification completed

- **Pass** — First delivery returns HTTP 200
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — One automatic delivery with at least 1900 ms latency

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| a1dc466c-0a54-4364-b994-382d5893957b · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:41:16.579390Z (2323 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-f62dc410870449f290de9a367baa2310",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-f62dc410870449f290de9a367baa2310-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a1dc466c-0a54-4364-b994-382d5893957b",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Timeout — PASSED

Run **1e194b00-cca4-4a89-b058-227dc4c6b497**. Source **testing-lab-1e194b00cca44a89b058227dc4c6b497**. Verification completed

- **Pass** — First attempt is a transport timeout with no HTTP status
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 1b64e069-5f5c-40e5-a8d3-81013479b9a9 · payment-01 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T18:41:28.180086Z (5203 ms)<br>#2 auto timeout at 2026-12-11T18:41:35.426028Z (5018 ms)<br>#3 auto 200 at 2026-12-11T18:41:42.495094Z (64 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-1e194b00cca44a89b058227dc4c6b497",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-1e194b00cca44a89b058227dc4c6b497-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "1b64e069-5f5c-40e5-a8d3-81013479b9a9",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Rate Limit — PASSED

Run **253d2c03-480e-4d85-a9ca-7bbfb4015e07**. Source **testing-lab-253d2c03480e4d85a9ca7bbfb4015e07**. Verification completed

- **Pass** — First delivery returns HTTP 429
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Delivered with one confirmed order and one receipt
- **Pass** — No retry before the stored Retry-After time

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 3ccb6267-bc23-43e3-901b-efe03f03c69c · payment-01 | DELIVERED | 1 / 1 | #1 auto 429 at 2026-12-11T18:41:45.604289Z (14 ms)<br>#2 auto 200 at 2026-12-11T18:41:55.732615Z (123 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-253d2c03480e4d85a9ca7bbfb4015e07",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-253d2c03480e4d85a9ca7bbfb4015e07-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "3ccb6267-bc23-43e3-901b-efe03f03c69c",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Bad Request — PASSED

Run **43fd9226-85c8-4f92-b9ae-fc9bed507687**. Source **testing-lab-43fd922685c84f92b9aefc9bed507687**. Verification completed

- **Pass** — First delivery returns HTTP 400
- **Pass** — Terminal failure, one attempt, no retry, order or receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| a0ba32ed-942a-46f4-b1cd-6b111be7752a · payment-01 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:42:02.164703Z (19 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-43fd922685c84f92b9aefc9bed507687",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-43fd922685c84f92b9aefc9bed507687-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a0ba32ed-942a-46f4-b1cd-6b111be7752a",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Post Commit — PASSED

Run **7dee21d8-d8a8-4c8a-9112-776f8efe4a5a**. Source **testing-lab-7dee21d8d8a84c8a9112776f8efe4a5a**. Verification completed

- **Pass** — First attempt is a transport timeout with no HTTP status
- **Pass** — First failure is retryable and records a next attempt
- **Pass** — Receiver committed before the client-side timeout
- **Pass** — Delivered with one confirmed order and one receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 03584f26-f8dc-40f3-b556-d3614cab449d · payment-01 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T18:42:07.279726Z (5033 ms)<br>#2 auto 200 at 2026-12-11T18:42:13.431553Z (129 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-7dee21d8d8a84c8a9112776f8efe4a5a",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-7dee21d8d8a84c8a9112776f8efe4a5a-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "03584f26-f8dc-40f3-b556-d3614cab449d",
      "status": "PENDING"
    }
  }
]
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Invalid — PASSED

Run **9e2dbd83-4b6c-4083-9fb5-37a95d98acdc**. Source **testing-lab-9e2dbd834b6c40839fb537a95d98acdc**. Verification completed

- **Pass** — First delivery returns HTTP 422
- **Pass** — Terminal failure, one attempt, no retry, order or receipt

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| a9a6ddbc-a8e2-4ce7-b79b-b7ca40f2d355 · payment-01 | FAILED | 0 / 0 | #1 auto 422 at 2026-12-11T18:42:15.587786Z (12 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-9e2dbd834b6c40839fb537a95d98acdc",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-9e2dbd834b6c40839fb537a95d98acdc-payment-01",
        "amount": 1500,
        "currency": "INR"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a9a6ddbc-a8e2-4ce7-b79b-b7ca40f2d355",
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
WHERE e.source IN ('testing-lab-d43086cd85ae4523aff2c536a695c52a', 'testing-lab-f06442df99b246bf84ed9554a921509e', 'testing-lab-f62dc410870449f290de9a367baa2310', 'testing-lab-1e194b00cca44a89b058227dc4c6b497', 'testing-lab-253d2c03480e4d85a9ca7bbfb4015e07', 'testing-lab-43fd922685c84f92b9aefc9bed507687', 'testing-lab-7dee21d8d8a84c8a9112776f8efe4a5a', 'testing-lab-9e2dbd834b6c40839fb537a95d98acdc')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
