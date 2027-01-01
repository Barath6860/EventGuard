# EventGuard — Milestone 23 load investigation

**The full batch finished in one local retest.** Four fixed workers delivered 15,000 synthetic payments in 901.562 seconds after submission began. Each event had one delivery attempt, one matching receipt and one matching order. The last of 15,000 open overview streams reported the final count at 910.356 seconds.

## What changed between the tests?

| Run | Stored events | Delivered by shutdown | Result |
|---|---:|---:|---|
| Original Milestone 23 | 267 | 267 | Two HTTP read errors |
| Grouped dashboard updates and worker changes, 5 s idle limit | 2,460 | 2,404 | One HTTP read error |
| Same changes, 20 s idle limit | 15,000 | 15,000 | All streams saw completion |

The sender stopped on errors without retrying. The 56 unfinished events in the second run were still in the database when the test stopped. We did not follow them through a restart. An interrupted request can reach the database even if the sender never gets its response.

### Why these changes?

- **Dashboard.** The old server woke every waiting connection in one loop. The new code in `backend/app/live.py` wakes up to 128 per group, pausing for 2 ms between groups. Incoming webhook requests can run during the breaks. A slow viewer still holds only the newest snapshot. Sending to the last group takes longer than sending to the first.
- **Connections.** The failing requests were waiting for response headers. The instrumented failed run showed up to 6.568 seconds of extra delay scheduling a small task on the web server. Uvicorn allowed only five idle seconds between requests on a reused connection. A client could try to use a socket as it closes. The local web command in `compose.yaml` and `docker/python.Dockerfile` now allows 20 idle seconds. This can keep idle sockets allocated longer. It does not extend upload, authentication or webhook delivery deadlines. There is no socket trace proving the cause. One completed run supports the change but does not prove it fixed every read error.
- **Workers.** Previously each worker locked the destination to look for expired work before each new job. In `backend/worker/worker.py`, each running worker now checks on its first loop and then at the first opportunity at least one second after the previous scan started. Recovery can wait for the next scan or current delivery. Each scan handles one expired item, so a large recovery backlog may take longer. One-off calls still check by default.
- **Database.** In `backend/worker/queue.py`, workers fetch the event and its matching delivery attempt with one query during completion. They still lock the event, check the ownership token and expiry, and update both rows in one transaction. The receiver still prevents repeated order creation.
- **Measurement.** `scripts/benchmark_m23.py` measures scheduling delays in the web server and load generator separately. Each recorder asks to resume after 250 ms and logs the worst extra wait in each roughly 30-second window. These values include host scheduling delays.

## Speed comparison

| 1,000 signed events, one viewer | Original | Updated |
|---|---:|---:|
| First pair, original first | 49.799 s | 29.726 s |
| Second pair, updated first | 55.784 s | 35.785 s |
| Mean time to delivery | 52.792 s | 32.756 s |

These sequential runs took **38% less time on average** with the changes. Both versions used the same timing probes, four workers, a fresh database for each test and up to eight senders. All four runs had 1,000 matching orders and receipts. The estimate covers the full set of changes. Two pairs on a shared host are too few to promise a fixed speedup. In an earlier preliminary pair, the original took 55.953 seconds and the updated version took 73.514 seconds while the larger connection test was starting. That pair is excluded from the sequential average because the workloads differed.

## Remaining limits

The successful run gradually opened the streams over 127.598 seconds before submitting payments, with up to eight requests in flight. Submission took 901.287 seconds. Delivery ran at the same time. The 95th percentile acknowledgement time was 1.175 seconds. The last stream saw the final state about 8.8 seconds after delivery was observed. Total throughput was 16.64 deliveries per second.

All connections shared a single authenticated overview. The test used native PostgreSQL, Uvicorn and a local receiver. The generator ran on the same host. It did not operate 15,000 browsers or simulate separate logins. The first snapshot exceeded four seconds for 100 streams. During the run, 488 streams had a gap over 20 seconds between messages, including heartbeats. The longest gap was 26.61 seconds. These groups may overlap. Real browsers could start backup polling. The test used a 30-second read timeout and did not exercise that extra load. The longest measured web scheduling delay was 8.868 seconds. The results do not establish production capacity or consistently fast updates.

## Repeat and verify

Follow [the local-only setup](milestone-23.md) with a new disposable database per run and no other workers. The benchmark starts its own services. From PowerShell, after preparing the test instance, run one scenario at a time.

```powershell
python -m scripts.benchmark_m23 --viewers 1 --count 1000
# On a separate fresh test instance
python -m scripts.benchmark_m23 --viewers 15000 --count 15000
```

All 144 targeted tests passed with two warnings. These included group delivery, recovery during continuous traffic, retries, worker shutdown, duplicate protection, monitoring and the benchmark reader. The full suite and Docker runtime were not tested here. The Compose and Dockerfile command settings were checked by parsing the files. The previously documented legacy model issue remains separate.

```powershell
python -m pytest -q tests/test_live.py tests/test_stability.py tests/test_retry_policy.py tests/test_worker.py tests/test_queue_wakeup.py tests/test_delivery.py tests/test_receiver_idempotency.py tests/test_circuit.py tests/test_autoscale.py tests/test_local_web.py tests/test_benchmark_m23.py tests/test_metric_aggregation.py tests/test_anomaly_scoring.py
```

[Recorded results](milestone-23-tuning-results.json) include the failed intermediate test. The original [Milestone 23 evidence](milestone-23-results.json) remains unchanged.

## Interview practice

1. Why can a payment be saved even if the sender sees an error?
2. Why do small groups help the server handle other requests?
3. What happens when a worker crashes just after a recovery check?

Practice comparing the last dashboard time with the delivery time. Explain why the timers start together.
