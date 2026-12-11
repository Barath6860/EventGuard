# Milestone 15 — Live dashboard integration

## Work completed manually

You inspected App.jsx, AuthGate.jsx, Events.jsx, the mock adapter and the reusable UI. In Swagger you checked the four monitoring reads and the 409 retry rejection for an already delivered record. You added Vite proxies for events, metrics and alerts while retaining the authentication proxy. You added the native Fetch service, no-store requests, same-origin credentials, JSON handling, URLSearchParams and getEvents. You then exercised limit/offset and the FAILED filter, and added liveEvents, liveLoading, liveError and an effect cleanup guard. That initial fetch logged real records while the visible table still used the mock adapter. The working-tree files were inspected before changes. The Milestone 14 mock baseline was committed separately as 83d936d after a 52-path credential and scope audit.

## What changed

Payment source → FastAPI intake → PostgreSQL → delivery worker → receiver → delivery attempts → metric windows and Isolation Forest → stored scores and alerts → authenticated monitoring endpoints → React. The worker still controls retry timing and classification. The dashboard displays the worker’s recorded results.

### API and React flow

The browser calls Vite on 5173. Vite forwards /api/auth unchanged to FastAPI on 8000 and strips /api from the data routes. For example /api/events becomes /events on FastAPI. The browser sees one origin and sends the HttpOnly session cookie automatically. FastAPI validates the session for dashboard reads and retry requests. Retry also requires the same origin and the existing loopback check. POST /events remains available to the machine payment source.

- **getEvents** applies exact status, source and event type filters. The backend supports limit, offset and has_more. The UI reports a record range without a global total. Free-text search is clearly scoped to the currently loaded page. Exact source and event type inputs replace fixture-derived dropdowns because there is no options-discovery API.
- **getEvent** reads one event and its ordered attempts in a single backend snapshot. The drawer shows reserved manual slots separately from attempts that have actually occurred. The API omits payment payloads, so the synthetic payload panel was removed.
- **getMetrics** reads closed windows for the configured receiver only, with UTC range bounds. The chart controls select the last 15, 30 or 60 minutes from the single bounded hour fetch. Missing observations remain gaps. The browser keeps stored decimal rates as ratios and formats them as percentages at display time.
- **getAlerts** applies server-side active/model filters and has_more pagination. Text search is limited to the current page. The drawer shows the score, threshold and revision that belong to the stored alert, including historical model versions.
- **getSummary** reads exact database status counts and the active alert count efficiently in one aggregate statement. Success rate is delivered divided by accepted for the same scope. The chart series alone is scoped to the configured receiver.
- **retryEvent** posts expected_attempt_count. HTTP 202 means scheduled. The subsequent GET shows execution. HTTP 409 means the state or eligibility changed, so the dashboard keeps the timeline and refreshes it. HTTP 401 returns to sign-in and unmounts the polling loops.

Native Fetch returns a promise. async and await let each loader read as a sequence. JSON parsing happens once and the service checks both the HTTP status and the expected shape. useState stores filters and loaded data. useEffect owns each timer and AbortController. Cleanup cancels obsolete requests when the page or filter changes.

### Polling and countdown

A visible page refreshes approximately every five seconds. A waiting or processing event drawer refreshes approximately once per second and slows once the event is terminal. Each loop schedules its next request after the previous one settles. Hidden tabs pause automatic polling. Background refreshes retain the prior view, with a stale message and last-success timestamp if a request fails. The manual Refresh button stays available.

The countdown subtracts the current time from the stored next_attempt_at. At zero it shows Awaiting worker pickup while PostgreSQL still reports RETRY_SCHEDULED. Only real backend responses change the status. The drawer shows the current attempt on IN_PROGRESS, then the persisted HTTP status and duration when complete. A transition to recovered or finally failed can produce a toast once per opened event.

The local dashboard’s existing one-hour inactivity and eight-hour absolute policies still apply. Ordinary background requests validate the signed session without renewing it. The two-minute warning and explicit or interaction-driven renewal stay in AuthGate. New sign-in opens Overview. Refresh during a valid session preserves the page.

### Metrics and anomaly decisions

Delivery observations are grouped into 60-second UTC windows. The worker checks for closed windows roughly every five seconds. With zero observed attempts, rates and P95 are NULL. At one to four attempts, the rates are calculated and P95 remains NULL. Five observed attempts make a complete window eligible, but scoring can still be pending. The UI assigns no classification to an unscored window. Abandoned attempts are recorded independently. EventGuard never manufactures deliveries to reach five attempts.

A window from 09:55:00 through 09:56:00 could be scored at 09:56:04, four seconds after closing. This example illustrates periodic processing. The five-second check is not a guaranteed maximum detection delay because the worker can be busy and storage or scheduling can add time.

A receiver can return HTTP 200 slowly. The pattern can trigger Isolation Forest even though delivery succeeded. Scoring describes an observed window, not a root cause or prediction. The worker does not retry a successful delivery just because its window is anomalous. The frozen model is if-v2-d98e52d236ac428c with 1,000 training windows, 128 trees, 256 samples per tree and threshold -0.018367479674222253. Earlier experiments, the rejected model candidate, HTTP pooling and retry safeguards remain documented in the Milestone 13 material.

## Run locally in PowerShell

Run from the EventGuard repository. Start PostgreSQL and retain the existing eventguard_dev and eventguard_test databases. Keep local credentials in the ignored local account configuration.

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
~~~

In separate terminals:

~~~powershell
$env:EVENTGUARD_DEMO_FAULTS = '1'
.\.venv\Scripts\python.exe -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001
~~~

~~~powershell
.\.venv\Scripts\python.exe -m backend.worker.worker --database eventguard_dev --receiver-port 8001
~~~

~~~powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
~~~

Open http://127.0.0.1:5173 and sign in. For a different receiver port, set VITE_EVENTGUARD_RECEIVER_PORT before starting Vite and use the same port for the worker.

### Repeat verification

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_live_dashboard.mjs
~~~

The browser script uses the ignored account login file or EVENTGUARD_LOGIN_FILE. It creates a unique synthetic source, submits through real HTTP, and resets the fault simulator to normal in its cleanup. It preserves existing database records. Run only against the local demo services. The older verify_dashboard.mjs script is the Milestone 14 mock baseline verifier.

## Interview practice

- **Why does HTTP 202 not mean delivered?** The intake or manual retry was accepted. A later worker attempt determines delivery.
- **Why use has_more instead of counting the page?** The page length cannot establish how many total records match the filters.
- **Why cancel a fetch on filter changes?** A slow old response could overwrite the newer results.
- **Why can the countdown reach zero while the status is still scheduled?** The worker must claim the event and persist the next status.

Practice by filtering your synthetic source, opening a retrying event, and matching its timeline with these read-only queries in eventguard_dev:

~~~sql
SELECT id, event_key, status, attempt_count, manual_retry_count,
       next_attempt_at, retry_not_before
FROM events WHERE source = 'YOUR-SYNTHETIC-SOURCE' ORDER BY created_at;

SELECT e.event_key, a.attempt_no, a.http_status, a.duration_ms,
       a.outcome, a.is_manual, a.started_at, a.finished_at
FROM delivery_attempts a JOIN events e ON e.id = a.event_id
WHERE e.source = 'YOUR-SYNTHETIC-SOURCE' ORDER BY e.event_key, a.attempt_no;

SELECT window_start, attempt_count, error_rate, timeout_rate, p95_latency_ms, retry_rate
FROM metric_windows
WHERE destination = 'http://127.0.0.1:8001/demo/receive'
ORDER BY window_start DESC LIMIT 10;
~~~

## Verified live results

The run used synthetic source m15-live-1797000575115 in eventguard_dev. It created 11 distinct events and recorded 20 worker attempts. The existing records were preserved. The receiver was reset to normal.

| Scenario | Actual result |
| --- | --- |
| Normal delivery and replay | HTTP 200 on the only worker attempt. Intake replay returned the same event ID. Receiver replay returned HTTP 200. PostgreSQL still contained exactly one order and one receipt for this key. |
| Automatic recovery | HTTP 503 → 200. The drawer displayed the real countdown to 14:50:00.997741 UTC and refreshed to show the second attempt. |
| Permanent error | HTTP 400 once, final FAILED, manual retry returned 409. |
| Persistent outage | Six automatic HTTP 503 attempts ended in FAILED. A stale attempt count returned 409. The first UI retry added a seventh attempt. Two concurrent requests for attempt eight returned 202 and 409. The eighth attempt was manual and no ninth was accepted. |
| Manual recovery | An HTTP 429 Retry-After hold rejected an early request with 409. After the hold, the dashboard accepted a manual retry, the worker recorded HTTP 200, and the original event became DELIVERED with both attempts intact. |
| Slow-success anomaly | Six delivered HTTP 200 attempts in the 14:52 UTC window. P95 was 2055 ms, and error, timeout and retry rates were all zero. The score was -0.09094238677658162 against -0.018367479674222253. Window revision 1 produced active alert d8479a46-39c5-4f63-8e54-dbce8f458b0a at 14:53:04.095718 UTC, 4.096 seconds after closure. |
| Session and UI | Chrome confirmed protected reads and retry, Overview after login, page preservation on refresh, background reads leaving session deadlines alone, and polling stopping on logout. Separate checks forced a 401 and advanced the browser clock through idle expiry. Both stopped polling. |

Pytest passed 145 tests with one existing Starlette TestClient deprecation warning. The frontend passed 10 tests. The final Vite build succeeded in 670 ms. The live Chrome runner passed 10 scenario groups. A separate final smoke run opened all four routes and two distinct alert drawers at desktop, tablet and phone sizes with no unexpected console messages.

[Overview](milestone-15-media/01-live-overview.png) · [Events](milestone-15-media/02-live-events.png) · [Metrics](milestone-15-media/03-live-metrics.png) · [Alerts](milestone-15-media/04-live-alerts.png) · [Retry countdown](milestone-15-media/05-live-retry-countdown.png) · [Updated delivery timeline](milestone-15-media/06-live-delivery-timeline.png) · [Anomaly evidence](milestone-15-media/07-live-anomaly-details.png)

### Scope and trade-offs

Filtering on source and event type is exact on the server. Text search is local to the loaded page. Counts are global on Overview. Metrics show the last hour for the configured receiver; historical alerts retain their own destinations, scores and thresholds. Polling is deliberate for this local project. It reuses authenticated HTTP reads and reflects committed rows without adding another transport. A fresh database or quiet receiver can legitimately display an empty chart. A delivered count and its corresponding rate come from real rows, even when recent telemetry is empty.

### Additional session and outage checks

A separate Chrome run waited through the renewal throttle and navigated to Metrics. The real renewal response advanced idle expiry and retained the absolute deadline. Another Chrome run stopped the actual local API, preserved the last real total of 517 under the stale indicator, and removed the indicator after the API restarted. FastAPI /health returned HTTP 200 after restart.

### Changed paths

| Area | Files |
| --- | --- |
| Backend | backend/app/auth.py, monitoring.py, monitoring_schemas.py, manual_retry.py |
| Live service and shared frontend helpers | frontend/src/data/api.js, monitoring.js, usePolling.js. mock.js remains for fixture-based tests. |
| Frontend integration | frontend/src/App.jsx, AuthGate.jsx, pages/Overview.jsx, Events.jsx, Metrics.jsx, Alerts.jsx, ui/Charts.jsx, Primitives.jsx, Shell.jsx, styles.css, vite.config.js |
| Verification | tests/test_auth.py, tests/test_monitoring_api.py, frontend/test/live-api.test.js, scripts/verify_live_dashboard.mjs |
| Handoff | ROADMAP.md, docs/milestone-15.md, docs/milestone-15-media/ |

A separate controlled browser check moved the countdown to zero on real event f0b2d8e8-2b4a-4fd3-a133-1f77168a5a6c. The API still reported RETRY_SCHEDULED and the drawer displayed Awaiting worker pickup. Chrome then observed Processing attempt 2, real delivery success and the recovery toast. The receiver was reset to normal.
