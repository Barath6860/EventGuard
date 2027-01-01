# Milestone 21 — Live dashboard updates

A signed-in operator can watch a payment change from Pending to Delivered without clicking Refresh. Workers still deliver the webhook. Server-Sent Events (SSE) carry the latest dashboard information from FastAPI to the browser.

## Design decision for the final report

The browser needs updates in one direction. SSE handles those updates over an open GET request. Existing POST actions still control retries and lab commands. The public recruiter demo stays separate. The local worker default remains four.

- In backend/app/live.py, operator checks the existing signed session. The private route also requires local access. Connections stop at the session deadline and reconnect with the current cookie. Receiving updates does not count as user activity.
- subscribe groups identical views by operator name, page and filters within one API process. Feed.produce checks the overview, metrics, event list or alerts about once a second. Event details and active lab runs update about twice a second. Lab availability still uses the original request.
- database_view reuses the monitoring queries and closes the database session after each read cycle. An overview cycle uses several SQL queries. A thousand identical viewers share one cycle. A thousand different filters would require more work.
- The server sends a full snapshot on connection, on change and roughly every ten quiet seconds. Each viewer keeps only the latest waiting snapshot. Brief intermediate states may be skipped. The event history remains available. The last disconnect stops the producer.
- Up to 64 distinct feeds run per API process. Extra views can fall back to polling. This protects the number of producers but does not limit total connections or fallback traffic.
- In frontend/src/data/stream.js, watchStream retries after errors with increasing delays and detects silent connections. usePolling.js keeps the existing REST requests as backup and stops automatic polling once live snapshots arrive. Hidden tabs disconnect. App.jsx and pages/TestingLab.jsx show the update mode. The browser opens a separate stream for an open event detail.

## Local results

| Simultaneous streams | Received the change | Shared overview feeds | Last viewer updated after commit | Feeds after disconnect |
|---:|---:|---:|---:|---:|
| 100 | 100 | 1 | 0.838 s | 0 |
| 500 | 500 | 1 | 1.067 s | 0 |
| 1,000 | 1,000 | 1 | 0.861 s | 0 |

[Raw results](milestone-21-results.json). Each short run used one synthetic operator session, one overview, one simulated database change and HTTP clients on the same machine as Uvicorn and PostgreSQL. Timing depends on when the next read occurs. These measurements do not establish sustained capacity, 1,000 independent accounts, performance versus polling or 15,000-user support.

In a separate Chromium check through Vite, a signed local payment appeared as Pending. Starting the workers changed it to Delivered without a reload. Blocking the metrics stream triggered polling and removing the block restored Live mode. The normal Testing Lab scenario passed with one order and one receipt.

The Python suite passed 235 tests. The existing frozen ML model version test still failed. All 27 frontend tests and the production build passed. Docker, Windows and Northflank were not tested. No deployment or infrastructure change was made.

## Repeat locally in PowerShell

Use the existing local project environment. Install the frontend dependencies with npm ci in frontend. After restarting the API and frontend, sign in to the private dashboard. Run the normal receiver demonstration and watch the result. In browser developer tools look for /api/dashboard/stream.

For tests use a dedicated local PostgreSQL test instance. The benchmark needs Python 3.11 or newer, an empty migrated eventguard_test and no workers on that database. It leaves a synthetic row in place. Run it separately from the tests on a fresh database.

```powershell
$env:EVENTGUARD_DB = "eventguard_test"
python -m alembic upgrade head
python -m pytest tests/test_live.py -q
npm --prefix frontend test
npm --prefix frontend run build
python -m scripts.benchmark_m21
```

## Interview practice

1. Why does one shared overview still require several SQL queries?
2. What happens if the browser disconnects while a worker delivers a payment?
3. Why could 1,000 different filters be harder to serve than 1,000 identical views?

Try opening two tabs with the same event filters, then change one filter and compare the two lists.
