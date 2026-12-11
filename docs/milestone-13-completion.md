# Milestone 13 completion — HTTP pooling, anomaly checks and monitoring

## HTTP delivery and timing

Previously each worker attempt created an asynchronous HTTPX client and called asyncio.run, which created and closed an event loop for that attempt. The worker now owns one DeliverySession with one asyncio.Runner and one lazily constructed AsyncClient. The pool retains at most one idle connection. The response still streams within the attempt deadline. An unsuccessful stream or timeout can close the connection, and the next attempt can open another within its normal timeout. The worker closes the HTTP client on its own event loop before closing the loop. It clears cookies after each attempt so receiver cookies cannot affect another event.

The 2-second connect and pool limits, 5-second HTTPX I/O timeout, 10-second overall attempt deadline, and 30-second worker lease remain in effect. The per-attempt timer still covers submission validation, request setup, connection acquisition, send, response streaming and handling. Cold client construction occurs inside the first timed attempt. The one-off delivery CLI still uses a fresh client. Delivery uses the configured loopback receiver, stable Idempotency-Key, no proxy environment and no redirect following. The 4 KiB response cap and confirmation validation remain in effect. The database transaction that claims an attempt commits before network I/O.

The matched replay probe made eight HTTP requests through each path against the same saved order confirmation. Reusing an identity kept the receiver-side effect unchanged. Client construction cost is per constructed client. When it occurs, its elapsed time is part of that delivery.

| Measurement | Fresh client per attempt | One reusable client |
| --- | ---: | ---: |
| Clients constructed for eight requests | 8 | 1 |
| Median setup per construction | 661.31 ms | 635.47 ms |
| First complete delivery | 653.99 ms | 662.86 ms |
| Median complete delivery | 693.15 ms | 19.16 ms |
| Median delivery after the first | 695.27 ms | 19.15 ms |

The older 337 ms profiling median used a different run. The paired comparison above is the current measurement. The actual payment windows are reported below. HTTPX documents connection pooling and closure in its [client guide](https://www.python-httpx.org/advanced/clients/) and describes operation limits in its [timeout guide](https://www.python-httpx.org/advanced/timeouts/).

~~~powershell
# Local intake, receiver with demo mode, and worker should already be running.
.\.venv\Scripts\python.exe -m scripts.profile_delivery_pool
.\.venv\Scripts\python.exe -m scripts.collect_live_calibration --directory datasets/generated/pooled-delivery/repeat --splits test
.\.venv\Scripts\python.exe -m scripts.verify_monitoring_live --directory datasets/generated/pooled-delivery/repeat
.\.venv\Scripts\python.exe -m pytest -q
~~~

## Monitoring and manual retry walkthrough

Open the local intake at http://127.0.0.1:8000/docs in Swagger, or use these paths in Postman with base URL http://127.0.0.1:8000. Use a local trusted demo. The receiver's fault control endpoint is on port 8001. Monitoring responses omit raw event payload and lease tokens.

| Endpoint | Request | Response and database behavior |
| --- | --- | --- |
| GET /events | Optional status, source and event_type. limit defaults to 25 and is bounded to 100. Use offset to page. | 200 with event metadata, scheduling fields and has_more. Reads events in stable descending creation order. Invalid filters or pagination return 422. |
| GET /events/{event_id} | Use a UUID from the list or the intake response. | 200 with event status, next eligible time and ordered attempts. A single PostgreSQL statement reads a consistent event/history snapshot. Unknown UUID returns 404, malformed UUID returns 422. |
| GET /metrics | Optional destination and model_version, with limit and offset. | 200 with completed minutes and the current score for that revision if available. Empty and sparse windows are visible and may have no score. |
| GET /alerts | Optional destination, model_version and active, with limit and offset. | 200 with alert state, model version, score, threshold, window revision and the metric evidence used when scoring. |
| POST /events/{event_id}/retry | Send the latest observed attempt count in a JSON body such as {"expected_attempt_count":1}. | 202 when one manual slot is reserved and the worker can pick it up. 409 for a Retry-After hold, stale state, a permanent failure, exhausted budget or an already queued request. 404 for unknown events or non-loopback requests. 422 for invalid input. 503 if storage is unavailable. |

To try a manual retry in Swagger or Postman, set a fresh payment's receiver fault to rate_limit with retry_after 35 and post the payment to intake. Wait for GET /events/{event_id} to show FAILED after one HTTP 429 attempt. A 35-second header exceeds the 30-second automatic delay cap. A manual retry request during the hold returns 409. Reset the receiver with {"mode":"normal"}, wait until retry_not_before, then send the body above. Expect 202 and follow the event through RETRY_SCHEDULED to DELIVERED. The worker owns the actual send. Sending the same reservation again with the old attempt count returns 409.

The retry handler locks the event row and rechecks status, lease, current attempt count, last failure, Retry-After and budget in one transaction. That prevents two requests from reserving the same slot. It updates the schedule and reserves a slot while preserving the original event identity. The next worker claim records a new attempt number. Six automatic attempts remain the ordinary limit, and each of the two manual slots authorizes one additional attempt. The receiver calculates the same idempotency identity from source and event key.

In pgAdmin select eventguard_dev and run:

~~~sql
SELECT version_num FROM alembic_version;

SELECT e.id, e.status, e.attempt_count, e.manual_retry_count,
       e.retry_not_before, a.attempt_no, a.is_manual, a.http_status,
       a.outcome, a.scheduled_at, a.next_attempt_at, a.started_at, a.finished_at
FROM public.events e
LEFT JOIN public.delivery_attempts a ON a.event_id = e.id
WHERE e.id = '<event UUID>'
ORDER BY a.attempt_no;

SELECT e.id,
       (SELECT count(*) FROM receiver.processed_events p
         WHERE (p.source,p.event_key)=(e.source,e.event_key)) AS receipts,
       (SELECT count(*) FROM receiver.orders o
         WHERE (o.source,o.event_key)=(e.source,e.event_key)) AS orders
FROM public.events e WHERE e.id = '<event UUID>';

SELECT w.window_start, w.attempt_count, w.p95_latency_ms, w.error_rate,
       w.timeout_rate, w.retry_rate, s.model_version, s.score,
       s.threshold, a.active
FROM public.metric_windows w
LEFT JOIN public.anomaly_scores s ON s.window_id=w.id AND s.window_revision=w.revision
LEFT JOIN public.anomaly_alerts a ON a.score_id=s.id
WHERE w.destination='http://127.0.0.1:8001/demo/receive'
ORDER BY w.window_start DESC LIMIT 20;
~~~

## Interview practice

- **Why keep one event loop?** The async connection belongs to the loop that drives its I/O. Reusing that loop lets HTTPX retain sockets between attempts.
- **Why keep a full elapsed-time timer with a pool?** A cold or dropped connection still costs time. Including it gives an honest observed delivery measure.
- **Why can a faster worker still trigger anomaly alerts?** Isolation Forest uses random splits to measure how quickly a point can be isolated. Very low latency or very low volume can be uncommon in training, and uncommon does not necessarily mean harmful.
- **What keeps simultaneous manual requests safe?** A PostgreSQL row lock serializes their decisions. The winner changes the status and reserves a slot before the second can recheck eligibility.

Practice by picking a delivered manual retry in Swagger, then comparing the scheduled and actual start times in pgAdmin and verifying one receiver order.

## Paired live anomaly verification

The before and after runs used the same scenario plan with new sources, event keys, order IDs and minutes. Each run submitted 91 payments and recorded 99 attempts, including 65 successful responses across the three normal windows. The median of those successful attempts fell from 723 ms to 24 ms. The first post-restart attempt took 979 ms and was included in the 20-attempt medium window. The P95 of 33 ms for that window is the 19th ordered duration, while the 979 ms observation is the 20th. The frozen Phase 13A model was used throughout (if-v2-d98e52d236ac428c, 1000 normal training windows, 128 trees, 256 samples per tree, cutoff -0.018367479674222253).

| Scenario | Before / after UTC start | Observed attempts | Error / timeout | Retry | P95 before → after (ms) | Score before → after | Expected | Before → after |
| --- | --- | ---: | --- | ---: | ---: | --- | --- | --- |
| Normal medium | 20:33 / 20:50 | 20 | 0% / 0% | 0% | 816 → 33 | −0.074362 → −0.005206 | Normal | FP → TN |
| Slow successful | 20:34 / 20:51 | 7 | 0% / 0% | 0% | 2748 → 2066 | −0.108368 → −0.090942 | Anomaly | TP → TP |
| Normal low | 20:35 / 20:52 | 8 | 0% / 0% | 0% | 786 → 36 | −0.074362 → −0.005206 | Normal | FP → TN |
| Timeouts | 20:36 / 20:53 | 10 | 50% / 50% | 50% | 5730 → 5024 | −0.326719 → −0.324537 | Anomaly | TP → TP |
| Normal high, recovered 503 | 20:37 / 20:54 | 38 | 2.63% / 0% | 2.63% | 761 → 27 | −0.033735 → +0.039696 | Normal | FP → TN |
| HTTP 400 | 20:38 / 20:55 | 8 | 100% / 0% | 0% | 756 → 22 | −0.172148 → −0.163796 | Anomaly | TP → TP |
| Combined | 20:39 / 20:56 | 8 | 50% / 25% | 25% | 5750 → 5029 | −0.326719 → −0.324537 | Anomaly | TP → TP |

Times are 10 December UTC (11 December IST). Every before window had an active alert. The four after fault windows had active alerts and the three after normal windows had none. Both rounds recorded all seven HTTP 200s in the slow window, eight terminal HTTP 400s without retries in the HTTP 400 window, and five timeouts with five successful retries in the timeout window. The combined window had four HTTP 200s, two HTTP 400s and two timeouts in each round. The high-volume normal window had one HTTP 503 followed by recovery in both rounds.

| Cohort | TP / TN / FP / FN | Precision | Recall | F1 | False-positive rate |
| --- | --- | ---: | ---: | ---: | ---: |
| Fresh client per attempt | 4 / 0 / 3 / 0 | 57.14% | 100% | 72.73% | 100% |
| Reusable client | 4 / 3 / 0 / 0 | 100% | 100% | 100% | 0% |

The false positives disappeared in these three normal test windows while all four induced anomalies remained detectable. These are seven local windows per configuration, so the results do not establish a general 0% false-positive rate. Cold starts, other traffic mixes and the minimum five-attempt threshold still matter. The candidate from Part 1 remains archived and the deployed model was not retrained. The report data is stored under datasets/generated/pooled-delivery/run-01, including the fresh attempt trace test.json, the replay timing profile.json and the paired comparison.json.

## Real HTTP monitoring evidence

The verification script successfully paged real events with HTTP 200 on both pages and read ordered attempt history without a payload field. It returned HTTP 404 for an unknown event, 422 for invalid input and 409 for retry of the terminal HTTP 400. The live metric API reported all seven matched metric windows. The alert API reported the four new active alerts and 30 prior Phase 13A active alerts. This development database held no Milestone 12 alerts. Its version filter returned an empty collection, and the automated suite exercised retrieval of distinct model versions.

- **Retry-After and contention:** Event 0ddd8510-bc2a-43b2-96e0-d3c6b345af2d received HTTP 429 with Retry-After 35. The hold returned 409 until 20:57:42.641120 UTC. Two concurrent requests with expected attempt count 1 returned one 202 and one 409. The manual attempt started at 20:57:52.536157 UTC and succeeded with HTTP 200. A receiver replay with the original key returned 200 while retaining exactly one receipt and one confirmed order.
- **Budget:** Event e6b62fb1-0ad0-45dc-a495-5fba0fcb9898 experienced persistent HTTP 503. It reached six automatic attempts and two individually authorized manual attempts. The ninth request returned 409 and the event remained FAILED with its eight attempts.
- **Database and receiver:** Both eventguard_dev and eventguard_test were at Alembic 0007_manual_retry and had no pending schema operations. That additive migration already supplies events.manual_retry_count and delivery_attempts retry classification, manual flag and scheduling timestamps. Pooling required no subsequent migration. The receiver returned normal mode on reset.
- **Artifacts:** datasets/generated/pooled-delivery/run-01/monitoring.json preserves the actual live request bodies, statuses, API responses and event IDs. The worker log in that directory shows the retained Phase 13A model.
The complete regression suite passed 136 tests in 126.29 seconds with one Starlette test-client deprecation warning.
