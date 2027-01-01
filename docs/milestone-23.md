# Milestone 23 — Webhook and live dashboard load tests

EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

## What the tests tell us

| Webhooks planned | Dashboard connections | Delivery time | Last dashboard update | Outcome |
|---:|---:|---:|---:|---|
| 100 | 100 | 8.435 s | 8.987 s | All matched |
| 1,000 | 1,000 | 84.417 s | 85.161 s | All matched |
| 15,000 | 1 | 1172.877 s | 1173.303 s | All matched |
| 1 | 15,000 | 2.376 s | 28.265 s | All received the update, with delay |
| 15,000 | 15,000 | Incomplete | Incomplete | Failed during submission |

With one viewer, all 15,000 signed requests were accepted in 308.953 seconds. 95% received an acknowledgement within 402 ms. Delivery averaged 12.79 events per second. There were 15,000 attempts, 15,000 matching orders and 15,000 matching receipts. No missing events or duplicate orders were observed in this run.

The 15,000 connections took 166.13 seconds to open in the one-payment run and 203.73 seconds in the combined test. The table excludes this setup time.

**What failed at the highest load.** All 15,000 streams received the starting numbers. Two webhook senders then failed while reading HTTP responses. The test stopped early. A separate read-only check after shutdown found 267 distinct stored events, 267 successful deliveries in 267 attempts, 267 matching orders and 267 matching receipts. The remaining workload was unfinished. We cannot infer the number of rejected requests or lost events from the target count. The logs do not establish which component caused the read errors.

**What a dashboard user might see.** In that combined run, 774 streams (5.16%) took over four seconds for their first overview. The slowest took 7.341 seconds. React can switch to backup polling after four seconds. The test clients waited up to 30 seconds per message and never switched to polling. They shared one login and one overview. This tests many connections, with no proof of capacity for 15,000 independently signed-in users, different filters or real browser tabs. Even the successful one-payment test took 28.265 seconds from submission until the last stream saw delivery.

## How it works

- `scripts/benchmark_m23.py` starts a local FastAPI web process and a real test receiver. Both use Uvicorn. Four fixed workers must report ready before the test begins. The script generates temporary credentials and listens only on loopback.
- `trial` logs in once and opens up to 100 new streams at a time. Each viewer needs an initial empty dashboard. Once all are connected, the clock starts for sending and delivery. Each stream stays open until it sees the target delivered count.
- `send` runs up to eight senders. Each signs a synthetic payment with a unique event key and expects HTTP 202. A batch of 15,000 is spread over time. The test never sent 15,000 HTTP requests at the same instant.
- `next_message` reads the local Uvicorn response format. The current reader expects one SSE frame per HTTP chunk and reuses decoded copies of identical messages. It is specific to this test server. The first two large single-axis tests used a simpler line reader. The 100 × 100 check used an intermediate reader. Timings from different runs are approximate observations.
- The script checks delivered keys against receiver orders and receipts and counts final stream updates. A wrong total, broken connection, HTTP error or expired timeout fails the run. A failed run can leave accepted work unfinished. The current script prints partial database counts on failure. The recorded failed run was audited separately.
- Delivery time measures when the script observed the final count in PostgreSQL, checked every quarter second after submission ends. The final stream time uses the same starting point. Do not add the two durations. The 95th percentile response time covers only acceptance of a webhook, before delivery.

## Test environment and limits

Native Linux, Python 3.12, PostgreSQL 16.2, local React build served by FastAPI, no local Nginx. No cloud traffic, real payments, external receivers or new project dependencies. Separate disposable databases were used. Some runs overlapped on the same host as the load generator. CPU, memory and network handling were shared. These numbers cannot identify the bottleneck, prove a production maximum or fairly compare against earlier worker or proxy measurements. See [recorded observations](milestone-23-results.json).

## Repeat locally in PowerShell

Use Python 3.11+ with project dependencies, frontend dependencies, PostgreSQL on 127.0.0.1 port 5432 and a working local password file for postgres. Use a dedicated local test instance with a fresh empty eventguard_test for each scenario. Stop other workers and leave port 8001 free. Never point these commands at a shared database. For 15,000 streams allow at least 16,384 open files per process on Linux and enough free local ports and RAM. Start small.

```powershell
npm --prefix frontend run build
python -m pytest -q tests/test_benchmark_m23.py tests/test_local_web.py tests/test_stability.py
```

For each run, use a separate new test instance. Stop if database creation fails. No existing data needs to be deleted.

```powershell
$env:EVENTGUARD_DB = "eventguard_test"
createdb -h 127.0.0.1 -U postgres eventguard_test
if ($LASTEXITCODE -ne 0) { throw "Use a fresh local instance" }
python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Check migrations" }
python -m scripts.benchmark_m23 --viewers 100 --count 100
```

Replace only the last command for another scenario. Use a fresh database each time.

```powershell
python -m scripts.benchmark_m23 --viewers 1000 --count 1000
python -m scripts.benchmark_m23 --viewers 1 --count 15000
python -m scripts.benchmark_m23 --viewers 15000 --count 1
python -m scripts.benchmark_m23 --viewers 15000 --count 15000
```

The focused suite passed 23 checks, including six new checks in `tests/test_benchmark_m23.py` for signed submissions, rejection and stream parsing. The full suite was outside this run. The earlier legacy model version issue remains open. No application delivery logic changed.

## Interview practice

1. Why can a server accept a webhook before the receiver creates the order?
2. Why can 15,000 connections work for one payment but fail under continuous traffic?
3. How do matching event keys help detect duplicate order effects?

Practice changing the viewer count from 1 to 100 for 100 payments on separate fresh instances. Compare delivery time and the time when the last viewer sees the result.
