# EventGuard — Local reliability benchmarks

These results describe the local Phase 2 test build. The hosted demo runs on smaller resources. Milestone 24 tests use signed synthetic payments on loopback. The receiver runs on port 9000 at the existing /demo/receive route. Tests use real PostgreSQL commits and HTTP requests. All data is disposable. No public services, production payments or cloud load tests were involved.

**How to read the numbers** — A 202 means the API stored an event or recognized the same event again. The receiver stores orders separately. A 503 means the sender must retry. Each audit matches the source, event key and expected order ID to a delivered event and receipt, then compares total counts. Extra delivery attempts can occur. A single order per payment depends on receiver-side deduplication.

## Why some requests received HTTP 503

Each local API process allowed **16 simultaneous requests to `POST /events`**. This limits how many submissions can be in progress at once. It does not limit requests per second. When all slots were occupied, the API returned **HTTP 503** with `Retry-After: 2` before storing the submission. The sender must retry with the same source and event key. The four delivery workers only handle events that reach storage.

## Locust results

[Audit results](docs/benchmarks/audit.json) · [CSV files and screenshots](docs/benchmarks/)

**Recovery passed in the completed crash runs. Fast intake still overloaded.** The isolated test ramped to 500 virtual users at 10 per second. Each user waited 25–35 seconds between requests. The worker was killed at full ramp. EventGuard accepted 128 payments during the stop, the worker group restarted after 10.007 seconds, and all 1,331 payments matched orders and receipts. The first-attempt failure rate was zero. This measures a gradual workload averaging 14.79 requests per second. The faster ramp and higher request rates below produced busy responses.

| Locust run | Users | Completed calls | Failed calls | Calls/s | P90 ms | P95 ms | Orders matched after any sender replay |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Initial crash](docs/benchmarks/crash.png) | 500 | 6,125 | 3,050 | 121.74 | 490* | 680* | Incomplete |
| [Fast crash repeat](docs/benchmarks/crash-b.png) | 500 | 5,109 | 3,579 | 101.74 | 1,844.79 | 2,318.00 | 5,109 |
| [Smaller crash run](docs/benchmarks/paced-b.png) | 100 | 1,275 | 183 | 25.47 | 696.31 | 989.72 | 1,275 |
| [Slower clients](docs/benchmarks/steady.png) | 500 | 1,526 | 111 | 16.92 | 635.24 | 904.43 | 1,526 |
| [Gradual ramp](docs/benchmarks/gradual.png) | 500 | 1,331 | 0 | 14.79 | 157.26 | 196.86 | 1,331 |
| [30 min, connection reuse](docs/benchmarks/soak.png) | 100 | 8,959 | 7 | 4.98 | 115.54 | 182.67 | Incomplete |
| [30 min, fresh connections](docs/benchmarks/fresh.png) | 100 | 8,970 | 0 | 4.99 | 116.02 | 187.97 | 8,970 |

Asterisks indicate rounded Locust percentiles for the incomplete initial crash run. In all completed crash runs the rejected calls were HTTP 503. Only the initial round counts toward Locust latency and throughput. Accepted keys matched stored keys before any replay. Every rejected key in the three completed overload runs was then resubmitted by the test sender. The application cannot recover a payment it never accepted without help from the sender.

The first two crash runs and smaller run used 2–4 second waits over 50 seconds and killed the worker while users were joining. The two slower profiles ran for 90 seconds with 25–35 second waits and killed the worker after reaching 500 users. The slower clients profile added 20 users per second. That can send 20 calls together against a 16-request intake limit. The gradual ramp added 10 per second. The smaller profile added five users per second. All services ran locally with Python 3.12.16 and PostgreSQL 16.2.

### Endurance

Both tests ramped up five users per second to 100 users with waits of 18–22 seconds. The connection reuse test started 8,962 calls. Three received 503, four returned no HTTP response and three did not finish recording. All 8,952 accepted keys were present. The harness stopped before final order reconciliation. A missing response has an uncertain outcome until checked. The fresh-connection test added a five-second drain and asked the server to close each HTTP connection. It completed all 8,970 calls and matched all orders. The test setup changed in two ways and machine load varied. The results cannot prove the root cause of the earlier failures.

| Sampled peak | Reuse | Fresh |
|---|---:|---:|
| CPU as % of one logical core | 154.37 | 189.99 |
| Summed resident memory in MiB | 638.7 | 636.2 |
| Test database connections | 19 | 19 |
| Pending or in-progress records including retries | 27 | 24 |

Resource samples cover visible child processes of the test driver including Locust. PostgreSQL runs detached and its CPU and memory may be excluded. Samples were about five seconds apart. Memory can count shared pages multiple times. Fresh-run memory ended near 585 MiB and the last sampled backlog was zero. This short run cannot rule out memory leaks.

## Idempotency under 50 concurrent submissions

EventGuard uses the source and event key together as its idempotency key. A matching duplicate returns the existing ID with 202. The 50 synchronized HTTPX calls started over 93.076 ms. Of these, 28 returned 202 immediately and 22 returned 503. After retry, all 50 returned the same ID. The database held one event, one attempt, one receipt and one order.

Four additional bursts each used 50 preconnected sockets. Their client write spans were 2.542, 2.297, 1.991 and 2.381 ms. Each had 16 immediate successes, 34 busy replies and one final order after resubmission. **Same-millisecond arrival was not verified.** The fastest client write span was 1.991 ms. Client timing cannot establish server arrival times. The test demonstrates concurrent deduplication after retries. It does not show 49 immediate duplicate acknowledgements or guarantee exactly-once network delivery.

## Receiver failures

A shuffled bag of 100 attempts contained 30 HTTP 500 replies, 10 delays of five seconds and 60 normal requests. The last bag was partial. A delayed call checks for disconnection before writing an order. The worker has a five-second read timeout. The run enabled the existing --retry-http-500 switch because 500 is excluded from the default retry list. Four workers handled 1,000 events in 349.43 seconds including retries and waiting.

| Observed result | Count |
|---|---:|
| Attempts | 1,659 |
| HTTP 500 | 499 |
| Actual timeouts | 164 |
| Confirmed deliveries, matched orders and receipts | 996 each |
| Events marked FAILED after six tries | 4 |
| Unaccounted events | 0 |

These four failures are stored in the events table for review. There is no separate dead-letter queue. The first run stopped on an ambiguous status column in the new audit query. We qualified the column and reran from a fresh database.

| Retry number | Scheduled retries | Actual range of scheduled delay in seconds |
|---|---:|---:|
| 1 | 400 | 1.000–1.250 |
| 2 | 161 | 2.000–2.495 |
| 3 | 62 | 4.010–4.999 |
| 4 | 26 | 8.115–9.903 |
| 5 | 10 | 16.127–19.899 |

Across 659 retries, no retry started before its scheduled time. Workers may start later when busy. These measurements check the stored schedule and actual start times separately.

## Recovery

- **Circuit breaker** — A receiver returning 503 caused the circuit to open after three attempts. Ten seconds later the count was still three. The first probe started after about 30.49 seconds. One successful probe closed the circuit and all 20 payments matched their orders and receipts. HTTP 500 does not trip this circuit.
- **Database outage** — We queued 100 payments and stopped only the test cluster while one order was committed with its acknowledgement still pending. A new payment got 503 during downtime. The sender retried the same signed message after restart and received 202. The same worker recovered. All 101 orders and receipts matched. Attempts included one abandoned and one failed attempt.
- **Worker crash** — A single worker was killed after a real order commit and before the acknowledgement. A new four-worker group started 10.007 seconds later in the gradual run. The database lease lasts 30 seconds. The interrupted event was marked ABANDONED for the first attempt and DELIVERED on the next. The successful audit checks one order and receipt per key. This deliberately exercises a difficult crash point.

## Method and limits

Locust 2.49.0 ran headless. The HTML reports use rounded latency buckets. The measurements in the tables use the nearest rank of individual client timings around each POST, including errors and client overhead, before any separate replay. Requests per second come from Locust. They measure intake attempts, including fast rejections. They do not measure successful deliveries per second. Some tests ran at the same time on shared hardware with separate loopback environments. Timing differences alone cannot establish the cause of a speed change. The gradual ramp and final synchronized bursts were scheduled separately after the longer tests.

During the first crash test, 6,146 calls started and 6,125 returned. Of these, 3,075 were accepted and 3,050 received 503. The 21 missing completions failed the harness check. That run cannot establish final delivery. Later crash runs stopped scheduling five seconds before Locust shutdown to let calls complete. They retained the original failure counts and checked accepted events before separately resending rejected keys at most eight at a time. Tests exit nonzero on first-attempt failures even after successful recovery.

## Earlier 15,000-payment tests

Milestone 23 used four workers and eight concurrent submissions. Each run matched all 15,000 payments to orders and receipts.

| Live dashboard | Elapsed | Deliveries/s | Intake P95 |
|---|---:|---:|---:|
| One viewer | 467.926 s | 32.06 | 214.16 ms |
| 15,000 shared streams | 510.069 s | 29.41 | 499.56 ms |

All shared streams received the final count. They used one authenticated operator and the same view. This leaves 15,000 independent accounts untested. In a separate fallback test during intake, all 15,000 polling requests eventually succeeded, but P95 reached 19.772 seconds.

## Regression checks

The complete backend suite passed 267 tests in 93.71 seconds with one dependency warning. All 30 frontend tests and the frontend build passed. The six benchmark scripts passed Ruff checks. These results are separate from the failed load scenarios above.

## Reproduction

Use an isolated native machine with Python 3.12, the EventGuard development environment, Node and PostgreSQL tools on PATH. Local ports 5432, 8094 and 9000 must be free. The test runner creates a temporary loopback-only cluster with trust authentication. Run on an isolated single-user test host only. It stops and removes its own cluster on exit. Never point it at a shared database. The scripts use synthetic signing keys and keep the application dependencies unchanged.

From the repository root in PowerShell, with the project environment active, run each scenario separately. Use a new output directory for each repeat.

```powershell
$env:EVENTGUARD_DB = "eventguard_test"
$env:PYTHONPATH = "."
$env:M24_LOCUST_PATH = Join-Path $env:TEMP "eventguard-locust24"
python -m pip install --target $env:M24_LOCUST_PATH locust==2.49.0
python -m pip install psutil==7.2.2
npm --prefix frontend run build
python -m scripts.benchmark_m24
python -m scripts.m24_recovery duplicates
python -m scripts.m24_burst
python -m scripts.m24_recovery circuit
python -m scripts.m24_recovery database
python -m scripts.m24_load crash results24
python -m scripts.m24_load paced results24
python -m scripts.m24_load steady results24
python -m scripts.m24_load gradual results24
python -m scripts.m24_load soak results24
python -m scripts.m24_load fresh results24
```

The recorded measurements used Linux. Windows results may vary. The final load runner includes a five-second drain period, improved connection error logging and a guard against reusing existing results. The first endurance run used the earlier runner without those additions.

## Code guide

- scripts/benchmark_m24.py creates disposable services, submits payments and matches database records. scripts/m24_receiver.py adds failures to the real receiver.
- scripts/m24_recovery.py checks concurrent submissions and service interruptions. scripts/m24_burst.py sends prepared HTTP requests on preconnected sockets.
- scripts/m24_locust.py generates signed payments. scripts/m24_load.py starts Locust, forces a worker exit in crash scenarios, samples resources and checks accepted keys.
- BENCHMARKS.md and docs/benchmarks contain the test evidence. ROADMAP.md and docs/final-report-performance.md record the milestone decision.

## Interview practice

1. Why can a fast 503 make a latency number look good?
2. What happens if a worker dies after saving the order but before recording success?
3. Why must the sender retain a rejected payment's original key?

Practice changing the delay in a local copy from five to six seconds. Predict the effects on timeouts, retries and order counts before running again.
