# EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

## 01 / Phase 2 findings

**Barath Raj S P • Computer Science and Engineering • Rajalakshmi Engineering College, Chennai • 1 January 2027**

Phase 2 covers Milestones 20–24. The starting system already accepted signed payment notifications, saved them in PostgreSQL, retried delivery and monitored unusual behaviour. We wanted faster delivery, a dashboard that updates on its own and evidence that orders survive failures.

### What the tests established

| Question | Evidence | Conclusion |
|---|---|---|
| Can the queue recover? | 1,331 orders matched after a forced crash at 500 virtual users. | Yes, in the gradual local test. |
| Can the dashboard keep up? | 15,000 streams saw the final total. No gap exceeded 20 seconds. | Yes for the shared test view. Slow fallback still matters. |
| Can it accept heavy bursts? | At 101.74 calls/s, 3,579 of 5,109 submissions received 503. | No. The sender had to retry those keys. |
| What if the receiver fails? | 996 of 1,000 delivered. Four stopped after six attempts. | All accounted for. Four still needed review. |

**Decision.** Keep four fixed local workers, PostgreSQL as the durable queue and one-way dashboard updates. Preserve the overload limits while measuring what holds each request slot. Production capacity remains unverified.

### Reading order

Pages 2–3 follow one payment and explain the architecture choices. Pages 4–6 cover workers, live updates and safeguards. Pages 7–9 trace the failures and retests. Pages 10–12 cover fault injection, measured limits and the evidence behind the conclusions.

The results come from recorded local runs through commit 45ee24b. They cover synthetic payments and simulated viewers. This report consolidates existing measurements. No live payment or cloud traffic was generated for this edition.

## 02 / Follow a ₹500 payment

**The problem.** A payment provider may successfully collect money while the shop is offline. EventGuard records the payment message and keeps trying to deliver it safely. The shop still owns the order and the customer’s payment status.

### From checkout to confirmation

1. A shopper starts checkout. In this example the shop’s order service prepares the order and the payment provider handles payment. These are illustrative external systems.
2. On success, the provider sends a signed HTTP POST to the EventGuard intake API. The message includes a source, event key, event type and payment details. A webhook is the event-triggered notification. POST is how it travels.
3. FastAPI checks the signature and timestamp. It stores the event as PENDING and commits before replying 202. If the sender loses that reply, it can sign a new request using the same event key.
4. A worker claims the row, records IN_PROGRESS and sends another HTTP POST to the order service. It uses a stable Idempotency-Key derived from the source and event key.
5. The receiver saves the order, processing receipt and confirmation together. It can replay that confirmation for the same message. The worker validates the reply and records DELIVERED.
6. The order service can answer the shopper’s GET for order status or push a change through its own live connection. Its webhook response goes back to the worker. The shopper does not automatically receive that response.

### Two separate audiences

| Path | Who receives it | What it means |
|---|---|---|
| Payment webhook | EventGuard, then order service | A business event needs processing. |
| Dashboard SSE | Signed-in operator’s browser | The delivery status has changed. |
| Order status | Shopper’s app | The shop reports the current order state. |

**Important distinction.** A failed webhook means the message has not been confirmed. The customer may already have paid. Check the order and receipt before taking further action. The local simulator stands in for the provider and the local receiver stands in for the shop.

## 03 / Architecture decisions

**Why build it this way?** The learning goal was to understand backend reliability under real faults. The design makes each payment, retry, worker claim and result inspectable in the database.

| Decision | Reason | Trade-off or alternative |
|---|---|---|
| Keep PostgreSQL | One committed event row holds the payload, status and next due time. | The database carries queue traffic as well as reporting queries. |
| Defer Redis and Celery | Existing workers already handle claims, retry schedules and expired work. No measured comparison proved an upgrade. | A broker could support other workloads, but needs another service and a reliable handoff from the database. |
| Keep four workers | Both fixed-worker batches finished sooner. | Idle workers stay resident. Automatic mode remains optional. |
| Use SSE | Operators mainly receive updates. POST still handles buttons. | A WebSocket would support two-way live traffic. SSE still needs a connection per viewer. |
| Remove local Nginx | One web service simplifies local startup and used less memory in the comparison. | Web restarts interrupt the page server too. The proxy had better median intake in the earlier test. |
| Keep ML advisory | Isolation Forest highlights unusual combinations, including slow successful responses. | Humans investigate causes. Explicit rules control retries, leases and circuit state. |

### Alternatives discussed

A Redis and Celery design could save the event and a pending publication record in one transaction. A relay would publish the task to Redis, and Celery workers would deliver it. That design would still need deduplication and recovery if publishing or acknowledgement failed. We did not implement or benchmark it.

An AI agent could later summarize incidents for an operator. It has no authority to retry payments or change orders. Priority queues were also discussed. The promotional-message backlog was an illustration of queue ordering. EventGuard’s tested workload was signed payment events.

**Scope.** The local application uses FastAPI, PostgreSQL, SQLAlchemy, HTTPX, Python workers and React. The hosted recruiter demonstration has separate restrictions. No hosting plan, deployment or billing change followed from these tests.

## 04 / Worker performance and scaling

**Milestones 20 and 20.1.** One worker previously checked for work on a timer. With multiple workers, each claims the next eligible row under database locks. A busy row can be skipped. A 30-second lease and ownership token protect the claim. The network call happens outside the claim transaction.

### What changed in the queue

A committed insert sends a PostgreSQL notification. LISTEN wakes idle workers. The row stays safe if the notification is missed. An idle worker checks again within about a second and retries a broken listener after five seconds. Mean pickup time in a five-event spaced test fell from 447.37 ms to 4.60 ms.

Previously the available indexes did not cover the whole due-order lookup. The new partial index includes scheduled rows ordered by destination, next attempt, creation time and ID. PostgreSQL chose it with 5,000 due rows. No isolated speedup was measured. Each local worker reuses a query connection, a listening connection and an HTTP client.

| Batch | Original one worker | Four fixed | Automatic 1–4 | Fixed vs automatic |
|---|---:|---:|---:|---:|
| 1,000 | 54.47 s | 15.29 s | 18.01 s | 15.1% less time |
| 5,000 | 289.31 s | 75.35 s | 76.48 s | 1.5% less time |

| Mean wait before pickup | Four fixed | Automatic 1–4 |
|---|---:|---:|
| 1,000 events | 4.35 s | 6.12 s |
| 5,000 events | 21.38 s | 22.81 s |

The earlier 1,000-event fixed run took 15.00 s. An updated single worker took 55.66 s. Six and eight workers were faster on the smaller batch, but four limited the process count and used at most eight worker database connections. The 1.5% gap needs repeats. Startup and automatic pacing were not measured separately.

**Final choice.** Fixed mode allows 1–8 locally and defaults to four. This is a configured guardrail. It does not grow with incoming requests. Four workers sharing 15,000 events average 3,750 each. Faster workers can take more. Cloud mode keeps one worker and timed checks.

## 05 / Live dashboard workflow

**Milestone 21.** The Testing Lab sometimes appeared stuck on Pending until a reload. We wanted an operator to see delivery without pressing Refresh.

1. React opens EventSource with GET /api/dashboard/stream?view=overview. FastAPI checks local access and the session, then keeps a text/event-stream response open.
2. A producer reads the database and sends the current overview. If it sees a new payment waiting, the screen shows Pending. A worker then confirms delivery and updates PostgreSQL.
3. When the producer detects the change, it sends another message on the same connection. React shows Delivered. A fast payment can finish between checks, so Pending may never appear.
4. The server sends a small ping during quiet periods. The browser can reconnect or fall back to GET requests if messages stop. Closing the dashboard leaves delivery running.

| View | Approximate server check interval |
|---|---:|
| Overview, events list, alerts and metrics | 1 second |
| One event or active Testing Lab run | 0.5 seconds |
| Quiet stream heartbeat after the retest | About 5 seconds |

### One thousand people watching the same score

Each viewer opens a separate stream. One process can prepare the same operator’s overview once per cycle and share it. That cycle can use several SQL queries. It still takes work to send 1,000 messages. In early tests, 100, 500 and 1,000 shared viewers saw a change in 0.838, 1.067 and 0.861 seconds respectively.

### When a stream breaks

The browser allows four seconds for first data and 20 seconds between messages. It tries to reconnect and uses backup polling. Once a fresh snapshot arrives, polling stops. A hidden tab disconnects and reconnects when visible. Expired sessions close the stream. The last departing listener stops the producer.

**What SSE changes.** It avoids repeated browser requests while connected. FastAPI still checks PostgreSQL. Dashboard updates and webhook delivery are separate jobs. Adding SSE alone cannot guarantee throughput for either one.

## 06 / Safeguards and local hosting

**Milestone 22 and follow-up.** We separated busy operations so a dashboard burst would not consume every webhook slot. The following limits describe the local application after the later overview changes.

| Control | Behaviour and reason |
|---|---|
| Intake | 16 simultaneous webhook requests per process. A busy request receives 503 and Retry-After of two seconds. The sender must retry the same identity. |
| Other reads | 32 concurrent ordinary reads. The shared overview later gained 768 separate slots. Health and login stay outside these limits. |
| Live streams | 16,000 slots per process. A setting is not a guarantee of timely updates. |
| Request protection | Above 1 MiB returns 413. Reading the upload is limited to ten seconds, then 408. |
| Worker health | Check-in roughly every five seconds. After 20 seconds without one the dashboard stops counting the worker as active. Investigate before restarting. |
| Normal shutdown | Finish current work. The supervisor gives child processes up to 15 seconds together. A sudden crash uses lease recovery. |

Numerical libraries were restricted to one thread per worker to limit unnecessary CPU use. This imposes no hard memory ceiling. During a normal shutdown test, a slow delivery finished once before exit.

### Why the local proxy was removed

Nginx used to accept browser connections, serve React files and forward API requests to FastAPI. Its connection settings and streaming behaviour were tuned before the local design changed. It never picked up payment jobs.

| Earlier local comparison | With Nginx | Direct |
|---|---:|---:|
| Median intake, three 1,000-request runs | 118.62/s | 96.85/s |
| Web process memory, 1,000 shared streams | 153.19 MiB | 116.52 MiB |

We chose the simpler local entry point. The median favoured Nginx for intake. The memory test excluded workers, database and browser. Direct local serving later passed 1,000 shared updates in 1.197 seconds. FastAPI now serves the React build and API together. The earlier comparison cannot establish a speedup for this combined build.

## 07 / When dashboards reconnect together

**Milestone 23.** In one 15,000-viewer test, 258 connections went quiet for over 20 seconds. A browser in that situation can switch to polling. We reproduced the risk in a separate simulation. We did not observe 258 real browsers disconnecting together.

### The thundering herd

Each dashboard needed summary, recent events, alerts, metric windows and circuit status. With 258 dashboards asking for five sections together, a single refresh meant 1,290 requests. The rush filled available read slots.

| One refresh, 100 payments | Complete dashboards | Busy replies | Payment P95 |
|---|---:|---:|---:|
| Start together | 21/258 • 8.1% | 1,037 | 3,404 ms |
| Spread across 30 seconds | 228/258 • 88.4% | 114 | 990 ms |

All 100 payments were delivered in both trials. A stalled screen and an undelivered payment require different checks.

### Three changes and why we needed all three

1. **Jitter.** A dashboard that loses a working stream waits a random 0–30 seconds before the first backup read. Reconnection can cancel the wait. Viewers no longer all ask together.
2. **Exponential backoff.** Failed backup reads wait 5–10, then 10–20, then 15–30 seconds. Success restores a 4–6 second cycle. With fixed retries 210/258 recovered. With randomized retries both runs reached 258/258, with 74 and 156 busy replies versus 3,357.
3. **API aggregation.** Successful viewers kept polling. Over one minute 36 never completed a refresh and only 63 succeeded on their last read. One private overview GET now returns all five sections. A complete round falls from 1,290 calls to 258, an 80% reduction.

| Continuous backup polling | At least one refresh | Final refresh | Busy / total |
|---|---:|---:|---:|
| Five calls per round | 222/258 | 63/258 | 3,223 / 7,045 |
| Aggregated, first run | 258/258 | 258/258 | 20 / 2,415 |
| Aggregated, repeat | 258/258 | 258/258 | 0 / 2,436 |

## 08 / How the 15,000-viewer failure changed the design

**First failure.** Two HTTP read errors stopped the combined run after 267 stored payments. All 267 matched. A second attempt stopped at 2,460 stored and 2,404 delivered. The 56 unfinished rows remained in storage. That run did not follow them through recovery.

### Changes made in stages

The web server had been waking every viewer at once. We grouped updates, initially 128 at a time, and yielded for two milliseconds between groups. Slow listeners keep only the latest snapshot. Local HTTP idle time rose from five to 20 seconds. A socket closing during reuse was a possible explanation for errors. We had no trace proving it.

Workers began scanning for expired leases roughly once a second when available. They fetch the matching event and attempt together. A healthy circuit uses the database statement time for the due check. Locks, token checks and completion deadlines remain. Two paired 1,000-payment comparisons averaged 52.792 seconds before and 32.756 after. An overlapping preliminary pair was slower after changes and was excluded from that sequential comparison.

| Shared 15,000 payments and viewers | Delivery time | Gaps over 20 seconds |
|---|---:|---:|
| First tuned completion | 901.562 s | 488 |
| Validation | 908.146 s | 258 |
| Later isolated run | 832.323 s | 4,650 |
| Final local retest | 510.069 s | 0 |

### Why different filters failed

The old design created a repeating producer for each distinct query and capped it at 64. Only 64 of 15,000 filtered streams received initial data. The test driver also had a 512-socket ceiling. We changed the driver to open up to 100 at a time and hold all successful streams together. Burst and polling tests still use 512 sockets.

The updated overview groups the last hour of metric windows by actual destination and shares the four common sections. A one-second cache is scoped to the operator and process. Each filtered result returns up to 60 rows. Unknown filters get empty windows. Above 3,840 rows in the hour, the overview explicitly fails rather than returning incomplete data.

**Protection retained.** Each cookie and expiry is verified even when requests share a pending settings read. The final feed sends groups of 48. Other views keep their own keys. A 64-feed limit remains for distinct producer keys.

## 09 / What passed at 15,000

**Test conditions.** Four fixed workers, eight concurrent signed submissions, fresh local PostgreSQL databases and one authenticated operator. The different filters represented synthetic destinations without populated history. A batch of 15,000 is different from 15,000 requests arriving at once.

| 15,000 payments | Previous time | Retest | P95 intake reply |
|---|---:|---:|---:|
| One live viewer | 765.882 s | 467.926 s | 214.16 ms |
| 15,000 shared live viewers | 832.323 s | 510.069 s | 499.56 ms |
| 15,000 filters polling for first minute | 607.00 s | 514.33 s | 262.95 ms |

Each retest matched 15,000 payments to 15,000 orders and receipts. One viewer averaged 32.06 deliveries/s. The shared-view run averaged 29.41 deliveries/s. Its elapsed time fell by 38.7% in this comparison. Host load varied, so this is an observation rather than a guaranteed code-only gain.

The shared streams took 44.439 seconds to open before submissions began. The slowest initial snapshot took 3.887 seconds. The longest message gap including pings was 13.178 seconds. All viewers received the final count within 519.525 seconds of the first submission. A ping shows a connection is alive. It cannot prove that the data is fresh.

### Dashboard reliability and delay

| Scenario | Earlier final successes | Retest successes | Retest P95 |
|---|---:|---:|---:|
| Distinct live filters | 64 | 15,000 | 1.483 s |
| Burst of overview requests | 191 | 15,000 | 17.787 s |
| One-minute fallback, distinct | 221 | 15,000 | 16.722 s |
| One-minute fallback, shared | 230 | 15,000 | 13.551 s |
| Fallback during intake | 88 | 15,000 | 19.772 s |

**Still slow.** During intake, 11,998 of 45,897 fallback requests finished after the one-minute scheduling window. Pending reads drained by 78.967 seconds. Polling did not continue through the whole batch. Of 15,000 burst requests, 12,843 took over four seconds. A successful last read is only one measure of user experience.

## 10 / Faults, duplicate messages and recovery

**Milestone 24.** A local receiver on port 9000 wrapped real order writes. Every shuffled block of 100 attempts included 30 HTTP 500 errors, ten five-second waits and 60 normal paths. The last block was partial. We enabled the existing HTTP 500 retry switch for the experiment.

| Receiver outcome | Observed count |
|---|---:|
| Original events | 1,000 |
| Total attempts | 1,659 |
| HTTP 500 responses | 499 |
| Actual timeouts | 164 |
| Delivered with matching order and receipt | 996 |
| FAILED after six attempts | 4 |

The first audit stopped because two tables had a status column. The corrected query used the event’s status and the test restarted on a clean database. Completion took 349.43 seconds. The 659 retries followed scheduled waits based on one, two, four, eight and 16 seconds with up to 25% extra random delay. None began early.

**Four payments still needed review.** FAILED is a durable state in the events table. No separate dead-letter queue exists. Up to two additional eligible manual attempts can be requested under the same key. A longer receiver hold must be respected.

### Duplicate and outage checks

- **Same payment sent 50 times.** HTTPX launched over 93.076 ms. The first round returned 28 accepted and 22 busy. After resubmission all 50 received the same event ID. Four preconnected runs each returned 16 accepted and 34 busy initially. All five runs produced one order each. The fastest write span was 1.991 ms. An exact same-millisecond arrival remains unverified.
- **Circuit breaker.** Three qualifying 503 errors opened the circuit. The count stayed at three for ten seconds. The first probe started at 30.49 seconds. Success closed the circuit and 20/20 orders matched.
- **Database restart.** With 100 stored payments and an order committed mid-delivery, we stopped the temporary database. A new submission got 503. The sender retried after restart and got 202. The worker recovered and all 101 matched.
- **Browser and worker recovery.** One page returned to Live twice without reload. A forced exit after commit led to 101 attempts for 100 unique orders and receipts.

## 11 / Load tests and the worker crash

**The difficult moment.** We killed one worker after the receiver saved the order and before the worker received confirmation. After about ten seconds we started a four-worker group. The 30-second lease allowed recovery. The original attempt became ABANDONED. A repeated request returned the recorded confirmation and the next attempt became DELIVERED.

| Locust profile | Users | Calls/s | Client P95 | First failures | Final matches |
|---|---:|---:|---:|---:|---:|
| Fast repeat | 500 | 101.74 | 2,318 ms | 3,579/5,109 | 5,109 |
| Smaller run | 100 | 25.47 | 989.72 ms | 183/1,275 | 1,275 |
| Slower users | 500 | 16.92 | 904.43 ms | 111/1,526 | 1,526 |
| Gradual ramp | 500 | 14.79 | 196.86 ms | 0/1,331 | 1,331 |

The first three completed runs needed the sender to resubmit rejected keys. Every initial 503 remains a failure in the table. The test issued replays at most eight at a time. In an earlier incomplete crash run, 6,146 calls started and 21 lacked completion records. Later tests left five seconds for calls to drain.

The isolated gradual test added ten users per second. Each waited 25–35 seconds between calls. After all 500 joined, 128 more payments were accepted while the worker was down. The group restarted after 10.007 seconds. P90 was 157.26 ms. All 1,331 keys matched with zero duplicate orders. The faster runs had different pacing and host load. These rows cannot define a universal safe rate.

### Two 30-minute tests with 100 users

| Measure | Reused connections | Fresh connections |
|---|---:|---:|
| Started / accepted | 8,962 / 8,952 | 8,970 / 8,970 |
| Errors / unfinished | 7 / 3 | 0 / 0 |
| P95 response | 182.67 ms | 187.97 ms |
| Sampled peak memory / DB connections | 638.7 MiB / 19 | 636.2 MiB / 19 |

The first run had three 503s and four missing HTTP responses. Accepted keys were stored but the final audit stopped. The second matched 8,970 orders at 4.99 calls/s. It also added a drain period, so connection reuse alone cannot explain the difference. Memory includes visible child processes and may exclude detached database work.

## 12 / Final decisions and evidence

**What we can defend.** Local tests demonstrate durable recovery and duplicate-order prevention with a cooperating receiver. They also show first-attempt rejection under bursts. The project remains a tested local implementation with unresolved capacity limits.

### Problems still open

| Problem | What to measure next |
|---|---|
| Busy responses during bursts | Time upload, signature checks, database waits and commits separately. Compare one change at a time with the same arrival pattern. |
| Slow backup reads | Track queue wait, processing time and data age during a longer outage. Count viewers meeting a time target as well as eventual success. |
| One local operator | Test account isolation only after multiple accounts exist. Populate destination histories and check the overview capacity limit. |
| Uncertain network errors | Record client and server timing for the same key. Repeat on separate load-generator and server machines. |
| Remaining failed payments | Verify the receiver result before an eligible manual retry. Keep the audit history and the original identity. |

### Model decision

Isolation Forest examines attempt count, error rate, timeout rate, P95 latency and retry rate. A group of HTTP 200 replies can still be unusually slow. A flag asks the operator to investigate. The rules for delivery remain independent.

An old model ID test changed because a floating-point cutoff differed by about 0.00000000000000011. Only the original model’s ID calculation tolerates the tiny rounding difference. Scoring uses the learned value. The active worker model stayed if-v2-d98e52d236ac428c.

### Evidence map

- **Milestones 20–22.** See docs/milestone-20.md, milestone-20.1.md, milestone-21.md, milestone-22.md and direct-local-web.md in the repository.
- **Milestone 23.** See the tuning, validation, polling, aggregation, scale and retest chapters under docs. The historical performance report preserves intermediate failures and comparisons.
- **Milestone 24.** BENCHMARKS.md records commands and conditions. The docs/benchmarks folder contains audit.json, seven Locust screenshots, CSV summaries and resource measurements. All 267 backend and 30 frontend tests passed. The build passed. These checks are separate from the failed load profiles.

**Next decision.** Investigate intake delays before raising the concurrency limit. No new architecture, cloud deployment or next milestone is implied by this report.
