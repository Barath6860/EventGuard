# Milestone 23 — One request for a private dashboard refresh

## What happens when the live stream stops

The browser waits a random amount of time. If the stream has not returned, it sends one signed-in GET request to `/api/dashboard/overview?destination=…`. The destination selects the hour of metrics for the receiver. The remaining sections keep the same scope as the live overview.

FastAPI checks access and loads the same five sections that it sends over the live stream.

| Section | Data |
|---|---|
| Summary | Event totals, active alerts and worker health where available |
| Events | Five recent events |
| Alerts | Three recent active alerts |
| Windows | Up to 60 metric windows from the last complete hour of minutes |
| Circuits | Delivery circuit states |

The browser checks the response before displaying it. Failed reads still use the existing random waits and exponential backoff. A live update stops backup polling. The read-only public demo has a separate API and does not use this fallback. Delivery workers and the ML model are unchanged.

## What is shared

Each request still needs its own valid session. Requests for the same username and destination that overlap in one API process can wait for the same database work. Different users and filters stay separate. Closing a tab cannot cancel another tab's read. Once the work finishes or fails, the server removes that entry. There is no saved result for future requests. The route rechecks expiry before returning a private, no-store response.

For 258 dashboards, one complete round now takes 258 HTTP requests instead of 1,290. This is 80% fewer requests per round. The server still performs several database queries to build a response. A slow section can delay the whole refresh. A failed section still requires a retry of the full overview. Separate detail pages keep their existing APIs.

## Run the checks

Use the [Milestone 23 setup](milestone-23.md) on a disposable local machine. The load scripts use real local HTTP and PostgreSQL, synthetic data and four workers. Use a new, empty, migrated native eventguard_test database before each Python command. Never run these tests against a hosted service. The browser test uses Playwright and Chrome. The following PowerShell commands assume you are in the repository root with the dependencies installed. Validation used a Linux host.

```powershell
npm --prefix frontend test
npm --prefix frontend run build
python -m pytest -q
python -m scripts.check_burst --sustained --aggregate
$env:CHROMIUM_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"
python -m scripts.check_recovery
```

For the older five-request comparison, omit `--aggregate`. The sustained test checks both whether every dashboard succeeded at least once and whether each last refresh succeeded. Intermediate errors are counted separately. The test simulates one account and destination for one minute with no SSE recovery. It does not measure 258 separate accounts or 15,000 users.

## Code and interview practice

- backend/app/live.py and backend/app/main.py define the endpoint and track overlapping reads.
- frontend/src/App.jsx and frontend/src/data/api.js select the private endpoint and validate the five sections.
- tests/test_live.py and frontend/test/live-api.test.js check access, sharing, cancellation, errors and response completeness.
- scripts/check_burst.py and scripts/check_recovery.py verify sustained HTTP load and real browser behavior.
- ROADMAP.md, docs/final-report-performance.md and this note record the evidence.

1. How does one browser request still require several SQL queries?
2. Why include both username and destination when sharing a read?
3. What happens to a shared read when one dashboard closes?

Practice calculating the request count for 500 dashboards over three complete rounds with both designs.

## Browser and regression evidence

Chromium loaded the page once and made three stream requests and two combined fallback requests. It made no separate overview reads for the five sections. It returned to Live twice without page errors. With two deliberately busy responses and a fixed random value, gaps were 5.28 seconds and 10.45 seconds, then 4.17 seconds after a successful read. A forced worker exit led to 101 attempts, 100 deliveries, 100 matched orders and 100 receipts.

The full Python run passed 264 tests with two dependency warnings. A subsequent focused run passed all nine live tests, including an additional cancellation and cleanup case. All 30 frontend tests passed and the production build succeeded.

## Sustained results

Both runs passed. In 60.079 seconds the first run had 2,395 successful responses and 20 busy responses. In 60.043 seconds the repeat had 2,436 successes and zero busy responses. All 258 simulated dashboards succeeded on their first and last reads in each run. See the [performance comparison](final-report-performance.md).
