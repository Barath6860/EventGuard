# Milestone 16 — Reliability and performance experiments

## Baseline and testing strategy

Milestone 15 was audited across 34 paths and committed locally as 15a8a6c. The baseline rerun passed 145 backend tests, 10 frontend tests, a Vite build, and a Chrome check of the four live pages. The [Milestone 15 guide](milestone-15.md) preserves the student's Vite proxy, native Fetch and first Events integration work.

| Test type | EventGuard example |
|---|---|
| Unit | Verify a retry classification, jitter bound, metric formula, or cutoff on known inputs. |
| Integration | Exercise lease claims, deduplication, and transaction rollback against PostgreSQL or call the receiver over a real loopback socket. |
| End to end | Submit a payment through intake, let the worker send it, read PostgreSQL evidence, and open the matching row or alert in Chrome. |
| Regression | Rerun known checks after work to detect broken behavior that used to pass. |
| Load | Send controlled bursts and measure acceptance rate, backlog, delivery rate and latency. |
| Stress | Find where response quality degrades by increasing load. These capped local experiments report behavior at the tested volumes. |
| Fault injection | Make the local receiver deliver HTTP 503, HTTP 429, a pre-commit timeout or a post-commit response loss. |
| Benchmark | Hold the payment and receiver constant and compare fresh HTTPX clients with a pooled client. |
| Experimental control | Use healthy payment windows as controls and label induced faults before looking at model scores. |

Throughput measures completions per unit of time. Latency measures time for one request or event. Acceptance throughput ends at HTTP 202. Delivery throughput extends until the worker records terminal outcomes, so the two can diverge while PostgreSQL stores a backlog.

## Environment and workload

Windows 11 build 26200, Intel Core Ultra 5 125H, roughly 15.4 GiB RAM, Python 3.13, Node 24.13.0, SQLAlchemy 2.1.10, HTTPX 0.29.0, scikit-learn 1.9.1, NumPy 2.5.5, and pandas 3.1.2. The existing loopback topology used Vite 5173, intake 8000, receiver 8001 and PostgreSQL 5432. Isolated reliability services used ports 8036 and 8037 with eventguard_test. Both databases reported Alembic 0007_manual_retry at head with no new upgrade operations detected.

The plan fixed two independent windows each for normal low (6 requests at concurrency 1), normal medium (20 at concurrency 4), normal high (40 at concurrency 8), slow successes (6), HTTP 400 spikes (7), timeouts (5), and combined slow/error/timeout faults (6). A separate three-payment sparse control checked exclusion. Each named batch began in a new UTC minute when the queue was idle. Only one receiver fault target was active at once. The collector verified the first recorded outcome against the configured fault and compared orders and receipts with deliveries. Any missing, unscored, mixed-source or multi-window cohort remained visible in the capture and was excluded from the model comparison.

The experimental harness submitted real HTTP requests. It did not seed metric windows, model scores or alerts. Development evidence was preserved. The reliability harness exported test evidence, then removed the scoped synthetic rows and metric records for the previously unused test destination. The receiver was returned to normal after collection. The first pilot successfully delivered six payments but reused a receiver order ID when starting the next cohort. PostgreSQL correctly returned HTTP 409. Its evidence was retained separately and excluded. The fresh run incorporated the source into every event key and order ID.

The workload stopwatch measured each intake request from client send to HTTP response. Acceptance rate divides accepted requests by the elapsed time from batch dispatch to the last response. Completion rate uses the first event creation and last worker completion timestamps. Queue wait is PostgreSQL creation to attempt start, HTTP duration comes from the worker, and event completion latency is creation to final delivery. A sub-second queue sample shows the largest observed outstanding count, which can miss shorter spikes. CPU and working set are Windows process observations, not whole-system capacity measurements. Postgres uses child processes, so the listener sample is not database-wide resource use.

## EventGuard concepts and safeguards

Payment source → intake → PostgreSQL event → leased worker → HTTP receiver → atomic receipt and order → attempt history → metric aggregation → Isolation Forest → persisted decisions and alerts → protected monitoring endpoints → React.

- **Identity and HTTP.** The database event ID identifies one accepted row. The event key and source identify a logical payment across resubmissions. A hash of this pair becomes the stable delivery key. HTTP 200 is a completed read or acknowledged receiver send, 202 is acceptance or scheduling, 400 is terminal, 401 requires a dashboard session, 409 indicates a conflict or stale retry, 429 is a rate limit, and 503 is an unavailable receiver.
- **Durability and concurrency.** Intake commits before returning 202. The worker locks due events briefly, commits the lease and attempt, then releases the database transaction before HTTP. A lease token guards finalization. A replacement worker can mark the expired attempt abandoned, and a stale worker cannot overwrite the new result. The receiver saves the key, returned confirmation and business effect in one transaction. A failure rolls back uncommitted records. The system can perform multiple delivery attempts while confirming one order.
- **Retry policy.** Six automatic attempts include the initial send and abandoned attempts. Two additional manual slots cap the total at eight. Exponential bases are 1, 2, 4, 8 and 16 seconds with up to 25% positive jitter. A valid Retry-After can delay the next send. A request beyond the 30-second cap blocks automatic rescheduling and preserves the manual hold. Malformed headers return to the existing backoff policy. A stored due timestamp is an earliest time. The worker may start later because of polling, another delivery or bookkeeping.
- **Metrics.** The count includes completed observed delivery attempts. Error rate is failed observed attempts divided by observed attempts. Timeout rate is timed-out observed attempts divided by observed attempts, and timeouts also count as errors. Retry rate counts observed attempt numbers greater than one, divided by observed attempts. Nearest-rank P95 is the value at rank ceil(0.95 × n) in increasing HTTP-duration order. Abandonments are counted separately. Zero observations yield NULL rates and P95. One through four yield rates and NULL P95. Five starts eligibility for scoring. A missing score is unclassified. The system never creates artificial attempts to fill a window.
- **Detection.** The worker groups finished attempts by destination into 60-second UTC windows and checks for closed windows roughly every five seconds. Isolation Forest randomly chooses features and split points. Unusual feature vectors tend to be isolated after fewer splits, yielding a lower decision score. Training fits the model, validation selects the score threshold, and a held-out evaluation estimates performance without tuning. Distribution shift means live input features can differ from the synthetic training input. The deployed model and its frozen cutoff remain if-v2-d98e52d236ac428c and -0.018367479674222253. The historical Phase 13A validation froze the comparison rule at P95 ≥ 650 ms, errors ≥ 10%, or timeouts ≥ 30%. The comparison was computed offline on the same eligible rows.
- **Dashboard and authentication.** Vite proxies browser Fetch calls to FastAPI. React state stores filters and results, props pass data to charts and drawers, and effect cleanup cancels obsolete requests. The API uses limit, offset and has_more. The countdown subtracts the actual next_attempt_at and waits for the worker's status at zero. Session polling does not renew authentication. A genuine interaction can extend the one-hour idle deadline within the eight-hour absolute limit. HTTP retries and model scores are independent.

Precision divides true positives by all positive calls. Recall divides true positives by the actual abnormal windows. F1 balances the two. Accuracy is all correct classifications divided by eligible windows, and false-positive rate is false positives divided by truly normal eligible windows. Timing starts from both minute close and the first controlled fault, and ends at the first stored alert. Five seconds is the check interval, not a guaranteed end-to-end detection limit. Slow HTTP 200 can produce an anomaly and requires no repeat send if delivery succeeded.

Earlier findings remain in the [Phase 13A results](milestone-13a.md), [live false-positive analysis](milestone-13a-live.md), [rejected candidate report](milestone-13b-calibration.md), and [historical 723 ms to 24 ms comparison](milestone-13-completion.md). Those samples and the new paired replays use different runs.

## Reproduce from PowerShell

Start the four standard services as documented in the [Milestone 15 guide](milestone-15.md#run-locally-in-powershell). Keep one development worker and enable the receiver's loopback demo control. Use a new output directory for repetitions. Do not run the isolated reliability harness concurrently with Pytest because both use eventguard_test.

~~~powershell
$results = 'docs/milestone-16-results-repeat'
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
.\.venv\Scripts\python.exe -m scripts.collect_milestone_16 --output "$results/live.json"
.\.venv\Scripts\python.exe -m scripts.verify_milestone_16_reliability --output "$results/reliability.json"
.\.venv\Scripts\python.exe -m scripts.verify_milestone_16_reliability --supplemental --output "$results/reliability-supplemental.json"
$source = (Get-Content "$results/live.json" -Raw | ConvertFrom-Json).cases[0].source
.\.venv\Scripts\python.exe -m scripts.measure_milestone_16_pool --source $source --output "$results/pooling.json"
.\.venv\Scripts\python.exe -m scripts.analyze_milestone_16 $results
$env:EVENTGUARD_M16_OUTPUT = $results
node scripts/verify_milestone_16_browser.mjs
$env:EVENTGUARD_BROWSER_MEDIA = "$results/e2e-media"
node scripts/verify_live_dashboard.mjs
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
foreach ($db in @('eventguard_dev','eventguard_test')) {
  $env:EVENTGUARD_DB = $db
  .\.venv\Scripts\python.exe -m alembic current
  .\.venv\Scripts\python.exe -m alembic check
}
Remove-Item Env:EVENTGUARD_DB
~~~

For the auth clock test, use an isolated FastAPI test process at port 8038, replace backend.app.auth.session_now with a function that reads an integer Unix timestamp from a temporary file, and fall back to the original server clock until the file exists. Start an isolated Vite on 5178 with the same proxy mappings pointed at 8038. Set EVENTGUARD_DASHBOARD_URL to http://127.0.0.1:5178/ and EVENTGUARD_VERIFY_CLOCK to the same temporary file before running scripts/verify_milestone_16_browser.mjs. The browser then controls elapsed time through real login, renew and monitoring requests. The production process has no test-clock parameter.

## SQL and Postman practice

In pgAdmin on eventguard_dev, set the source string to an experiment cohort. The exported attempt rows include scheduled, started and finished timestamps.

~~~sql
SELECT e.event_key, e.status, a.attempt_no, a.http_status, a.error_type,
       a.scheduled_at, a.started_at, a.finished_at, a.next_attempt_at, a.is_manual
FROM events e JOIN delivery_attempts a ON a.event_id = e.id
WHERE e.source = 'YOUR-SYNTHETIC-SOURCE'
ORDER BY e.event_key, a.attempt_no;

SELECT w.window_start, w.attempt_count, w.error_rate, w.timeout_rate, w.p95_latency_ms,
       w.retry_rate, s.score, s.threshold, s.is_anomaly, a.first_detected_at
FROM metric_windows w
LEFT JOIN anomaly_scores s ON s.window_id = w.id AND s.window_revision = w.revision
LEFT JOIN anomaly_alerts a ON a.score_id = s.id
WHERE w.destination = 'http://127.0.0.1:8001/demo/receive'
ORDER BY w.window_start DESC LIMIT 20;
~~~

In Postman, use POST http://127.0.0.1:8000/events with application/json and a new event key and order ID. The exact synthetic request bodies and intake responses from the run are in live.json. Repeat one request and compare the returned event ID. For authenticated reads in Postman, use the local auth login and its same-origin header with the same host, then call GET /events/{event_id}. Use POST /events/{event_id}/retry with expected_attempt_count to check 202 or 409 against the recorded timeline. Keep the lab receiver reset to normal.

## Interview questions

- **Why can many deliveries produce one order?** The HTTP operation may be repeated after response loss. The receiver's stable key and atomic commit cause replays to return the saved result.
- **Why might the next attempt begin after its due time?** The due time is a lower bound. The single worker may be processing another event or sleeping between polls.
- **Why is a sparse window excluded from accuracy?** It did not get a model decision. Counting it as normal or missed would change the denominator dishonestly.
- **Why compare intake throughput and delivery throughput separately?** The first measures how quickly work enters durable storage. The second includes worker execution and receiver time.

Practice by picking one exported retry and computing the delay from its failure to its scheduled retry, then to the actual retry. Pick one window and recompute all five features from the attempt rows.

## Actual experiment results

The fresh development cohort m16-79187e1365 submitted 183 distinct payments, all accepted through HTTP 202. The worker recorded 197 attempts, confirmed 165 orders and left 18 terminal failures from the controlled fault scenarios. All 132 normal low, medium and high workload payments delivered on their initial attempt. The three sparse control payments also delivered once.

| Experiment | Observed evidence |
|---|---|
| 1. Normal traffic | Both 6-payment batches delivered all six. Both 20-payment batches delivered all 20. Both 40-payment batches delivered all 40. The 40-payment batches accepted 62.61–62.70 events/s and completed 17.47–18.38 events/s. HTTP P95 was 26–44 ms, queue P95 was 1,494–1,693 ms and completion P95 was 1,518–1,731 ms. |
| 2. Automatic recovery | Three isolated 503 cases recovered to 200. Persistent 503 produced exactly six automatic attempts. 502 and 504 recovered to 200. HTTP 400 and default HTTP 500 stopped after one attempt. With the receiver down, the local worker recorded a timeout and recovered after it returned. The test suite additionally exercises explicit HTTPX connection-error classification. |
| 3. Backoff and jitter | Stored delays after the five failed attempts were 1.051, 2.285, 4.187, 9.593 and 16.423 seconds. Actual pickup lagged due time by 0.105–0.870 seconds. The invalid header used normal backoff. Numeric and HTTP-date Retry-After were respected. A 35-second hold stopped automatic scheduling. |
| 4. Idempotency | Repeated intake returned the original ID. Changed content returned 409. Sequential and concurrent receiver replays returned 200 with one order. A conflicting order left zero new receipts and orders. Before-commit timeout showed zero effects before recovery. After-commit timeout showed one effect before the replay and one afterward. |
| 5. Worker restart | A queued row persisted while the worker was down. A scheduled 429 retry survived a worker restart. Killing a worker after receiver commit left its attempt STARTED and its order committed. A replacement worker recorded ABANDONED then DELIVERED. PostgreSQL still held one order and receipt. A later worker restart preserved the exact stored score and alert IDs. The automated stale-finalization test rejected the earlier lease token. |
| 6. Independent anomaly cohorts | The six healthy windows were classified normal. Both slow-success windows had 2090–2132 ms P95, zero errors, zero retries and active alerts. All error, timeout and combined windows triggered alerts. Three successful observations left the sparse control unscored with NULL P95. |
| 7. Connection pooling | Across 16 requests per arm, median fell from 416.23 to 36.16 ms, P95 from 4480.36 to 1655.45 ms, and serial replay throughput increased from 0.76 to 5.24 requests/s. Client instances fell from 16 to two. First-request median was 1164.95 ms fresh and 1241.86 ms pooled, so this replay benchmark shows gains from reuse after setup. |
| 8. Manual retry and concurrency | A stale request returned 409. Concurrent requests for the same attempt returned one 202 and one 409. The winning manual retry delivered the same logical payment. The live browser run exercised the hold, permanent and delivered restrictions and the eight-attempt budget. |
| 9. Dashboard and auth | Desktop, tablet and phone rendered all four live pages. Chrome verified filtering, pagination across polls, row/detail pairing, current model evidence, and real stale state during a FastAPI restart. Controlled clocks verified the 60-minute idle and eight-hour absolute limits, two-minute warnings, and a capped Continue action. |
| 10. Bounded load and resources | The 40-payment bursts briefly reached 40 outstanding records. In the mixed run, all 20 healthy payments delivered before a scheduled 429 retry became due, and the retry then returned 200. The sampled worker used 4.328 CPU seconds over the monitored subset, with a median working set of 38.32 MiB and max sampled 39.83 MiB. Listener-only PostgreSQL CPU was unavailable. |

Two medium bursts completed more slowly than the two larger bursts, so these six measurements do not establish a monotonic capacity curve. Observed per-run medians and P95 also varied with machine activity. In the pooled benchmark, the fresh-client run medians differed materially (208 and 2336 ms). The pooled warm median of 35.31 ms excludes the first request in each run. These are paired local replay measurements, while the earlier 723 ms → 24 ms result measured a historical full-worker delivery comparison.

## Detector comparison and controlled counterfactuals

Both the deployed Isolation Forest and the previously frozen rules produced **8 true positives, 6 true negatives, 0 false positives and 0 false negatives**. Accuracy, precision, recall and F1 were 100% for each, with a 0% false-positive rate and 2/2 slow-success detection. Confusion matrices use rows for actual normal/abnormal and columns for predicted normal/abnormal, giving [[6, 0], [0, 8]] for both. The three-attempt control is excluded. The forest tied the baseline on this sample. The small sample and used fault scenarios do not establish general accuracy or superiority.

The forest's observed median delay was 2.431 seconds from window close (range 0.859–4.255 seconds) and 61.247 seconds from fault onset (range 59.773–63.052 seconds). The fixed rules were calculated offline, so there is no measured baseline processing or alert latency. No production baseline was introduced.

- **Single attempt versus automatic retry.** Among nine selected faulted events, no first attempt succeeded. Reading the first attempt alone gives 0/9 deliveries as a counterfactual, while the live system recovered 7/9. The persistent 503 and permanent 400 remained failed.
- **Immediate versus jittered scheduling.** A zero-wait line is an offline reference. The three measured first retries received separate stored delays. Their timing demonstrates spacing, while a synchronized burst claim remains theoretical for this test.
- **Repeated sends versus business effects.** Direct receiver replays and retried worker attempts each preserved one matching business effect. The [business effects chart](milestone-16-results/business-effects.svg) counts worker attempts separately from direct replay requests.
- **Manual versus automatic refresh.** One manual Overview refresh completed its summary response 382 ms after clicking. Observed automatic waits were 4276, 5204 and 5223 ms, including an initial partial interval. Manual timing measures a user-triggered response and automatic timing measures polling cadence.
- **Historical version display.** Only if-v2-d98e52d236ac428c exists in this development database, so the live browser verified the stored threshold of that version. The versioned database integration test verifies historical threshold selection and evidence. No artificial historical alert was added. Closed-port failure on this Windows host surfaced as a timeout rather than a separate connection-error attempt.

## Evidence and graphs

- [All measurement tables](milestone-16-results/measurements.md) and [classification summary](milestone-16-results/summary.json).
- [Raw live capture](milestone-16-results/live.json), [restart and fault traces](milestone-16-results/reliability.json), [supplemental traces](milestone-16-results/reliability-supplemental.json), [mixed-load trace](milestone-16-results/mixed-load.json), and [pooling samples](milestone-16-results/pooling.json).
- [Window CSV](milestone-16-results/windows.csv), [workload CSV](milestone-16-results/workloads.csv), [retry interval CSV](milestone-16-results/retry-intervals.csv), [backlog samples](milestone-16-results/queue-samples.csv), and [Windows resource samples](milestone-16-results/resources.csv).
- [Throughput](milestone-16-results/throughput.svg), [latency](milestone-16-results/latency.svg), [backlog](milestone-16-results/queue-backlog.svg), and [pooling](milestone-16-results/pooling.svg).
- [Retry timing](milestone-16-results/retry-timing.svg), [first-retry jitter](milestone-16-results/first-retry-jitter.svg), [window P95](milestone-16-results/live-window-p95.svg), [confusion matrices](milestone-16-results/confusion-matrices.svg), [detector metrics](milestone-16-results/detector-quality.svg), and [detection delays](milestone-16-results/detection-delay.svg).
- [Live Overview](milestone-16-results/live-overview.png), [live Events](milestone-16-results/live-events.png), [live Metrics](milestone-16-results/live-metrics.png), [alert evidence](milestone-16-results/live-alert-evidence.png), [actual outage](milestone-16-results/actual-outage-stale.png), [idle warning](milestone-16-results/auth-idle-warning.png), and [absolute warning](milestone-16-results/auth-absolute-warning.png).

The added files are the collector and resource sampler, the reliability and browser runners, the pooled replay benchmark, the analysis script, and the results directory. The prior live browser script gained an optional capture directory. Application logic, database schema, model, retry policy, identity rules and dashboard design are outside this milestone's diff.

## Controlled-auth and resource capture commands

In an isolated PowerShell terminal from the repository root:

~~~powershell
$env:EVENTGUARD_VERIFY_CLOCK = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-m16-auth-clock.txt'
@"
from os import environ
from pathlib import Path
import uvicorn
from backend.app import auth

clock = Path(environ["EVENTGUARD_VERIFY_CLOCK"])
real_now = auth.session_now
def controlled_now():
    try:
        return int(clock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return real_now()
auth.session_now = controlled_now
uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8038, access_log=False)
"@ | .\.venv\Scripts\python.exe -
~~~

In another terminal from the frontend directory:

~~~powershell
@"
import { createServer } from "vite";
const target = "http://127.0.0.1:8038";
const auth = { target, changeOrigin: false };
const data = { ...auth, rewrite: path => path.replace(/^\/api/, "") };
const server = await createServer({ configFile: false, server: { host: "127.0.0.1", port: 5178, strictPort: true,
  proxy: { "/api/auth": auth, "/api/events": data, "/api/metrics": data, "/api/alerts": data, "/api/dashboard": data } } });
await server.listen();
server.printUrls();
"@ | node --input-type=module -
~~~

From the repository root:

~~~powershell
$env:EVENTGUARD_VERIFY_CLOCK = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-m16-auth-clock.txt'
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
$env:EVENTGUARD_DASHBOARD_URL = 'http://127.0.0.1:5178/'
node scripts/verify_milestone_16_browser.mjs
~~~

For an actual outage, run the same browser script with --outage on the normal 5173 preview without the clock variables. After it prints READY, stop the regular EventGuard FastAPI process. Restart it after STALE appears. Leave the worker and receiver running. For the backlog/retry comparison, run the collector with --mixed-load and a fresh --output path. To sample process resources during a workload, pass the real worker process ID to scripts/sample_milestone_16_resources.ps1 using -WorkerProcessId and choose a fresh -Output file.

## Final verification

- Backend Pytest passed 145 tests with zero failures or skips in 157.18 seconds. The one warning is the existing Starlette TestClient deprecation message. The frontend passed 10 tests with zero failures or skips. Vite built in 373 ms. Both database schemas were verified at 0007_manual_retry head with no upgrade operations pending.
- Chrome passed all ten live end-to-end scenario groups with 11 additional synthetic payments. It verified automatic HTTP 503→200 recovery, six automatic plus two manual attempts, a 429 hold, successful browser-triggered manual retry, exact stored evidence, and responsive layouts. The browser repeat observed six slow HTTP 200 attempts at 2160 ms P95 with zero errors and an active alert. This separate smoke cohort was excluded from the frozen evaluation.
- The final Overview snapshot matched PostgreSQL and the authenticated API exactly. It showed 740 accepted, 656 delivered, 84 failed and 50 active alerts. The current process passed the actual FastAPI restart check. The receiver was reset to normal. Scoped reliability rows and isolated test telemetry were removed.
- [Backend tests](milestone-16-results/pytest.txt), [frontend tests](milestone-16-results/frontend-tests.txt), [production build](milestone-16-results/build.txt), [full browser run](milestone-16-results/browser-e2e.txt), [auth clock](milestone-16-results/browser-auth.json), [actual outage](milestone-16-results/browser-outage.json), [Overview parity](milestone-16-results/overview-parity.json), and [live countdown](milestone-16-results/e2e-media/05-live-retry-countdown.png).
