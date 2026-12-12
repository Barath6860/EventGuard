# EventGuard Testing Lab

Project: **EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**.

Testing Lab is an authenticated local demonstration page. It turns a scenario selection into synthetic payment traffic and displays the results of the same application used by the other dashboard pages.

## Run natively on Windows

From the project folder, keep PostgreSQL running with the existing EventGuard databases. If a service is already running, use its terminal to stop it before restarting that service with the demo settings. Use one ordinary worker.

```powershell
# Run once. This preserves an existing private credential.
$labKey = Join-Path (Resolve-Path '.env.auth-local').Path 'lab-token'
if (-not (Test-Path -LiteralPath $labKey)) {
    [IO.File]::WriteAllText(
        $labKey, [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
    )
}
```

Start each service in a separate PowerShell terminal in the project folder.

```powershell
# Terminal 1 — backend
$env:EVENTGUARD_TESTING_LAB = '1'
$env:EVENTGUARD_LAB_TOKEN_FILE = Join-Path (Resolve-Path '.env.auth-local').Path 'lab-token'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers

# Terminal 2 — receiver
$env:EVENTGUARD_DEMO_FAULTS = '1'
$env:EVENTGUARD_LAB_TOKEN_FILE = Join-Path (Resolve-Path '.env.auth-local').Path 'lab-token'
.\.venv\Scripts\python.exe -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers

# Terminal 3 — worker
.\.venv\Scripts\python.exe -m backend.worker.worker --database eventguard_dev --receiver-port 8001

# Terminal 4 — frontend
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Open [EventGuard](http://127.0.0.1:5173/), sign in, and select **Testing Lab**. Choose **Demonstration**, choose **Subtest**, and select **Run demonstration**. Expand **Expected versus observed**, **HTTP evidence**, or an event’s **Delivery timeline and stable key**. **Open event details** opens the ordinary event drawer. Use the **Events**, **Metrics**, and **Anomaly Alerts** links for the other views. See [the interview walkthrough](interview-demos/00_README.md) for the exact steps for all 13 groups.

## Architecture and code

1. **Form and API.** [TestingLab.jsx](../frontend/src/pages/TestingLab.jsx) renders the scenario selector and the bounded settings. [testing_lab.py](../backend/app/testing_lab.py) authorizes requests using the existing local session and same-origin checks. [lab_settings.py](../backend/app/lab_settings.py) validates the selected subtest, count and delay. It builds synthetic payments from the real receiver schema.
2. **Start and execution.** The start route responds HTTP 202 immediately with a run UUID and a dedicated source. [lab_runner.py](../backend/app/lab_runner.py) starts one asynchronous orchestration task and retains the most recent run in memory. It uses an in-process ASGI HTTP client to invoke the actual intake route, including its validation and transaction. PostgreSQL stores the accepted events. The regular worker makes the real outbound HTTP request. Only the configured receiver can be targeted. The runner neither creates delivery attempts nor directly alters orders, metrics, or scores.
3. **Fault control.** [receiver/faults.py](../receiver/faults.py) owns one fault slot. A lab fault names one source/key pair and its owner UUID. The receiver protects changes with a lock, expires the lab ownership using a monotonic clock, and refuses a reset or overwrite from a different owner. The lab obtains a 30-second lease and renews it roughly every ten seconds while it needs it. Swagger requests retain their original shape. They cannot replace a live lab fault, and the lab will not replace a pre-existing Swagger fault.
4. **Evidence and progress.** [lab_evidence.py](../backend/app/lab_evidence.py) reads records scoped to the run’s source and queries the destination’s exact metric window. [lab_scenarios.py](../backend/app/lab_scenarios.py) compares the observed outcomes with each scenario. [lab_traffic.py](../backend/app/lab_traffic.py) aligns traffic with the next UTC minute and accounts for contamination. [LabEvidence.jsx](../frontend/src/pages/LabEvidence.jsx) renders the actual attempts, HTTP responses, receipts, model evidence and UTC/IST presentation. Browser reads use the existing abortable polling hook. The countdown uses the original timestamp and never schedules work.
5. **Duplicate and rollback evidence.** An intake repeat uses the identical envelope. A changed-content conflict sends the same identity with a different amount. For receiver rollback, payment B uses the same order ID as payment A and a fresh event identity. The failed transaction removes B’s tentative receipt while preserving its accepted event and failed attempt.
6. **Concurrency evidence.** Testing Lab invokes the actual authenticated retry route via the ASGI application, with the caller’s origin and session cookie. The browser’s selected run determines the event and attempt count. The route still acquires its ordinary PostgreSQL row lock and enforces eligibility. The extra verification action is scoped to a specific state, such as eight attempts already recorded.

### Endpoints

| Method and path | Purpose |
| --- | --- |
| GET `/lab` | Authorized availability, destination, receiver state, and latest run |
| POST `/lab/runs` | Admit a validated run with HTTP 202, or reject an occupied runner with 409 |
| GET `/lab/runs/{run_id}` | Get the actual run, evidence, and advice for an interrupted run |
| POST `/lab/runs/{run_id}/cancel` | Signal the owner task to stop generating and release its fault |
| POST `/lab/runs/{run_id}/verify` | Trigger the selected race, early hold, or ninth reservation check |
| POST `/lab/reset` | Stop an active run and release only its fault, or report the current state |
| GET/POST `/demo/lab-fault` on the receiver | Private health/read and ownership control, guarded by the dedicated secret |

Browser calls use the same-origin `/api/lab` proxy. Receiver control is never forwarded to the browser.

### Lifecycle, safety, and limits

- Default mode is disabled. Authenticated navigation can show its disabled state. Execution requires the opt-in environment flag and the separately configured receiver demo control. The token stays in ignored local configuration or in file-backed secrets mounted only to backend and receiver.
- A single Uvicorn backend process and a single receiver process are the supported demo setup. Runs are capped at four minutes and batches at eight generated events. Accepted events persist even if the browser leaves, logs out, expires, or cancels. A bounded task can run to completion or stop at its deadline. Operator actions after login expiry require a new authenticated session. Polling itself does not renew the idle deadline.
- Cancellation stops orchestration and owned fault changes. An already accepted event can still be picked up, and an already dispatched HTTP request can still finish. Backend restart loses the in-memory snapshot. The browser can recognize the interrupted run ID in the same tab, and Events still shows the durable records. A stale lab fault expires in the receiver even if cleanup never runs.
- The receiver HTTP simulator provides normal, unavailable (503), slow, timeout, rate limiting (429), bad request (400), and post-commit timeout. The 422 is ordinary receiver validation of an incomplete business payload. Default retryable HTTP statuses are 429, 502, 503, and 504, plus connection errors and timeouts. HTTP 500 is enabled only with the worker’s existing opt-in. The simulator has no 500, 502 or 504 modes.
- Destination timestamps are UTC internally. IST is the initial display choice. The same epoch time drives retries and session policies. The deployed model is `if-v2-d98e52d236ac428c`, trained on 1,000 windows using 128 trees, up to 256 samples per tree, five features, and threshold `-0.018367479674222253`.
- Metric windows cover 60 seconds. The roughly five-second telemetry check is a cadence, and worker load can delay scoring. The empty demonstration needs an established destination series. Outside traffic makes a planned empty or sparse window incomplete. No traffic is deleted or inserted to change the window. Slow success may score anomalous without triggering retries. The lab reports observed classifications and does not claim a root cause.
- The dashboard has no browser-only worker interruption. The optional [external observer](../scripts/observe_lab_worker.py) prompts before running a dedicated worker that it owns. It cannot manage other processes. The ordinary website continues to observe leases, attempts and confirmed orders. See the durability guide for the exact external workflow.
- Docker configuration forwards the lab API and mounts a separate lab token for the private receiver control. Run the existing setup script again to create the new token file without overwriting existing secrets. Set both `EVENTGUARD_TESTING_LAB=1` and `EVENTGUARD_DEMO_FAULTS=1` for an opted-in Compose run. Docker execution is recorded in the Milestone 17 runtime audit.

## Reproduce checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_testing_lab.mjs
```

The Chrome runner generates fresh synthetic records and saves the actual browser-observed results. Its default durability case observes the worker and does not interrupt a running service. Use `EVENTGUARD_LAB_GROUPS` to repeat specific groups and `EVENTGUARD_LAB_EVIDENCE` to choose a separate output folder.

## Interview questions

- **Why can a failed delivery demonstration pass?** A terminal HTTP 400, a conflict rejected with 409, or a transport timeout can be the expected application result. The test passes when the recorded evidence matches the expectation.
- **Where is the durability boundary?** PostgreSQL commits the intake before 202. Run progress is temporary. Accepted events, delivery attempts, schedules, business receipts, scores and alerts survive a restart.
- **Why separate the simulator and worker?** The simulator produces a controlled fault. The worker responds only to actual HTTP and transport outcomes, so the same retry code runs during a demonstration.
- **What limits duplicate effects?** Intake deduplicates envelopes. A cooperating receiver atomically saves one receipt and one order, so ambiguous delivery can be retried without repeating the business operation.

Practice: choose a 12-second Retry-After and explain the stored schedule, the live countdown, and the actual pickup time using the same event’s timeline.

## Explain the database and model evidence in an interview

- **Atomicity** means the receiver's new receipt and order commit together or both roll back. **Consistency** includes the unique order ID and the receipt-to-order relationship. **Isolation** means another transaction cannot observe the tentative receipt as committed, and the retry endpoint locks its event row while reserving a slot. **Durability** means committed intake records, attempts, receipts and orders survive a process restart. In the rollback test, the second event and its HTTP 409 attempt stay durable because they were saved in separate backend transactions. In the post-commit timeout test, the receiver transaction really committed before the sender observed a transport failure.
- **Attempt count** counts finished observed attempts, with abandoned attempts reported separately. **Error rate** is failed observed attempts divided by observed attempts. **Timeout rate** is timeouts divided by observed attempts. A timeout contributes to both error and timeout rates. **Retry rate** is observed attempts numbered above one divided by all observed attempts. **P95 latency** uses the nearest-rank 95th percentile, and is missing below five observations.
- A stored backoff of 4.6 seconds after attempt 3 consists of the nominal four seconds plus 0.6 seconds of jitter, provided Retry-After did not select the later time. Queue pickup can be later than this timestamp. A successful HTTP 200 still contributes to latency and can help flag an anomaly, but the retry worker treats it as delivered.
- For alternate native ports, match the worker's receiver port, backend EVENTGUARD_LAB_RECEIVER_PORT and frontend VITE_EVENTGUARD_RECEIVER_PORT. Docker uses the private receiver hostname and the default worker port.

## Actual verification results

Native Chrome ran the demonstrations using the local application and development database. The worker interruption was observed in Chrome against a dedicated test stack and a disposable worker in eventguard_test. A separate healthy-traffic run used the same isolated native stack.

- Complete backend regression suite: **159 passed** with one existing Starlette TestClient deprecation warning. The final focused lab suite passed **10 tests**.
- Frontend regression suite: **16 passed**. Native and Docker-destination Vite build configurations compiled. Docker container runtime is pending.
- Chrome verified all five pages at desktop, tablet, and phone widths. Separate checks covered a browser-side simulated network interruption and refresh, IST/UTC presentation and controlled session expiry.
- Local browser endpoint checks returned **401** without authentication and **403** for a cross-origin mutation. The backend tests also verified disabled mode, ownership, expiry and exclusive start.

### Demonstrations

| Group | Verified subtests | Results |
| --- | --- | --- |
| Receiver modes | 8 | normal Passed, unavailable Passed, slow Passed, timeout Passed, rate limit Passed, bad request Passed, post commit Passed, invalid Passed |
| Idempotency | 2 | duplicate intake Passed, duplicate receiver Passed |
| Changed-content conflict | 1 | changed content Passed |
| Automatic retries | 3 | unavailable Passed, timeout Passed, rate limit Passed |
| Attempt budget | 2 | exhaust Passed, manual recovery Passed |
| Retry-After | 2 | within cap Passed, above cap Passed |
| Transaction rollback | 1 | same order Passed |
| Anomaly detection | 4 | slow Passed, errors Passed, timeouts Passed, combined Passed |
| Worker recovery, external interruption | 1 | external restart Passed |
| Concurrent retries | 1 | retry race Passed |
| Healthy traffic during retry wait | 1 | scheduled wait Passed |
| ML eligibility | 4 | empty Passed, sparse Passed, normal Passed, abnormal Passed |

Observed demonstration totals: 30 passed.

### Stored model evidence

| Scenario | Observations | Error rate | Timeout rate | P95 (ms) | Retry rate | Score | Classification | Alert |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| anomaly slow | 6 | 0 | 0 | 2069 | 0 | -0.0909424 | Anomaly | d1062c09-8191-44b9-8c79-dc503557b385 |
| anomaly errors | 6 | 1 | 0 | 44 | 0 | -0.163796 | Anomaly | a77f779f-2101-405e-a6ba-cd8bc0a0eb02 |
| anomaly timeouts | 11 | 0.545455 | 0.545455 | 7189 | 0.545455 | -0.326719 | Anomaly | 836d609c-04f1-4360-adbb-5ee163155dd4 |
| anomaly combined | 9 | 0.555556 | 0.333333 | 5086 | 0.333333 | -0.324537 | Anomaly | 4fb6ed3e-81e0-48dd-8c59-54e2ab0cfeaa |
| eligibility empty | 0 | — | — | — | — | — | Unscored | — |
| eligibility sparse | 3 | 0 | 0 | — | 0 | — | Unscored | — |
| eligibility normal | 6 | 0 | 0 | 154 | 0 | 0.00865776 | Normal | — |
| eligibility abnormal | 6 | 0 | 0 | 2065 | 0 | -0.0909424 | Anomaly | bb93940b-bc3d-4a61-b526-1af43ea7fe35 |

The [preflight capture](interview-demos/media/chrome-preflight.json) preserves the original six-payment timeout run which did not have time to start its sixth payment, and the earlier browser observer timeout during the healthy-traffic case. The timeout-only default uses five payments because that satisfies the eligibility minimum and fits the slower verification cadence. All other eligible batch defaults use six.

### Evidence files

- [Chrome runs](interview-demos/media/chrome-results.json) · [External restart](interview-demos/media/durability/chrome-results.json) · [Isolated healthy traffic](interview-demos/media/healthy/chrome-results.json)
- [Responsive Chrome sweep](interview-demos/media/chrome-layout.json) · [Outage, timezone, and session verification](interview-demos/media/chrome-resilience.json)
- [Live retry](interview-demos/media/04-live-retry.png) · [Actual alert drawer](interview-demos/media/08-live-alert.png) · [Phone](interview-demos/media/layout-phone.png)

### Final reconciliation

Read-only SQL reconciled the browser evidence with 64 terminal event records and eight current metric windows. The original development HTTP 422 example remained FAILED with one attempt, 1281 ms duration, no orders and no receipts. Chrome cancelled a persistent fault after its first recorded 503, and the accepted event stayed stored while the receiver returned to normal.

The complete source changes are the lab modules, FastAPI route registration, scoped receiver ownership, React pages and style, existing API/navigation/polling integration, test and observer scripts, tests, documentation, and native/Docker proxy and configuration wiring. The worker, retry rules, validation rules, model, database schema, and historical experiment records retain their existing roles.


## Webhook Security — group 13

Choose **Webhook Security — HMAC Verification** and select a subtest. The authenticated backend controls the exact body, timestamp and signature, then calls the same intake route used by the synthetic payment CLI. The browser displays the scenario, response status and database evidence. For failures before intake persistence, the run has zero events, attempts, confirmed orders and receipts. Existing groups also submit signed requests internally. [Protocol, startup, and security walkthrough](milestone-17c-hmac.md) · [Interview demo](interview-demos/13_webhook_security.md).

## Group 14 — Circuit Breaker

Run the [Circuit Breaker demos](interview-demos/14_circuit_breaker.md) with the default threshold of three and cooldown of 30 seconds. The original 13 Lab groups can be replayed in the separately labeled isolated compatibility profile using a threshold of 100. This keeps older demonstrations expecting uninterrupted repeated failures intact, while the worker still applies a circuit. Group 14 separately exercises the real default attempt budget including three-failure gating. The Lab's run progress remains in memory. Event, attempt and circuit records remain in PostgreSQL.
