# Milestone 20 • Local webhook performance

All batches produced one matching order for every submitted payment. No events were lost and no duplicate orders were observed. The five-event rows measure spaced arrivals.

| Code | Workers | Delivered | Total seconds | Deliveries/s | Mean wait (ms) | P95 wait (ms) |
|---|---:|---:|---:|---:|---:|---:|
| Original | 1 | 1000 | 54.47 | 18.36 | 24373.82 | 45366.40 |
| Original | 1 | 5000 | 289.31 | 17.28 | 131640.67 | 244586.14 |
| Original | 1 | 5 | 5.68 | 0.88 | 447.37 | 777.93 |
| Milestone 20 | 1 | 1000 | 55.66 | 17.97 | 25142.07 | 46763.16 |
| Milestone 20 | 4 | 1000 | 15.0 | 66.66 | 4219.98 | 7867.80 |
| Milestone 20 | 4 | 5000 | 75.35 | 66.35 | 21378.98 | 39547.82 |
| Milestone 20 | 1 | 5 | 5.16 | 0.97 | 4.6 | 5.58 |

The largest batch gains came from four workers. With only one worker, the new version took slightly longer on 1,000 events. Notifications helped when workers were idle. P95 means 95% of events started delivery within that time. [Raw measurements](milestone-20-results.json).

## How the queue works

1. PostgreSQL saves each new payment and sends an empty notification on commit. A rolled-back insert or duplicate submission creates no new work. The database row holds the payment.
2. Each local worker listens before checking the queue. If no work is due it waits up to one second. This also covers missing signals, delayed retries and expired leases. A failed listener retries after five seconds. An insert can wake several workers, but each must claim its own row.
3. The new partial index orders scheduled events within a destination by due time, creation time and ID. PostgreSQL selected it in an EXPLAIN ANALYZE check with 5,000 due rows. The existing destination circuit lock and lease checks still apply.
4. Each local worker reuses one SQL connection for queries and one separate listening connection. Four workers can use eight connections, on top of API and receiver connections. Each process owns its HTTP client. Only the parent handles the existing metrics and anomaly scoring.
5. Four fixed workers are now the local default. Use 1–8 locally. Cloud mode retains one worker and timed polling. No hosted migration or deployment was run.

## Reproduce in PowerShell

For the existing local Docker setup, after completing the README prerequisites, use the following commands. Docker itself was unavailable in the measurement environment.

```powershell
$env:EVENTGUARD_WORKERS = "4"
docker compose up -d --build --wait
docker compose logs worker
```

For the native test, start a dedicated local PostgreSQL instance on port 5432 with a fresh eventguard_test database, postgres user and local password file. Stop other workers. Use the project virtual environment and pinned Python dependencies. Run each benchmark on a fresh disposable test database. The script refuses nonempty event and order tables and leaves the data for inspection.

```powershell
$env:EVENTGUARD_DB = "eventguard_test"
python -m alembic upgrade head
python -m scripts.benchmark_m20 --count 1000 --workers 4
```

Change the count to 5000 for a larger batch or 5 for spaced arrivals. Set workers to 1 for the single-worker comparison. For the original baseline copy only the benchmark script into a separate checkout of 34229c0, apply that checkout's migrations to a fresh test database and run with --legacy --workers 1. For the regression suite use a separate clean test database after upgrading it.

```powershell
python -m alembic check
python -m pytest -q
```

The benchmark uses a local FastAPI app combining the real signed intake route and receiver, with the database dependency set to eventguard_test. It starts the actual worker command. Eight concurrent senders wait for HTTP 202 responses. The timer covers submission through observed delivery, checked every 100 ms. Queue wait runs from row creation to first claim. The script verifies matching receiver records and order IDs and counts all orders. A spaced run uses one sender with 1.25 seconds between payments.

These are single local measurements on Linux, Python 3.12 and PostgreSQL 16.2. Separate database instances shared workspace resources and some runs overlapped. Results include local HTTP overhead and vary with hardware. The tests do not simulate a production payment gateway or prove exactly-once transport.

## Practice

- Why does a worker check the queue even without a notification?
- Why can four workers safely wake for the same event?
- Try two workers with 1,000 requests and compare the queue wait with four workers.

## Verification

The migration upgraded, downgraded to 0008, upgraded again and passed Alembic's schema check. The Python suite had 209 passes and one failure plus one test-client deprecation warning. The pre-existing test in tests/test_model_optimization.py expects the original model version if-3eed57f24e1005ca. The unmodified baseline and this branch both produced if-9ba91a8f84e3b47a. The threshold changed only at floating-point precision (-0.0391171271923223 versus -0.03911712719232241). The original threshold reproduces the expected version in a separate diagnostic. The selected model loaded normally. No ML code or expected version was changed.
