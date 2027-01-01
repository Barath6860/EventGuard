# EventGuard • Phase 2 study guide

## 01 / Explain the project in one minute

**Start with the risk.** A customer pays ₹500. The order service records the payment, but its reply gets lost. If we repeat the message, will the shop create a second order?

### A short interview answer

“I built EventGuard to deliver payment notifications safely even when a service is slow or offline. I save a signed message in PostgreSQL before I acknowledge it. Workers pick up saved messages and retry temporary failures. The order service remembers each payment key, so a retry can return the earlier result. I also built a live dashboard and tested what happens when a worker crashes after the order is saved.”

### Four words that are easy to mix up

| Word | Simple meaning | Example |
|---|---|---|
| API | A way for programs to ask each other to do something. | Ask the shop for order 101. |
| GET | Ask for information. | Get the latest order status. |
| POST | Send information for a service to process. | Send the details of a ₹500 payment. |
| Webhook | An automatic message triggered by an event. | A payment provider sends a POST when payment succeeds. |

### Draw it from memory

1. Customer starts checkout with the shop. The payment provider handles the payment.
2. Provider sends a signed POST to EventGuard. The API checks it, saves it and replies 202.
3. A worker sends another POST to the order service. The receiver saves one order and replies to the worker.
4. EventGuard shows delivery status to the operator over SSE. The customer’s app gets order status separately from the shop.

**Try it.** Who receives the reply when the worker sends a webhook? Why might a shopper see “paid” while the dashboard says Pending?

**Answer.** The worker receives the reply. Payment and delivery of the payment message are separate steps. EventGuard tracks the message.

## 02 / Trace one payment through the database

**Keep the same identity.** Suppose the provider is DemoPay and the event key is pay-101. A retry uses the same pair even if the sender creates a fresh signature.

| State | What happened | What to inspect |
|---|---|---|
| PENDING | EventGuard saved the message. | Is the worker running and is the event due? |
| IN_PROGRESS | A worker claimed it for up to 30 seconds. | Which attempt owns the lease? |
| RETRY_SCHEDULED | A temporary problem occurred. | When is the next attempt allowed? |
| DELIVERED | The receiver confirmed the expected result. | Does the order match the event key? |
| FAILED | Automatic processing stopped. | Check the reason and whether manual retry is allowed. |

### What if the worker dies?

1. The worker claims pay-101. The claim gives it temporary ownership, called a lease.
2. The order service commits the order and stores a receipt. The worker crashes before saving success.
3. Another worker can reclaim the event after the lease expires. The old attempt is recorded as ABANDONED. This describes the attempt, not a second payment.
4. The receiver sees the original identity and returns its saved confirmation. EventGuard records DELIVERED. Only one order exists.

### Two places protect against duplicates

Intake has a unique source and event key. Repeating the same content returns the existing ID. Changing the content under that key causes a 409 conflict. At the receiver, the processing record and order are committed in the same transaction. A repeated send can safely return the saved result.

**Interview trap.** “Did you guarantee exactly one network delivery?” No. The network may carry the same message several times. We checked for one business result per key at a receiver that cooperates.

**Practice.** With 101 delivery attempts for 100 payments, what would prove success? Match all expected keys to 100 orders and 100 receipts. Counting attempts alone cannot answer the question.

## 03 / Explain four workers and the queue

**How many does each worker process?** Four workers processing 15,000 events average 3,750 each. There is no fixed allocation. If worker 1 finishes first, it can claim the next due item while worker 2 is still waiting for a reply.

### Why the system responds faster

- **LISTEN/NOTIFY.** PostgreSQL sends a wake-up signal when a new row commits. The message is stored in the row. A missed signal is covered by another check roughly a second later.
- **Partial index.** A worker looks up scheduled work in due-time order. Completed rows without a next attempt are left out. It is like checking the appointments due today instead of reading every past appointment.
- **Connection reuse.** Each worker can keep one query connection and one listener. Four workers can use eight PostgreSQL connections plus the API and receiver connections. Each worker also reuses its HTTP client.
- **Lock and lease.** The lock protects the short database change. The lease protects the claim after that transaction ends. The worker can then contact the order service without holding a long database lock.

### Fixed and automatic modes

| Work ready now | Optional automatic target |
|---|---:|
| 0–50 | 1 |
| 51–100 | 2 |
| 101–200 | 3 |
| 201 or more | 4 |

These are ready items, excluding future retries and claimed work. Automatic mode checks roughly once a second, adds one helper at a time and waits 30 seconds before retiring extras. Two overdue items can trigger a second worker early. The local fixed range of 1–8 is an application limit.

**Why four fixed?** With 1,000 events, fixed took 15.29 seconds and automatic took 18.01. With 5,000, the times were 75.35 and 76.48. Fixed workers are ready for bursts. Automatic workers can retire when quiet. Four fixed is our default, even when the queue is empty.

## 04 / Understand the live dashboard

**Think of live cricket scores.** You open the scoreboard once. The score changes on your screen while the connection stays open. Your browser is the client. FastAPI is the server.

### What happens when you open the Testing Lab?

1. React uses EventSource to send one GET. FastAPI checks the login and keeps the response open. This is Server-Sent Events, or SSE.
2. The server looks for changes. The overview is checked roughly every second. Active test runs and event details are checked about twice per second.
3. The server sends a snapshot. React can change Pending to Delivered without a reload. If the event completes quickly, you may only see Delivered.
4. During quiet periods the server sends a small ping. Closing the tab stops updates for that viewer. A worker can still finish the payment.

| Method | Who starts the next update? | EventGuard use |
|---|---|---|
| Polling | Browser asks again. | Backup when live updates fail. |
| SSE | Server sends on the open response. | Status and dashboard updates. |
| WebSocket | Either end can send messages. | Considered for two-way features. |
| Webhook | A source service sends an event. | Moving the payment message between servers. |

### Shared updates in simple words

Imagine 1,000 people asking the same teacher for the score. The teacher can look it up once and tell everyone. FastAPI still maintains 1,000 connections. It shares the work of preparing the overview. Different destination filters receive the right metric windows.

**Question.** If the dashboard loses its SSE connection, does delivery stop?

**Answer.** No. The browser switches to backup reads and tries to reconnect. The worker still reads PostgreSQL. On reconnection the server sends the latest snapshot. The browser stops polling. Login expiry still applies.

## 05 / Debug failures without guessing

**First ask where the failure happened.** Did EventGuard save the event? Did the worker send it? Did the order service commit? Did the dashboard display it? Each question needs different evidence.

| Symptom | Check first | Correct response |
|---|---|---|
| 401 at intake | Signature, timestamp and signing key | Correct the request before resending. |
| 409 at intake | Same source and key, different payload | Compare the original details. Do not invent a new payment key to bypass the conflict. |
| 503 before saving | Intake slots and database availability | Sender waits as directed and retries the same identity. |
| Pending for too long | Worker heartbeat, due time and circuit | Check logs and the stored status before restarting. |
| Receiver timeout | Attempt history and receipt | A timeout can happen after commit. Preserve the key. |
| Screen looks stale | Live connection, fallback requests and server data | Compare the event detail with the screen. Avoid sending a payment just to refresh it. |

### Three different retry rules

- **Webhook delivery.** Six automatic attempts include the first send. Five possible retry waits start near 1, 2, 4, 8 and 16 seconds with extra randomness. The default retryable HTTP codes are 429, 502, 503 and 504. The test enabled HTTP 500 explicitly.
- **Circuit breaker.** After three qualifying failures, pause the destination. After about 30 seconds, try one probe. Success closes the circuit. Another qualifying failure opens it again. HTTP 500 alone does not trip this breaker.
- **Dashboard polling.** After interruption, spread reads over 30 seconds. On failed reads wait 5–10, 10–20, then 15–30 seconds. A successful read returns to a 4–6 second wait.

**Quick calculation.** 258 viewers × five calls = 1,290 calls. One combined overview per viewer requires 258 calls. We saved 1,032 calls per round. Jitter changes when calls arrive. Aggregation changes how many arrive.

## 06 / Defend the design in an interview

**Why no Redis or Celery?** “PostgreSQL already stored each job, its next attempt and the worker claim. I used notifications to wake workers. Adding another queue would introduce another place where a handoff could fail. I would measure the bottleneck before changing it.” We did not test a Redis version.

**Why no AI agent?** “My goal was to learn backend reliability. If a payment times out, a rule must decide which key can be retried and when. I used ML to flag unusual behaviour and kept payment decisions predictable.”

**Why use Isolation Forest if an if-statement can detect slow calls?** A simple threshold is appropriate for a known limit. The model also checks combinations of volume, errors, timeouts, P95 latency and retries. One extreme value or a rare combination may stand out. A 200 response can still be slow. The model flags unusual windows and cannot prove a cause.

**Why remove Nginx?** “Locally it meant another container and another path to debug. Serving the page and API together used less web memory in our comparison. The earlier median intake actually favoured Nginx, so I do not claim removal made every request faster.”

**Why can’t we just start 100 workers?** Each one needs CPU, memory, database connections and receiver capacity. More workers can create extra waiting. Automatic mode can scale back at 80% CPU, 85% RAM or under 256 MiB available memory. Fixed mode stays at the configured number.

**How did you handle a sudden rush of dashboards?** “With five calls each, 258 dashboards could send 1,290 requests together. We spread requests in time, increased the wait after errors, combined five sections and shared results. Only 63 dashboards completed the last refresh in the earlier one-minute test. Both combined runs reached 258.”

**What would you improve next?** Measure how long a request waits to upload, authenticate, get a database connection and commit. Raising the 16-slot limit blindly could move the delay to the database.

## 07 / Numbers you can defend

**Start with the workload.** A batch size tells you how many messages exist. Concurrency tells you how many operations overlap. Throughput tells you how many finish each second. Always name the step you measured.

| Say this | Explain the limit |
|---|---|
| 15,000 delivered in 467.926 seconds | About 32.06 deliveries/s with one viewer and eight senders. |
| 15,000 live viewers plus 15,000 payments | Shared view under one account. Delivery took 510.069 seconds. All saw the total by 519.525 seconds. |
| 500 virtual users, 14.79 requests/s | Gradual ramp with 25–35 second waits. P95 acknowledgement was about 197 ms. All 1,331 matched. |
| 101.74 calls/s under stress | 3,579 of 5,109 were busy initially. All matched only after the sender retried. |
| 996 of 1,000 delivered automatically | Four remained FAILED. We kept their records. |
| 30 minutes, 8,970 successful | Fresh connections at 4.99 calls/s. The separate reuse test had seven errors and three unfinished calls. |

### P95 in plain English

Sort the response times from fastest to slowest. If the 95th of 100 replies took 197 ms, at least 95 replies arrived within that time. The slowest five could take longer. A 202 acknowledgement tells you that the request was accepted. Delivery may still be waiting.

### Four questions for self-testing

1. An API returns 202, then all workers stop. Where is the event?
2. A receiver returns 200 after a long delay. Can the system flag it?
3. A dashboard gets 503 before an overview loads. Should the payment be retried?
4. A load test reports many fast 503s. Has successful delivery improved?

**Answers.** 1. In PostgreSQL, waiting or claimed until recovery. 2. Yes, the latency can contribute to an unusual metric window. 3. Retry the dashboard read only. 4. No conclusion is possible without counting accepted and delivered events.

## 08 / Practice a five-minute demo

**Goal.** Show the difference between accepting a message, delivering it and displaying it. Use synthetic data on a disposable local installation. Never point a load test at the public demo.

| Time | What to show | What to say |
|---|---|---|
| 0–1 min | Send one signed test event. | “202 means the message was stored. I can follow its event ID.” |
| 1–2 min | Inspect delivery attempts and the receipt. | “The receiver saved one order for this source and key.” |
| 2–3 min | Replay the same event in a local test. | “A repeated message can reuse the result safely.” |
| 3–4 min | Show the recorded worker crash and circuit tests. | “A lease expires after a crash. An open circuit pauses a failing destination.” |
| 4–5 min | Compare two Locust screenshots. | “The gradual run passed. The fast run needed sender retries. Here are the actual counts.” |

### Where to find the evidence

- **Delivery and recovery.** Read backend/worker/queue.py, retry_policy.py and circuit.py. Follow the claim, result and next scheduled time. Look at receiver/main.py for how the order is committed.
- **Live updates.** Read backend/app/live.py, limits.py and frontend/src/data/pollDelay.js. Find the heartbeat, per-view checks and random wait.
- **Tests.** Open BENCHMARKS.md. Compare gradual.png and crash-b.png under docs/benchmarks. Use audit.json to verify matched orders and receipts. The report includes setup instructions and commands.

### Small practice change

In a separate local copy, change only the mock receiver delay from five to six seconds. Predict what will happen to timeout counts. Run the same test again with a new disposable database. Compare timeouts, delivered keys, failed keys and total orders. Keep the original report unchanged.

**Final check.** Explain the system without using the word “automatic.” Name who sends each request, where the data is stored and who retries after each failure. That is the clearest way to show you understand the workflow.
