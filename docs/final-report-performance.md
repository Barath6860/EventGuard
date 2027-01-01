# EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

See the [Phase 2 final report](phase-2-final-report.md) and [study guide](phase-2-study-guide.md) for Milestones 20–24. The earlier measurements below document intermediate versions. Later dashboard and polling changes are covered in the final report.

## Why we chose four fixed workers

We chose four fixed workers for local runs because they finished both batches sooner. All four can take work as soon as a burst arrives. Automatic mode starts with one and adds workers as the queue grows. It also limits how fast each worker starts deliveries. The tests did not separate the cost of these two effects.

### 1. Time to finish all webhooks

| Webhooks | Four fixed | Automatic (1–4) | Time saved with fixed | Reduction |
|---:|---:|---:|---:|---:|
| 1,000 | 15.29 s | 18.01 s | 2.72 s | 15.1% |
| 5,000 | 75.35 s | 76.48 s | 1.13 s | 1.5% |

Reduction is the time saved divided by the automatic time. The gap was small at 5,000. More runs are needed to tell how consistent that difference is.

### 2. Average time a webhook waited before a worker picked it up

| Webhooks | Four fixed | Automatic (1–4) | Average time saved |
|---:|---:|---:|---:|
| 1,000 | 4.35 s | 6.12 s | 1.78 s |
| 5,000 | 21.38 s | 22.81 s | 1.43 s |

Differences use unrounded measurements. Every webhook in these runs had one matching order. No missing or duplicate orders were observed.

### Trade-off and evidence

Four workers stay running even when the queue is empty. They can use up to eight database connections. Automatic mode returned to one worker after the 1,000-event test. It remains optional for quiet periods or machines with less memory. Fixed mode does not automatically reduce workers when CPU or memory use rises. We did not measure memory savings. Six and eight workers finished 1,000 faster, but we chose four to limit the number of running processes.

These are earlier single local runs with eight senders on shared Linux hardware. Some tests overlapped. The app received signed test events and delivered them to a local receiver. The timer starts at submission and ends when all deliveries are observed. No hosted capacity claims follow from these tests.

- [Milestone 20.1 measurements](milestone-20.1-results.json) cover both automatic runs and the 1,000 fixed run.
- [Milestone 20 measurements](milestone-20-results.json) provide the 5,000 fixed run. A separate 1,000 fixed run took 15.00 s.
- [Test setup](milestone-20.md) and [automatic worker controls](milestone-20.1.md).

## How the dashboard receives live updates

**Server-Sent Events (SSE)** let FastAPI send updates to a browser over one open HTTP response. Think of a live cricket score. The score changes on screen without the viewer pressing Refresh.

### Opening the connection

When a signed-in operator opens the overview, React uses the browser’s built-in EventSource. This simplified example opens the stream with an HTTP GET request.

```javascript
const connection = new EventSource("/api/dashboard/stream?view=overview");
```

FastAPI checks the operator’s access and login session. It replies with `Content-Type: text/event-stream` and keeps the response open. The first message contains the current dashboard data. Later messages use the same response. Buttons such as Retry still send separate POST requests.

### Following a ₹500 payment

A customer pays ₹500. The payment gateway sends a signed webhook to EventGuard. FastAPI verifies it and saves it in PostgreSQL. If the next check sees the payment waiting, the browser shows **Pending**.

![The browser opens a stream. FastAPI reads the pending payment. After the worker records delivery, FastAPI sends the new status over the same stream.](sse-payment.svg)

The worker sends the webhook to the order service. After the service confirms receipt, the worker records **Delivered**. FastAPI reads the change and React updates the screen. A fast delivery can finish between checks, so the dashboard may skip a brief Pending state.

**Webhooks carry payment information between servers. SSE carries status updates from EventGuard to the operator’s browser.** Closing the dashboard leaves delivery and retries running.

## Update timing and shared connections

FastAPI checks the current data while viewers are connected. The browser keeps its GET response open instead of asking for the same data repeatedly.

| Dashboard view | Approximate check interval |
|---|---:|
| Overview | 1 second |
| Events list | 1 second |
| Individual event details | 0.5 seconds |
| Active Testing Lab run | 0.5 seconds |
| Metrics and alerts | 1 second |

These intervals describe server checks. A change triggers an update. Since Milestone 22, during quiet periods FastAPI sends a small keepalive message roughly every 10 seconds so the browser can tell the stream is alive.

### What happens with 1,000 viewers?

Imagine 1,000 browsers showing the same overview under one authorised account with identical filters. Each browser opens its own SSE connection. One FastAPI process reads the overview about once a second and shares the result across all 1,000 connections. Each read cycle can involve several SQL queries. Different accounts, views or filters use separate feeds.

| Local connections | Updates received | Shared feeds | Time until last viewer updated |
|---:|---:|---:|---:|
| 100 | 100 | 1 | 0.838 s |
| 500 | 500 | 1 | 1.067 s |
| 1,000 | 1,000 | 1 | 0.861 s |

The [local tests](milestone-21-results.json) timed one simulated database change per group, starting after the change was saved. All feeds closed after the viewers disconnected. These short tests used a single operator session. Performance with 1,000 separate accounts or 15,000 viewers remains unverified.

### What happens if the connection breaks?

- **Connection lost.** The browser switches to regular GET requests and retries SSE automatically. It waits longer between unsuccessful attempts.
- **Connection restored.** The browser receives a current snapshot, stops backup polling and returns to Live mode.
- **Session expired.** The server closes the stream. Live updates cannot extend an inactive login.
- **Tab hidden or closed.** The browser disconnects. A hidden tab reconnects when visible again. The server stops a shared feed when its last viewer leaves.

In a separate Chromium test, a signed local webhook changed from Pending to Delivered without a reload. Blocking SSE triggered backup polling. Restoring SSE brought back Live mode. The Testing Lab recorded one order and one receipt.

## Milestone 22 — Protecting the local system during traffic bursts

We kept four fixed workers and gave webhook requests, dashboard reads and live connections separate limits. With 16 webhook requests held open, the 17th received a temporary 503. Health checks still worked. Retrying the same event after capacity returned produced one stored event. The sender must retry a rejected request.

During a controlled shutdown, a slow webhook finished in one attempt and created one order. The dashboard showed all four workers leaving. Through local Nginx, all 100, 500 and 1,000 connections in separate trials received a shared update. The largest trial took 1.12 seconds to reach the last viewer. This used one login and one view. The host file limit was lower than the requested Nginx setting. Docker and 15,000 viewers remain untested. See [the test conditions and results](milestone-22.md).

## Follow-up decision — Serve the local dashboard directly

We removed the separate local Nginx container to simplify startup and reduce dashboard overhead. Earlier local medians across three 1,000-request runs were 118.62 accepted webhooks per second through Nginx and 96.85 directly. The direct path had the fastest individual run. At 1,000 shared dashboard connections the web processes used 153.19 MiB through Nginx and 116.52 MiB directly. These measurements exclude the database, workers and browser. They do not establish a speed gain from removing the proxy. The cloud configuration remains separate. See [checks on the combined application](direct-local-web.md).

## Milestone 23 — Local capacity tests

| Webhooks planned | Dashboard connections | Delivery time | Last dashboard update | Outcome |
|---:|---:|---:|---:|---|
| 100 | 100 | 8.435 s | 8.987 s | All matched |
| 1,000 | 1,000 | 84.417 s | 85.161 s | All matched |
| 15,000 | 1 | 1172.877 s | 1173.303 s | All matched |
| 1 | 15,000 | 2.376 s | 28.265 s | All received the update, with delay |
| 15,000 | 15,000 | Incomplete | Incomplete | Failed during submission |

With one viewer, all 15,000 signed requests were accepted in 308.953 seconds. 95% received an acknowledgement within 402 ms. Delivery averaged 12.79 events per second. There were 15,000 attempts, 15,000 matching orders and 15,000 matching receipts. No missing events or duplicate orders were observed in this run.

The 15,000 connections took 166.13 seconds to open in the one-payment run and 203.73 seconds in the combined test. The table excludes this setup time.

**Decision.** Keep the four fixed workers for now. The combined run stopped on two HTTP read errors. All 267 stored events matched 267 orders and receipts. There is no evidence yet that changing the worker count would fix this failure. Test the sender and server on separate machines before claiming a capacity limit. These were overlapping local runs with up to eight simultaneous submissions and one shared dashboard login. See [test method and limits](milestone-23.md).

## Milestone 23 follow-up — Combined retest and delivery time

| 1,000 signed events, one viewer | Original | Updated |
|---|---:|---:|
| First pair, original first | 49.799 s | 29.726 s |
| Second pair, updated first | 55.784 s | 35.785 s |
| Mean time to delivery | 52.792 s | 32.756 s |

These sequential runs took **38% less time on average** with the changes. Both versions used the same timing probes, four workers, a fresh database for each test and up to eight senders. All four runs had 1,000 matching orders and receipts. The estimate covers the full set of changes. Two pairs on a shared host are too few to promise a fixed speedup. In an earlier preliminary pair, the original took 55.953 seconds and the updated version took 73.514 seconds while the larger connection test was starting. That pair is excluded from the sequential average because the workloads differed.

After grouping stream updates, reducing worker queries and increasing the local HTTP idle limit from 5 to 20 seconds, 15,000 webhooks with 15,000 shared overview connections completed in 901.562 seconds. Every payment matched one order and one receipt. All streams saw the final result by 910.356 seconds. However, 488 connections experienced a gap over 20 seconds. Browser fallback traffic remains untested. The cause of the earlier socket errors is still uncertain. [Investigation, trade-offs and tests](milestone-23-tuning.md).

## Milestone 23 validation — Repeat and failure recovery

The second tuned run delivered 15,000 of 15,000 with 15,000 shared streams in 908.146 seconds. All received the final count but 258 had a gap over 20 seconds. One Chromium tab recovered twice without reloading. A forced worker exit left one abandoned attempt and 100 matching orders for 100 unique events. Separate fallback tests exposed the remaining limit.

| Scenario | Complete overview reads | HTTP 503 responses out of 1,290 | Webhooks delivered |
|---|---:|---:|---:|
| All clients start together | 21/258 (8.1%) | 1,037 | 100/100 |
| Starts spread over 30 seconds | 228/258 (88.4%) | 114 | 100/100 |

The 95th percentile webhook acknowledgement time was 3,404 ms during the simultaneous test and 990 ms in the spread test. Five seconds after each trial a single overview succeeded. These were separate synthetic HTTP tests with one login. They measured status codes for one refresh per client. They did not run React's full retry loop. The high-volume read limit helps explain why a surge can get busy responses while delivery continues. Spreading requests helped in this comparison, but 30 overviews still failed. Host load can affect the numbers.

**Suggested next test.** Compare a single shared overview response with the five separate requests, keeping access checks and overload limits in place. Then repeat with realistic reconnect timing. This change has not been implemented.

[Validation, remaining model test failure and commands](milestone-23-validation.md).

## Milestone 23 — Randomized polling and exponential backoff

The earlier failure involved 258 dashboards requesting five separate pieces of data at once. We kept those five requests and the server's safety limits. Each dashboard with live data now picks a random wait of up to 30 seconds when the stream breaks. A live update cancels that wait. After a failed backup read the dashboard waits 5–10 seconds, then 10–20, then 15–30. Successful reads bring it back to 4–6 seconds.

### Local comparison

Each run had one account, 258 simulated interrupted overviews and 100 signed test payments. The control with fixed retries models a five-second wait after each failed round. Both retry policies allowed six attempts for this test. Results count the first complete refresh per dashboard. The time includes scheduled waits. Every HTTP 503 was counted, including those followed by a successful retry.

| Timing | First try | Complete by end | Busy responses / total reads | Time |
|---|---:|---:|---:|---:|
| Immediate, one attempt | 18/258 | 18/258 | 989 / 1,290 | 5.39 s |
| Fixed retries | 26/258 | 210/258 | 3,357 / 4,910 | 46.69 s |
| Random waits and backoff, run 1 | 236/258 | 258/258 | 74 / 1,410 | 41.26 s |
| Random waits and backoff, run 2 | 220/258 | 258/258 | 156 / 1,495 | 38.31 s |

The fixed control left 48 dashboards without a complete refresh. All dashboards recovered within three attempts in both randomized tests. The change reduced busy responses by 95–98% compared with the fixed retry simulation. It does not remove every busy response. The waiting periods differ and the six-attempt test limit does not force both policies to finish in the same time. All four tests recorded 100 deliveries, 100 orders, 100 receipts and zero abandoned attempts per run.

The original ML version mismatch came from a tiny difference in a floating-point number. Only the historical model's ID calculation now tolerates that rounding. The test still checks the original ID. All 262 Python tests passed with two dependency warnings. All 29 frontend tests passed and the build succeeded.

In Chromium, two forced errors produced waits of 5.26 and 10.47 seconds. After a successful read the next wait was 4.23 seconds. The separate live recovery scenario returned to Live twice in one page load without page errors. A worker crash after the first order was stored produced 101 delivery attempts with 100 matched orders and receipts.

### One minute without a live stream — incomplete

When successful dashboards kept asking for data, 222 of 258 refreshed at least once. **36 never got a complete refresh** and only 63 succeeded on their last attempt. The server returned 3,223 busy responses across 7,045 reads. All 100 payments were delivered with 100 orders and receipts. A single follow-up overview succeeded. The test failed its all-users assertion.

**Decision.** Keep the two timing changes for short disruptions. Sustained overload remains open. Once a refresh succeeds, the dashboard returns to five requests every 4–6 seconds. Jitter spreads requests over time but does little to reduce that ongoing volume. Next, test one shared overview response per authorized view, with the same access checks. No such endpoint was added. These local tests do not establish production capacity or retest 15,000 live users.

[Implementation, reproduction steps and limits](milestone-23-polling.md)

## Milestone 23 — API aggregation for backup polling

The signed-in dashboard now uses one overview request for the summary, recent events, active alerts, metric windows and circuits. Overlapping requests for the same account and destination share ongoing work. Nothing is saved for later refreshes. The private route uses the same data selection as SSE and keeps the existing access and admission checks.

For one refresh per dashboard, 258 users now send 258 requests instead of 1,290, a reduction of 80%. This is a count per round. Over a minute, healthy users refresh more often than users waiting after an error.

### Continuous polling for one minute

We used one account and one destination with 258 simulated dashboards and 100 signed local payments. Each dashboard kept polling after successful reads. The previous five-request result is from the earlier [polling test](milestone-23-polling.md). A successful last refresh alone does not rule out errors earlier in the minute.

| Scenario | Refreshed at least once | Last refresh successful | HTTP 503 / reads | Payment acknowledgement p95 |
|---|---:|---:|---:|---:|
| Five requests | 222/258 | 63/258 | 3,223 / 7,045 | 623.32 ms |
| Aggregated, run 1 | 258/258 | 258/258 | 20 / 2,415 | 532.34 ms |
| Aggregated, run 2 | 258/258 | 258/258 | 0 / 2,436 | 293.81 ms |

Both local tests passed the first and final refresh checks for every dashboard. The first run had 2,395 successful requests and 20 busy responses. All 2,436 requests succeeded in the repeat. All 100 webhooks were delivered with 100 orders and receipts in each run. A separate browser test confirmed two fallback reads with no extra calls to the five older routes.

Keep aggregation. The previous failure did not recur in these two runs. Temporary busy responses remain possible. These results cover a shared account and destination on one local host. They do not establish capacity for independent accounts or 15,000 viewers. [Test setup and implementation](milestone-23-aggregation.md).

## Milestone 23 — Limits at 15,000

**Decision.** The application cannot support 15,000 independent live dashboards in its current form. The local application has one operator account. The stress tests used unique destination filters to prevent sharing. They did not authenticate 15,000 accounts.

| Local test | Observed result |
|---|---|
| 15,000 payments and one viewer | All delivered with matching orders and receipts in 765.882 s |
| 15,000 shared live connections plus 15,000 payments | First run timed out during connection setup under competing load. In an isolated repeat all payments matched in 832.323 s and all viewers saw the final count. 4,650 had gaps over 20 s |
| 15,000 distinct live views | 64 streams returned data. The remaining 14,936 closed without a snapshot |
| 15,000 separate overview requests queued together | 191 succeeded and 14,809 returned HTTP 503 |
| One minute of polling with distinct filters | 747 refreshed at least once. 221 had a successful final refresh |
| One minute of polling with the same filter | 2,712 refreshed at least once. 230 had a successful final refresh |
| One minute of distinct polling during the 15,000-payment batch | 948 refreshed at least once. 88 had a successful final refresh |

The signed webhook tests used eight requests in flight. The shared streaming clients stayed connected for gaps up to 30 seconds, while a real browser switches to fallback after 20 seconds. The polling driver allowed 512 simultaneous sockets. Capacity is constrained by 64 distinct live feeds and 32 simultaneous ordinary reads per process. Avoid increasing these limits blindly. Measure database headroom and the cost of separate feeds first. The current improvements passed the earlier 258-viewer test but cannot guarantee fast updates for every user at this scale.

[Setup, test limits and detailed results](milestone-23-scale.md)

In the distinct-filter outage run, the delivery audit matched all 15,000 expected event keys, orders and receipts in 607 seconds. The dashboard outage lasted only the first minute. Payment delivery passed, and the overall scenario failed on dashboard refreshes.

## Milestone 23 — Dashboard and webhook retest

Four fixed workers delivered 15,000 signed events in 467.926 seconds with one viewer and 510.069 seconds with 15,000 live viewers. The latter previously took 832.323 seconds. All viewers received the final count. Gaps over 20 seconds fell from 4,650 to zero. The separate one-minute fallback test during intake improved from 88 to 15,000 successful final refreshes. All payments matched their orders and receipts in 514.33 seconds. The tests passed, but 95% of fallback requests took up to 19.772 seconds during intake. This remains slow. The tests used one local operator and synthetic data. Production readiness remains unverified. See the [full retest](milestone-23-retest.md).

## Milestone 24 — Failure injection and recovery

[Benchmarks, screenshots and audit data](../BENCHMARKS.md) record both passes and failures. A mixed receiver returned 499 HTTP 500 errors and caused 164 timeouts across 1,659 attempts. Of 1,000 payments, 996 reached the receiver and four remained in FAILED after six attempts. No retry ran early. Five separate 50-request races each produced one order after resubmitting busy requests. Database recovery matched 101 orders and the circuit breaker recovered after three errors and a successful probe.

Locust reached 500 virtual users in the isolated gradual run. After a forced worker exit and ten-second restart delay all 1,331 payments matched orders and receipts. Average intake was 14.79 requests per second and client P95 was 196.86 ms. The faster repeat rejected 3,579 of 5,109 requests with 503. All matched after sender retries. The first endurance run had seven failed and three unfinished calls. A 30-minute fresh-connection test with a drain period matched all 8,970 at 4.99 requests per second. The data supports bounded recovery on local synthetic workloads. Higher rates require sender retry handling and capacity testing. Keep the measured limits alongside any performance claim.
