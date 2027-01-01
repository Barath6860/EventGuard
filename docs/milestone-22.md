# Milestone 22 — Stability and overload protection

The local system keeps four fixed workers. This milestone protects the API during bursts, shows whether workers are still checking the queue and gives active deliveries time to finish during shutdown. The hosted service was left alone.

## When too many requests arrive

Each local API process handles up to 16 webhook uploads and their processing at once. This is a limit on work happening at the same time. It does not limit the total number of stored events or deliveries per second. Other dashboard and Lab operations have 32 separate slots. Health and login stay outside these limits.

If all 16 slots are busy, the next sender receives HTTP 503 and Retry-After of 2 seconds. EventGuard has not saved that request. The sender needs to retry with the same event identity and a fresh valid signature. If a sender never retries, that event could be missed. An upload over 1 MiB gets 413, even when sent in chunks. The API allows 10 seconds to read the body before returning 408.

## Worker health and stopping safely

Workers record a small check-in in PostgreSQL about every five seconds as their delivery loop makes progress. After 20 seconds without a check-in, the dashboard stops counting that worker as active. A missing check-in can also mean a slow operation or a database problem. Check the worker logs before restarting. The Overview shows recent workers and warns about missing workers and events that reached FAILED. These warnings appear inside EventGuard.

On a normal stop, workers finish current work and leave the queue. The supervisor gives child processes up to 15 seconds together before forcing a stop. If a process crashes, the existing lease allows another worker to reclaim the event later. The receiver still needs to prevent duplicate orders.

## Dashboard and resource limits

Quiet live connections receive a small ping after ten seconds instead of another full dashboard snapshot. Nginx forwards updates without buffering. Local Compose raises open-file limits, allows time to stop and limits numerical libraries to one thread per worker. It does not set a hard RAM limit. The API ceiling of 16,000 streams and Nginx setting of 32,768 connections per worker are configuration values. A proxied stream uses sockets on both sides of Nginx.

## Local checks

- Held 16 signed requests open. The 17th received 503, no event appeared prematurely and health stayed responsive. After release and retry, all copies of the same event produced one stored event.
- Stopped four workers during a slow delivery. Chromium showed four active workers before shutdown and none afterwards. SQL confirmed one delivery attempt, one matching order and no leftover check-ins.
- Applied migration 0010, rolled back to 0009 on a disposable database, upgraded again and checked for missing schema changes.
- Ran the dashboard benchmark through native Nginx 1.26.3 using a local copy of the template with loopback addresses. Each trial used one authenticated session, one overview feed and one simulated change. Every feed closed after disconnect.

| Connected streams | Received change | Time until last update |
|---:|---:|---:|
| 100 | 100 | 0.972 s |
| 500 | 500 | 0.444 s |
| 1,000 | 1,000 | 1.120 s |

These are separate trials, not averages. Nginx passed its configuration check with a warning about this machine’s 16,384 open-file limit. Docker was unavailable. The Compose runtime, 15,000 simultaneous viewers, separate accounts and combined webhook and viewer traffic remain unverified.

## Where to look

- Intake and upload protection live in backend/app/limits.py and backend/app/events.py.
- Worker progress and shutdown live in backend/worker/heartbeat.py and backend/worker/worker.py. Migration 0010 creates the check-in table.
- Dashboard updates use backend/app/monitoring.py, backend/app/live.py, frontend/src/data/stream.js and frontend/src/pages/Overview.jsx.
- Local deployment settings live in compose.yaml, docker/healthcheck.py and docker/nginx.conf.template.

## Local PowerShell checks

Back up local data first. For native development, stop the local services, select the local development database using the existing setup and run the migration before restarting. Run tests only with the configured test database.

```powershell
python -m alembic upgrade head
python -m pytest -q tests/test_stability.py
Push-Location frontend
npm test
npm run build
Pop-Location
```

For an existing local Docker setup, Compose runs the migration during startup.

```powershell
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

## Interview practice

1. Why return 503? It tells the sender that the service is busy and the request still needs to be sent.
2. Why check worker progress? A running process can be stuck. Recent check-ins show that the delivery loop has been moving.
3. Why keep duplicate protection? A worker can stop after the receiver creates an order but before EventGuard saves the success.

Practice on an isolated local stack. Stop the workers, watch the Overview warning, restart them and confirm the count returns to four.

## Regression results

All 12 stability tests passed. The full Python suite passed 247 tests and failed one existing model version check in test_model_optimization.py. All 27 frontend tests and the production build passed.
