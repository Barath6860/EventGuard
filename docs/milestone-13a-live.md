# EventGuard Phase 13A live verification

The live intake, receiver, worker and eventguard_dev database were used. Payment intake and receiver controls were called over HTTP on loopback. The verification harness only reads PostgreSQL. EventGuard's own worker is responsible for inserting attempt history, metrics, anomaly scores and alerts. Each fresh scenario has a unique source, payment keys and order IDs. The harness waits for an idle UTC minute and checks that every evaluated window contains only attempts from its intended source.

## Executed command and request bodies

~~~powershell
.\.venv\Scripts\python.exe -m scripts.verify_phase_13a_live
~~~

The harness connects to the intake at port 8000 and the receiver at port 8001. To reproduce one request manually, use the corresponding endpoint in Swagger or Postman. Send JSON with Content-Type application/json. Substitute a unique event key and order ID.

~~~http
POST http://127.0.0.1:8001/demo/fault-mode

{"mode":"slow","source":"ml-v2-live-example","event_key":"EXAMPLE-001"}

POST http://127.0.0.1:8000/events

{"source":"ml-v2-live-example","event_key":"EXAMPLE-001","event_type":"payment.succeeded","payload":{"order_id":"ORD-EXAMPLE-001","amount":2000,"currency":"INR","status":"payment_success"}}

POST http://127.0.0.1:8001/demo/fault-mode

{"mode":"normal"}
~~~

For a permanent failure, set the targeted mode to bad_request. For a client timeout, set it to timeout. Leave the selected fault active until the intended attempt is recorded. In the timeout batch the first event remains targeted through its first three attempts. Each of the next four events remains targeted through its initial timeout. Advancing to the next target allows earlier events to recover on their scheduled resend. For the combined scenario, the sequence is slow, bad_request, timeout, slow, bad_request, timeout. The existing worker keeps its normal retry, lease and idempotency rules. The receiver is reset to normal on completion.

The experiment uses the frozen model if-v2-d98e52d236ac428c with threshold -0.018367479674222253. At least five observed attempts must finish in the same minute for a score. A timeout has no HTTP response from the worker's perspective. It contributes to both error rate and timeout rate. Retry rate counts observed attempts numbered two or higher, regardless of whether they succeeded.

## SQL verification in pgAdmin

Use the eventguard_dev Query Tool and replace the example source and UTC timestamp with values from the results. The script contains the exact parameterized queries and records the full requests, intake responses, per-attempt rows, windows and restart snapshots in a JSON report.

~~~sql
SELECT e.event_key, e.status AS final_status, e.attempt_count,
       a.attempt_no, a.outcome, a.http_status, a.error_type, a.duration_ms,
       a.started_at, a.finished_at, a.scheduled_at, a.next_attempt_at,
       a.metrics_recorded,
       extract(epoch FROM (lead(a.started_at) OVER (
           PARTITION BY e.id ORDER BY a.attempt_no
       ) - a.finished_at)) AS actual_gap_to_next_attempt_s,
       extract(epoch FROM (a.next_attempt_at - a.finished_at)) AS scheduled_gap_s
FROM public.events e
LEFT JOIN public.delivery_attempts a ON a.event_id = e.id
WHERE e.source = 'ml-v2-live-example'
ORDER BY e.created_at, a.attempt_no;

SELECT w.window_start AT TIME ZONE 'UTC' AS utc_window_start,
       w.attempt_count, w.error_rate, w.timeout_rate, w.p95_latency_ms,
       w.retry_rate, w.abandoned_count, w.revision, s.id AS score_id,
       s.model_version, s.score, s.threshold, s.is_anomaly, s.evidence,
       a.score_id AS alert_id, a.active, a.first_detected_at, a.updated_at
FROM public.metric_windows w
LEFT JOIN public.anomaly_scores s ON s.window_id = w.id
 AND s.window_revision = w.revision AND s.model_version = 'if-v2-d98e52d236ac428c'
LEFT JOIN public.anomaly_alerts a ON a.score_id = s.id
WHERE w.destination = 'http://127.0.0.1:8001/demo/receive'
  AND w.window_start = TIMESTAMPTZ '2026-12-10 20:07:00+00'
ORDER BY utc_window_start;
~~~

In a restart check, record the score and alert IDs plus the score, detection and update timestamps. After launching a fresh worker and letting its telemetry loop run, repeat the query. That compares both the number of rows and the identity and timestamps of the existing rows.

## Recorded results

Run ID 59275a4fb245 finished on 11 December 2026 IST. The individual windows below are dated 10 December 2026 UTC. All eligible windows used threshold -0.018367479674222253. The fresh run submitted 60 payments through intake and recorded 69 delivery attempts. The original 25 payments were inspected separately.

| Scenario | UTC start | Submissions / total attempts | HTTP outcomes | Final event statuses |
| --- | --- | ---: | --- | --- |
| Prior normal | 19:50 | 20 / 20 | 20 × 200 | 20 delivered |
| Existing slow | 19:59 and 20:00 | 5 / 5 | 5 × 200 | 5 delivered |
| Normal 1 | 20:06 | 12 / 12 | 12 × 200 | 12 delivered |
| Fresh slow success | 20:07 | 6 / 6 | 6 × 200 | 6 delivered |
| HTTP 400 | 20:08 | 7 / 7 | 7 × 400 | 7 failed |
| Timeout | 20:09 | 5 / 12 | 7 timeouts without an HTTP status, 5 × 200 | 5 delivered |
| Combined | 20:10 | 6 / 8 | 4 × 200, 2 × 400, 2 timeouts without an HTTP status | 4 delivered, 2 failed |
| Normal 2 | 20:11 | 12 / 12 | 12 × 200 | 12 delivered |
| Normal 3 | 20:12 | 12 / 12 | 12 × 200 | 12 delivered |

| Scenario | UTC start | Window attempts | Error rate | Timeout rate | P95 ms | Retry rate | Decision score | Expected | Observed and alert | Test result |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| Prior normal | 19:50 | 20 | 0% | 0% | 932 | 0% | -0.074362 | Normal | Anomaly, active | False positive |
| Existing slow | 19:59 | 2 | 0% | 0% | — | 0% | — | Anomaly scenario | Unscored, no alert | Ineligible |
| Existing slow | 20:00 | 3 | 0% | 0% | — | 0% | — | Anomaly scenario | Unscored, no alert | Ineligible |
| Normal 1 | 20:06 | 12 | 0% | 0% | 774 | 0% | -0.074362 | Normal | Anomaly, active | False positive |
| Fresh slow success | 20:07 | 6 | 0% | 0% | 2747 | 0% | -0.108368 | Anomaly | Anomaly, active | True positive |
| HTTP 400 | 20:08 | 7 | 100% | 0% | 757 | 0% | -0.172148 | Anomaly | Anomaly, active | True positive |
| Timeout | 20:09 | 12 | 58.33% | 58.33% | 5791 | 58.33% | -0.326719 | Anomaly | Anomaly, active | True positive |
| Combined | 20:10 | 8 | 50% | 25% | 5756 | 25% | -0.326719 | Anomaly | Anomaly, active | True positive |
| Normal 2 | 20:11 | 12 | 0% | 0% | 812 | 0% | -0.074362 | Normal | Anomaly, active | False positive |
| Normal 3 | 20:12 | 12 | 0% | 0% | 787 | 0% | -0.074362 | Normal | Anomaly, active | False positive |

- The five original slow deliveries took 2493–2799 ms, split across a minute boundary, and were all HTTP 200. The six new slow deliveries took 2696–2747 ms and finished in one eligible window.
- Every reading above was reconciled with raw HTTP-attempt history and had zero attempts from other sources in the same destination minute. The stored anomaly evidence matched all five recomputed features. All fresh test reports use HTTP 202 at intake.
- The first timeout event had three timeouts followed by HTTP 200. The planned retry delays were **1.080, 2.166 and 4.474 seconds**. The attempts actually started **2.049, 3.096 and 6.861 seconds** after the preceding results. The stored delays fit the 1, 2 and 4 second base waits with positive jitter. Each of the nine timeout-related retries in the timeout and combined cases started on or after the persisted due time.
- The combined window contained two slow successes (2744 and 2773 ms), two HTTP 400 failures and two timeouts. The two timed-out events both recovered with HTTP 200. Four failures out of eight attempts produce the 50% error rate. The two timeout observations are also counted in that numerator.
- The eight eligible windows produced four true positives and four false positives. No true negatives or false negatives occurred in this small live sample. Two original slow windows were ineligible and excluded from those counts.

### False-positive investigation

**Measured.** The false positive repeated in all three fresh normal windows. They contained 12 attempts each, below the frozen normal training set's minimum of 20. Their P95 values were 774, 812 and 787 ms, above the training-set 95th percentile of window P95 values (518.05 ms). The original 20-attempt window also scored as anomalous with a higher P95 of 932 ms.

**Sensitivity check.** For each observed normal vector, an offline score with the same frozen model changed from -0.074362 to +0.038894 when only P95 was replaced by its training median of 300.5 ms. Changing only attempt count to the training median of 66 moved the three new scores to -0.017741, barely above the cutoff, and the earlier score to -0.018563, slightly below it. The live rows, threshold and model were untouched.

**Interpretation.** The combination of light traffic and higher successful latency differs from the synthetic normal examples. The checks show that both features can influence these scores. They do not establish the source of local latency or that other normal workloads will be flagged at the same rate.

### Restart and preservation

Two fresh worker processes used eventguard_dev and the existing frozen model. Each ran the real telemetry and scoring code and exited cleanly after one scoring tick. Both wrote zero scores, and all eight captured score and alert identities and timestamps stayed the same. The existing worker was left running. The receiver replied with normal mode after the final reset. Existing data was preserved.

The detailed local report is datasets/generated/optimization/live-59275a4fb245.json. Its raw rows remain queryable in eventguard_dev. Fresh source names begin with ml-v2-live-59275a4fb245-.

### Interview checks

- **Why were the first five slow attempts ineligible?** The five-attempt rule applies to each completed UTC minute. Two and three attempts across two minutes never met it.
- **Can a recovered payment still count toward timeout rate?** Yes. The first observed timeout and the later HTTP 200 are separate attempts with separate outcomes.
- **How did we verify backoff?** We compared the saved schedule to the prior finish time and checked that each actual start met or exceeded its due timestamp.
- **How can ordinary traffic produce an alert?** The forest spots unfamiliar feature combinations. Training data may leave out legitimate local patterns, especially short busy periods with low traffic and higher latency.
