# Anomaly detection

## Reusable walkthrough

Classify observed traffic with the frozen model.

Sign in at [EventGuard](http://127.0.0.1:5173/) and open **Testing Lab → Anomaly detection**.

Run Slow successes, Elevated errors, Elevated timeouts, and Combined faults separately. Wait for closure and check stored score, metrics and alert where applicable.

**Expected and pass criteria.** The worker produces actual windows with at least five observations. A model mismatch is an observed result, not a reason to adjust the threshold.

**Beginner explanation.** Classify observed traffic with the frozen model. The worker produces actual windows with at least five observations. A model mismatch is an observed result, not a reason to adjust the threshold.

**Interview question and answer.** Why might the model flag only HTTP 200 responses? Long latency can be unusual even when all deliveries succeed.

**Source code.** backend/app/lab_traffic.py: observe_traffic; backend/ml/scoring.py: score_completed_windows

## Historical browser and PostgreSQL evidence

Each new run generates a new run ID and new event IDs.

### Slow — PASSED

Run **d9af37f5-b8a2-4481-9e0b-c9d594ebf73e**. Source **testing-lab-d9af37f5b8a244819e0bc9d594ebf73e**. Verification completed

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
| afb7abe3-a5c8-4006-b46a-0ad8e917e6c5 · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:53:07.273677Z (2055 ms) |
| a7a98b2b-1e92-4025-b558-108d5248787a · payment-02 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:53:16.441715Z (2069 ms) |
| d75c90a5-38b8-49c5-814e-cb4587dccc30 · payment-03 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:53:25.609466Z (2025 ms) |
| b76749aa-cd85-4be1-8b61-081c580e0fc8 · payment-04 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:53:29.663262Z (2015 ms) |
| 7d158688-b6f8-4d6d-b052-73288ee8e09f · payment-05 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:53:34.725690Z (2017 ms) |
| 16f35fe1-eac6-4bc7-867b-da1c13576569 · payment-06 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:53:38.779126Z (2065 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "afb7abe3-a5c8-4006-b46a-0ad8e917e6c5",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a7a98b2b-1e92-4025-b558-108d5248787a",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "d75c90a5-38b8-49c5-814e-cb4587dccc30",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "b76749aa-cd85-4be1-8b61-081c580e0fc8",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e",
      "event_key": "payment-05",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e-payment-05",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "7d158688-b6f8-4d6d-b052-73288ee8e09f",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e",
      "event_key": "payment-06",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-d9af37f5b8a244819e0bc9d594ebf73e-payment-06",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "16f35fe1-eac6-4bc7-867b-da1c13576569",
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
  "p95_latency_ms": 2069,
  "retry_rate": 0,
  "id": "daa86528-e0a1-4945-8f16-b2096183ffcd",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T18:53:00Z",
  "window_end": "2026-12-11T18:54:00Z",
  "revision": 1,
  "eligible": true,
  "anomaly_score": {
    "id": "d1062c09-8191-44b9-8c79-dc503557b385",
    "model_version": "if-v2-d98e52d236ac428c",
    "window_revision": 1,
    "score": -0.09094238677658162,
    "threshold": -0.018367479674222253,
    "is_anomaly": true,
    "scored_at": "2026-12-11T18:54:02.683916Z"
  },
  "other_attempts": 0,
  "alert": {
    "id": "d1062c09-8191-44b9-8c79-dc503557b385",
    "active": true,
    "detected_at": "2026-12-11T18:54:02.683916+00:00",
    "delay_ms": 2683.916
  }
}
~~~

</details>

[Chrome screenshot](media/anomaly_slow.png)

### Errors — PASSED

Run **c5b4d94d-56cb-4e98-aaf4-1323c2f730f8**. Source **testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8**. Verification completed

- **Pass** — payment-01: observed bad_request in the target window
- **Pass** — payment-02: observed bad_request in the target window
- **Pass** — payment-03: observed bad_request in the target window
- **Pass** — payment-04: observed bad_request in the target window
- **Pass** — payment-05: observed bad_request in the target window
- **Pass** — payment-06: observed bad_request in the target window
- **Pass** — Window is eligible and has a current model score
- **Pass** — Anomalous classification
- **Pass** — Alert matches the stored classification

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 8820dd95-dbd5-4186-9cbe-2e26c25e3650 · payment-01 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:55:02.575673Z (20 ms) |
| 905ce99b-196f-4efe-a460-a580b6e8d72e · payment-02 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:55:12.841635Z (16 ms) |
| 253a3eba-3219-4702-8bdb-87774a59b650 · payment-03 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:55:17.946417Z (20 ms) |
| aa88bb1c-a3bc-45b1-8e69-d809312f7f8a · payment-04 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:55:21.009722Z (44 ms) |
| 9308cacf-9885-455f-8363-41d70879699b · payment-05 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:55:25.112611Z (40 ms) |
| 4e155ecc-60b6-4518-8a64-5e28a7c383a9 · payment-06 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:55:29.160236Z (21 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "8820dd95-dbd5-4186-9cbe-2e26c25e3650",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "905ce99b-196f-4efe-a460-a580b6e8d72e",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "253a3eba-3219-4702-8bdb-87774a59b650",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "aa88bb1c-a3bc-45b1-8e69-d809312f7f8a",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8",
      "event_key": "payment-05",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8-payment-05",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "9308cacf-9885-455f-8363-41d70879699b",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8",
      "event_key": "payment-06",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8-payment-06",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "4e155ecc-60b6-4518-8a64-5e28a7c383a9",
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
  "error_rate": 1,
  "timeout_rate": 0,
  "p95_latency_ms": 44,
  "retry_rate": 0,
  "id": "8d02ccf2-ac5e-4508-b2dd-c0ea1fb501a2",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T18:55:00Z",
  "window_end": "2026-12-11T18:56:00Z",
  "revision": 1,
  "eligible": true,
  "anomaly_score": {
    "id": "a77f779f-2101-405e-a6ba-cd8bc0a0eb02",
    "model_version": "if-v2-d98e52d236ac428c",
    "window_revision": 1,
    "score": -0.16379605996497326,
    "threshold": -0.018367479674222253,
    "is_anomaly": true,
    "scored_at": "2026-12-11T18:56:00.833315Z"
  },
  "other_attempts": 0,
  "alert": {
    "id": "a77f779f-2101-405e-a6ba-cd8bc0a0eb02",
    "active": true,
    "detected_at": "2026-12-11T18:56:00.833315+00:00",
    "delay_ms": 833.315
  }
}
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Timeouts — PASSED

Run **200c3c2c-7d72-4987-87b9-6ee5a66ac05c**. Source **testing-lab-200c3c2c7d72498787b96ee5a66ac05c**. Verification completed

- **Pass** — payment-01: observed timeout in the target window
- **Pass** — payment-02: observed timeout in the target window
- **Pass** — payment-03: observed timeout in the target window
- **Pass** — payment-04: observed timeout in the target window
- **Pass** — payment-05: observed timeout in the target window
- **Pass** — Window is eligible and has a current model score
- **Pass** — Anomalous classification
- **Pass** — Alert matches the stored classification

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| 1f0e401e-369b-49c0-8bd9-600f80220d2a · payment-01 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T19:09:02.231620Z (5056 ms)<br>#2 auto 200 at 2026-12-11T19:09:09.363296Z (30 ms) |
| 354780e0-be50-4ed8-b794-c0bc0b0ba44d · payment-02 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T19:09:10.379876Z (7189 ms)<br>#2 auto timeout at 2026-12-11T19:09:19.018232Z (5031 ms)<br>#3 auto 200 at 2026-12-11T19:09:26.996341Z (58 ms) |
| e40ab685-cd50-4788-8b3d-7f868f302318 · payment-03 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T19:09:29.159413Z (5013 ms)<br>#2 auto 200 at 2026-12-11T19:09:36.227627Z (61 ms) |
| a153afd2-87b7-4af8-84db-2c5654ef06d0 · payment-04 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T19:09:38.343034Z (5031 ms)<br>#2 auto 200 at 2026-12-11T19:09:45.441112Z (57 ms) |
| d3bfb41f-eebc-4920-882a-e9035baed931 · payment-05 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T19:09:47.484044Z (5013 ms)<br>#2 auto 200 at 2026-12-11T19:09:54.548722Z (20 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "1f0e401e-369b-49c0-8bd9-600f80220d2a",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "354780e0-be50-4ed8-b794-c0bc0b0ba44d",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "e40ab685-cd50-4788-8b3d-7f868f302318",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "a153afd2-87b7-4af8-84db-2c5654ef06d0",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c",
      "event_key": "payment-05",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-200c3c2c7d72498787b96ee5a66ac05c-payment-05",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "d3bfb41f-eebc-4920-882a-e9035baed931",
      "status": "PENDING"
    }
  }
]
~~~

</details>

<details><summary>Actual metric window, score and alert</summary>

~~~json
{
  "attempt_count": 11,
  "abandoned_count": 0,
  "error_rate": 0.5454545454545454,
  "timeout_rate": 0.5454545454545454,
  "p95_latency_ms": 7189,
  "retry_rate": 0.5454545454545454,
  "id": "d6749bc3-80db-40b3-bf97-33f23917084c",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T19:09:00Z",
  "window_end": "2026-12-11T19:10:00Z",
  "revision": 1,
  "eligible": true,
  "anomaly_score": {
    "id": "836d609c-04f1-4360-adbb-5ee163155dd4",
    "model_version": "if-v2-d98e52d236ac428c",
    "window_revision": 1,
    "score": -0.3267194323157916,
    "threshold": -0.018367479674222253,
    "is_anomaly": true,
    "scored_at": "2026-12-11T19:10:03.730056Z"
  },
  "other_attempts": 0,
  "alert": {
    "id": "836d609c-04f1-4360-adbb-5ee163155dd4",
    "active": true,
    "detected_at": "2026-12-11T19:10:03.730056+00:00",
    "delay_ms": 3730.056
  }
}
~~~

</details>

[Chrome screenshot](media/00-testing-lab-desktop.png)

### Combined — PASSED

Run **affcf5a0-58ef-40b7-b17f-d922251a9a45**. Source **testing-lab-affcf5a058ef40b7b17fd922251a9a45**. Verification completed

- **Pass** — payment-01: observed slow in the target window
- **Pass** — payment-02: observed bad_request in the target window
- **Pass** — payment-03: observed timeout in the target window
- **Pass** — payment-04: observed slow in the target window
- **Pass** — payment-05: observed bad_request in the target window
- **Pass** — payment-06: observed timeout in the target window
- **Pass** — Window is eligible and has a current model score
- **Pass** — Anomalous classification
- **Pass** — Alert matches the stored classification

| Event ID and key | Final status | Orders / receipts | Delivery timeline (UTC) |
| --- | --- | --- | --- |
| d5d15ee5-db8a-4b57-a4a7-2ff4dbce8b99 · payment-01 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:59:04.506641Z (2062 ms) |
| ddb9e4a5-5d82-450d-a4fe-b7ad6d0f8a65 · payment-02 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:59:11.596106Z (35 ms) |
| db7c8109-c131-4a52-b202-ffb72d09868b · payment-03 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T18:59:13.705018Z (5022 ms)<br>#2 auto timeout at 2026-12-11T18:59:19.797150Z (5086 ms)<br>#3 auto 200 at 2026-12-11T18:59:27.009950Z (73 ms) |
| d71f651d-ebc7-4d55-8ee0-cd7d18c96ee4 · payment-04 | DELIVERED | 1 / 1 | #1 auto 200 at 2026-12-11T18:59:29.018546Z (2049 ms) |
| 78dbe8ad-c5ae-44f7-a58f-d8cd728ba368 · payment-05 | FAILED | 0 / 0 | #1 auto 400 at 2026-12-11T18:59:34.154879Z (14 ms) |
| 4b09577e-31b9-4295-aa26-4a928395d886 · payment-06 | DELIVERED | 1 / 1 | #1 auto timeout at 2026-12-11T18:59:36.205715Z (5009 ms)<br>#2 auto 200 at 2026-12-11T18:59:42.329929Z (31 ms) |

<details><summary>Actual generated requests and HTTP responses</summary>

~~~json
[
  {
    "request": {
      "source": "testing-lab-affcf5a058ef40b7b17fd922251a9a45",
      "event_key": "payment-01",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-affcf5a058ef40b7b17fd922251a9a45-payment-01",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "d5d15ee5-db8a-4b57-a4a7-2ff4dbce8b99",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-affcf5a058ef40b7b17fd922251a9a45",
      "event_key": "payment-02",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-affcf5a058ef40b7b17fd922251a9a45-payment-02",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "ddb9e4a5-5d82-450d-a4fe-b7ad6d0f8a65",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-affcf5a058ef40b7b17fd922251a9a45",
      "event_key": "payment-03",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-affcf5a058ef40b7b17fd922251a9a45-payment-03",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "db7c8109-c131-4a52-b202-ffb72d09868b",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-affcf5a058ef40b7b17fd922251a9a45",
      "event_key": "payment-04",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-affcf5a058ef40b7b17fd922251a9a45-payment-04",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "d71f651d-ebc7-4d55-8ee0-cd7d18c96ee4",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-affcf5a058ef40b7b17fd922251a9a45",
      "event_key": "payment-05",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-affcf5a058ef40b7b17fd922251a9a45-payment-05",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "78dbe8ad-c5ae-44f7-a58f-d8cd728ba368",
      "status": "PENDING"
    }
  },
  {
    "request": {
      "source": "testing-lab-affcf5a058ef40b7b17fd922251a9a45",
      "event_key": "payment-06",
      "event_type": "payment.succeeded",
      "payload": {
        "order_id": "testing-lab-affcf5a058ef40b7b17fd922251a9a45-payment-06",
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success"
      }
    },
    "status": 202,
    "response": {
      "event_id": "4b09577e-31b9-4295-aa26-4a928395d886",
      "status": "PENDING"
    }
  }
]
~~~

</details>

<details><summary>Actual metric window, score and alert</summary>

~~~json
{
  "attempt_count": 9,
  "abandoned_count": 0,
  "error_rate": 0.5555555555555556,
  "timeout_rate": 0.3333333333333333,
  "p95_latency_ms": 5086,
  "retry_rate": 0.3333333333333333,
  "id": "721d4049-259f-4ec5-b7f5-c718daaa9bd0",
  "destination": "http://127.0.0.1:8001/demo/receive",
  "window_start": "2026-12-11T18:59:00Z",
  "window_end": "2026-12-11T19:00:00Z",
  "revision": 1,
  "eligible": true,
  "anomaly_score": {
    "id": "4fb6ed3e-81e0-48dd-8c59-54e2ab0cfeaa",
    "model_version": "if-v2-d98e52d236ac428c",
    "window_revision": 1,
    "score": -0.32453736766106456,
    "threshold": -0.018367479674222253,
    "is_anomaly": true,
    "scored_at": "2026-12-11T19:00:00.648369Z"
  },
  "other_attempts": 0,
  "alert": {
    "id": "4fb6ed3e-81e0-48dd-8c59-54e2ab0cfeaa",
    "active": true,
    "detected_at": "2026-12-11T19:00:00.648369+00:00",
    "delay_ms": 648.369
  }
}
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
WHERE e.source IN ('testing-lab-d9af37f5b8a244819e0bc9d594ebf73e', 'testing-lab-c5b4d94d56cb4e98aaf41323c2f730f8', 'testing-lab-200c3c2c7d72498787b96ee5a66ac05c', 'testing-lab-affcf5a058ef40b7b17fd922251a9a45')
ORDER BY e.created_at,a.attempt_no;
~~~

## Troubleshooting

Check the receiver badge and worker terminal. Use the event drawer to distinguish a pending retry from a terminal result. For window tests, allow time for the window to close and check whether unrelated traffic shared it. Cancel the run to release its fault before repeating the demonstration.

[Metrics and anomaly SQL](../manual-testing-guide.md#verify-the-records-in-pgadmin) · [Architecture and setup](../testing-lab.md) · [All demonstrations](00_README.md)
