# ML window eligibility

## Reusable walkthrough

Distinguish empty, sparse, normal eligible and abnormal eligible windows.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → ML window eligibility**.

Run all four subtests separately. For a new database, run one normal payment first to establish the receiver series. Do not send unrelated traffic during the window.

**Expected and pass criteria.** Zero observations give NULL rates and P95. Three observations give rates but no P95 or classification. Eligible windows are eventually scored if model and telemetry are ready.

**Beginner explanation.** Distinguish empty, sparse, normal eligible and abnormal eligible windows. Zero observations give NULL rates and P95. Three observations give rates but no P95 or classification. Eligible windows are eventually scored if model and telemetry are ready.

**Interview question and answer.** Does unscored mean normal? No. An unscored window has no classification.

**Source code.** backend/ml/metrics.py: summarize_window; backend/ml/scoring.py: score_completed_windows

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Empty — PASSED

Run **98d19b40-7028-4a81-b5d9-4624c182c9c0**. Source **testing-lab-98d19b4070284a81b5d94624c182c9c0**. Verification completed

- **Pass** — Correct observed count, NULL P95, expected rates and no ML classification

<details><summary>Actual metric window, score and alert</summary>

~~~json
{
  "attempt_count": 0,
  "abandoned_count": 0,
  "error_rate": null,
  "timeout_rate": null,
  "p95_latency_ms": null,
  "retry_rate": null,
  "id": "8171d02d-445b-4bfb-9cd0-af824b6a10c2",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T19:01:00Z",
  "window_end": "2026-12-11T19:02:00Z",
  "revision": 1,
  "eligible": false,
  "anomaly_score": null,
  "other_attempts": 0,
  "alert": null
}
~~~

</details>

[Chrome screenshot](media/eligibility_empty.png)

### Sparse — PASSED

Run **7bd07f95-97ba-4a2f-865a-8cf40a04be5d**. Source **testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d**. Verification completed

- **Pass** — payment-01: observed normal in the target window
- **Pass** — payment-02: observed normal in the target window
- **Pass** — payment-03: observed normal in the target window
- **Pass** — Correct observed count, NULL P95, expected rates and no ML classification

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 4738c258-a575-438f-ab11-d7d666c34e11 · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:03:00.841231Z (192 ms) |
| 2763545b-d435-4f91-8c20-32078799c274 · payment-02 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:03:01.989390Z (39 ms) |
| a011f457-148d-4b43-86a3-d33e2946a3d9 · payment-03 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:03:03.077339Z (21 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "4738c258-a575-438f-ab11-d7d666c34e11",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "2763545b-d435-4f91-8c20-32078799c274",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a011f457-148d-4b43-86a3-d33e2946a3d9",
      "status": "PENDING"
    }
  }
]
~~~

</details>

<details><summary>Actual metric window, score and alert</summary>

~~~json
{
  "attempt_count": 3,
  "abandoned_count": 0,
  "error_rate": 0,
  "timeout_rate": 0,
  "p95_latency_ms": null,
  "retry_rate": 0,
  "id": "a8e4f630-5d1b-420a-a5cc-f44c8fde2949",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T19:03:00Z",
  "window_end": "2026-12-11T19:04:00Z",
  "revision": 1,
  "eligible": false,
  "anomaly_score": null,
  "other_attempts": 0,
  "alert": null
}
~~~

</details>

[Chrome screenshot](media/eligibility_sparse.png)

### Normal — PASSED

Run **47f8ef1e-35b3-43ac-8800-1cf39ed28a41**. Source **testing-lab-47f8ef1e35b343ac88001cf39ed28a41**. Verification completed

- **Pass** — payment-01: observed normal in the target window
- **Pass** — payment-02: observed normal in the target window
- **Pass** — payment-03: observed normal in the target window
- **Pass** — payment-04: observed normal in the target window
- **Pass** — payment-05: observed normal in the target window
- **Pass** — payment-06: observed normal in the target window
- **Pass** — Window is eligible and has a current model score
- **Pass** — Normal classification
- **Pass** — Alert matches the stored classification

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| a952da17-8631-4bdd-9c75-4a26c3b36ad5 · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:05:01.311412Z (31 ms) |
| 443b6f18-437f-48b2-87eb-3c2056ad21fc · payment-02 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:05:02.366887Z (154 ms) |
| d2e9e66f-65a9-48eb-b89c-63d1c4553051 · payment-03 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:05:03.675443Z (121 ms) |
| b4f1d462-a757-4980-828f-e5ec548a3237 · payment-04 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:05:04.892180Z (17 ms) |
| f99578f4-3699-4e6c-95b0-a33bb89131ce · payment-05 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:05:05.459305Z (13 ms) |
| 3c7d1e46-47b7-46c9-93dc-fb83ea2c8899 · payment-06 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:05:05.950815Z (14 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a952da17-8631-4bdd-9c75-4a26c3b36ad5",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "443b6f18-437f-48b2-87eb-3c2056ad21fc",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "d2e9e66f-65a9-48eb-b89c-63d1c4553051",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "b4f1d462-a757-4980-828f-e5ec548a3237",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41",
      "event_key": "payment-05",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41-payment-05",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "f99578f4-3699-4e6c-95b0-a33bb89131ce",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41",
      "event_key": "payment-06",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-47f8ef1e35b343ac88001cf39ed28a41-payment-06",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "3c7d1e46-47b7-46c9-93dc-fb83ea2c8899",
      "status": "PENDING"
    }
  }
]
~~~

</details>

<details><summary>Actual metric window, score and alert</summary>

~~~json
{
  "attempt_count": 6,
  "abandoned_count": 0,
  "error_rate": 0,
  "timeout_rate": 0,
  "p95_latency_ms": 154,
  "retry_rate": 0,
  "id": "f5df4576-fe7c-45fe-af9b-c8e771893f54",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T19:05:00Z",
  "window_end": "2026-12-11T19:06:00Z",
  "revision": 1,
  "eligible": true,
  "anomaly_score": {
    "id": "d277d35c-530d-4c5a-bba1-3d79dd990b88",
    "model_version": "if-v2-d98e52d236ac428c",
    "window_revision": 1,
    "score": 0.008657755871246564,
    "threshold": -0.018367479674222253,
    "is_anomaly": false,
    "scored_at": "2026-12-11T19:06:00.701202Z"
  },
  "other_attempts": 0,
  "alert": null
}
~~~

</details>

[Chrome screenshot](media/eligibility_normal.png)

### Abnormal — PASSED

Run **6e9771d3-e3f6-4b04-a965-528a39aac9ae**. Source **testing-lab-6e9771d3e3f64b04a965528a39aac9ae**. Verification completed

- **Pass** — payment-01: observed slow in the target window
- **Pass** — payment-02: observed slow in the target window
- **Pass** — payment-03: observed slow in the target window
- **Pass** — payment-04: observed slow in the target window
- **Pass** — payment-05: observed slow in the target window
- **Pass** — payment-06: observed slow in the target window
- **Pass** — Window is eligible and has a current model score
- **Pass** — Anomalous classification
- **Pass** — Alert matches the stored classification

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 2486c35b-4a0a-4a76-ae49-88f54475bfcc · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:07:01.500403Z (2043 ms) |
| 05959dc8-596a-486d-9ce6-d970ea39c20f · payment-02 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:07:06.627366Z (2065 ms) |
| 8e0c17c1-e4bb-40e4-960e-d96f2670a9e0 · payment-03 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:07:11.764336Z (2028 ms) |
| fa501847-0b0c-458d-8516-a638c1b72575 · payment-04 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:07:16.858329Z (2027 ms) |
| 9cf88cd8-8f67-4b95-a65b-1ef8485b27ae · payment-05 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:07:22.960110Z (2044 ms) |
| 1ced9024-a728-4dae-ac6f-ef2042693d1e · payment-06 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T19:07:28.073959Z (2062 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "2486c35b-4a0a-4a76-ae49-88f54475bfcc",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "05959dc8-596a-486d-9ce6-d970ea39c20f",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "8e0c17c1-e4bb-40e4-960e-d96f2670a9e0",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "fa501847-0b0c-458d-8516-a638c1b72575",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae",
      "event_key": "payment-05",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae-payment-05",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "9cf88cd8-8f67-4b95-a65b-1ef8485b27ae",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae",
      "event_key": "payment-06",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-6e9771d3e3f64b04a965528a39aac9ae-payment-06",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "1ced9024-a728-4dae-ac6f-ef2042693d1e",
      "status": "PENDING"
    }
  }
]
~~~

</details>

<details><summary>Actual metric window, score and alert</summary>

~~~json
{
  "attempt_count": 6,
  "abandoned_count": 0,
  "error_rate": 0,
  "timeout_rate": 0,
  "p95_latency_ms": 2065,
  "retry_rate": 0,
  "id": "485d6559-5a6e-45a0-b609-bd77cad19159",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T19:07:00Z",
  "window_end": "2026-12-11T19:08:00Z",
  "revision": 1,
  "eligible": true,
  "anomaly_score": {
    "id": "bb93940b-bc3d-4a61-b526-1af43ea7fe35",
    "model_version": "if-v2-d98e52d236ac428c",
    "window_revision": 1,
    "score": -0.09094238677658162,
    "threshold": -0.018367479674222253,
    "is_anomaly": true,
    "scored_at": "2026-12-11T19:08:00.614190Z"
  },
  "other_attempts": 0,
  "alert": {
    "id": "bb93940b-bc3d-4a61-b526-1af43ea7fe35",
    "active": true,
    "detected_at": "2026-12-11T19:08:00.614190+00:00",
    "delay_ms": 614.19
  }
}
~~~

</details>

[Chrome screenshot](media/eligibility_abnormal.png)

## Optional pgAdmin verification

Run this read-only query on the database used by the evidence.

~~~sql
SELECT e.id,e.source,e.event_key,e.status,e.payload,a.attempt_no,a.http_status,
       a.error_type,a.is_manual,a.started_at,a.finished_at,a.next_attempt_at,a.retry_not_before,
       (SELECT count(*) FROM receiver.orders o WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders,
       (SELECT count(*) FROM receiver.processed_events p WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts
FROM public.events e LEFT JOIN public.delivery_attempts a ON a.event_id=e.id
WHERE e.source IN ('testing-lab-98d19b4070284a81b5d94624c182c9c0', 'testing-lab-7bd07f9597ba4a2f865a8cf40a04be5d', 'testing-lab-47f8ef1e35b343ac88001cf39ed28a41', 'testing-lab-6e9771d3e3f64b04a965528a39aac9ae')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
