# EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

**Project specification | Originally dated 9 December 2026 | Verified implementation through Milestone 17D**

## 1. Purpose and scope

EventGuard is a final-year engineering project that orchestrates signed webhook delivery in a local environment. It durably accepts valid events, recovers eligible failed deliveries, protects a cooperating receiver from duplicate business effects and repeated requests during outages, and detects unusual delivery behaviour. A React dashboard exposes event, circuit, metric, and alert evidence.

The student knows Java well, reports completing the study syllabus, and is now starting implementation with Codex. The objective is to understand, explain, modify, debug and test every module, not merely obtain working AI-generated code. Continue DSA practice in Java separately. Use Python for backend and ML, with basic React for UI. Prioritize medium complexity, genuine engineering depth and a reliable demonstration over excessive novelty.

### Problem and motivation
Modern distributed applications exchange notifications over HTTP. Temporary outages, slow responses and network failures can lose notifications. An ambiguous timeout can occur after a receiver already committed a business operation; retrying blindly may duplicate that operation. EventGuard durably accepts events, records delivery attempts, retries eligible failures and provides evidence of unusual overall API behaviour.

### Users
Backend developers, QA engineers, operations/DevOps engineers, small software teams and technical support teams. Developers inspect alerts and fix underlying server bugs, database issues or capacity problems. QA uses reproducible fault scenarios to verify recovery.

### Boundaries
- Handle only events intentionally routed through EventGuard; it is not a universal interceptor of arbitrary APIs.
- Automatic failure recovery means redelivery, not automatic root-cause diagnosis or repair. No guarantee of future failure prediction or successful recovery from permanent failures.
- Duplicate business effects are prevented only where the receiver cooperates with atomic idempotency. At-least-once delivery attempts, not exactly-once network delivery.
- Use simulated payment and order services, no real payment integration or personal data. A local, single-developer, single-worker MVP is the target.
- Do not introduce additional AI systems, distributed infrastructure, advanced frontend architecture or unrelated features. Redis, Celery, Kafka and Kubernetes are unnecessary for MVP.
- Existing webhook platforms (Hookdeck, Svix, Convoy) and monitoring products already solve related problems. Novelty is modest, not a claim of a first-of-its-kind invention. Student-project saturation was not established. Demonstrate implementation quality and measured comparisons rather than claiming superiority.

## 2. Abstract and objectives

EventGuard verifies HMAC-SHA256 signatures over the original request bytes, validates the event envelope through FastAPI, and commits the event to PostgreSQL before acknowledging it. A background worker claims due events with leases, delivers them over HTTPX, and schedules eligible retries using exponential backoff, jitter, and Retry-After. A durable destination circuit defers delivery during repeat failures and admits one real recovery probe. Stable idempotency keys and an atomic receiver transaction prevent duplicate order confirmations. Isolation Forest scores completed delivery windows independently of retry and circuit decisions. React exposes delivery, circuit, metric, and alert evidence. Controlled experiments cover recovery, idempotency, circuit gating, and comparison with a fixed-threshold anomaly baseline.

The objectives are authenticated and durable intake, traceable delivery attempts, bounded recovery, duplicate-safe order confirmation, destination-level fault tolerance, and anomaly detection supported by measured evidence. The local Testing Lab makes these behaviours reproducible for engineering review and placement preparation.

## 3. Architecture and responsibility

**System architecture for EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**

```mermaid
flowchart TD
    Source["Synthetic payment source"] -->|"HMAC-signed POST /events"| Intake["FastAPI intake: signature and envelope checks"]
    Intake -->|"Commit before HTTP 202"| Queue["PostgreSQL: durable event queue"]
    Queue -->|"Due event and lease"| Worker["Delivery worker: retry policy and destination circuit"]
    Worker -->|"HTTPX + stable idempotency key"| Receiver["Simulated order receiver"]
    Receiver -->|"Atomic confirmation and receipt"| Business["PostgreSQL: receiver schema"]
    Receiver -->|"Response or observed transport failure"| Worker
    Worker -->|"Persist outcome and next scheduled attempt"| History["PostgreSQL: delivery attempt history"]
    History --> Metrics["Closed metric windows"]
    Metrics --> Scoring["Isolation Forest scores and alerts"]
    Queue --> API["FastAPI monitoring APIs"]
    Worker -->|"Read and update circuit state"| Circuit["PostgreSQL: destination circuits"]
    Circuit --> API
    History --> API
    Scoring --> API
    API --> Dashboard["Authenticated React dashboard"]
```

There are three logical applications: source simulator, EventGuard and controlled receiver. The worker runs as a separate Python process. PostgreSQL stores the destination circuit state. The browser never accesses PostgreSQL directly. The receiver owns its business state, logically separate from EventGuard state (separate database/schema in the same local PostgreSQL instance is sufficient). Recovery and ML are independent paths. A successful attempt can still be abnormally slow. ML never decides whether an individual request should be retried.

### Concepts and their role
An API is an interface for communication; REST is an architectural style; FastAPI is a Python framework for building HTTP APIs. React consumes those APIs; HTTPX sends outgoing backend requests. A webhook is an automatic HTTP notification triggered by an event. SQLAlchemy maps Python objects to database records; Pydantic validates incoming data. Python OOP can separate delivery, retry, monitoring and ML responsibilities, without forcing inheritance or unnecessary classes.

## 4. Main execution flow: one concrete example

Imagine a customer pays INR 2,000 for headphones in an Amazon-like demo (not an integration with Amazon). Payment succeeds but the order confirmation service is temporarily down.

1. Source sends a payment-success webhook to EventGuard, with stable key EVT101, order ORD501, amount 2000 INR and payment status.
2. FastAPI verifies the signature before validating the event envelope, then inserts a PENDING event in PostgreSQL, commits and returns HTTP 202 Accepted. This means accepted for delivery, not that the order is confirmed.
3. Worker claims the due event, sends the notification using HTTPX with the same idempotency key, records elapsed time and observes HTTP 503.
4. Recovery rules classify 503 as transient and persist the next retry time. Example delays before retries: 1, 2, 4, 8, 16 seconds before jitter. The worker does not block by sleeping for an entire retry delay.
5. Suppose the fourth retry returns success after the server comes back. Mark DELIVERED and record recovery history.
6. In another run, the order service commits confirmation but the HTTP response is lost or delayed past the timeout. EventGuard cannot know whether the receiver committed; retry with the same key. The receiver returns the prior result without repeating the business operation. A unique constraint and atomic transaction are essential.
7. In parallel, aggregate observed attempts into time windows. If latency and failure rates become unusual, Isolation Forest may raise an alert. A developer investigates and repairs the underlying issue. Recovery keeps operating independently.
8. React fetches event history, metrics and alerts from FastAPI, and displays current status and permitted manual retry controls.

Illustrative monitoring example: among 1,000 customer events, the first 200 encounter slow or failing responses; alerts can potentially allow developers to fix the issue before the remaining 800 are affected. The algorithm need not wait for 200 events. This is not a guarantee: detection depends on window size, traffic, data and model quality. Actual response metrics become available after an attempt finishes or times out; pending requests are not assumed to have completed. Example normal latency 120 ms, failure rate 2%; abnormal window latency 4,500 ms, failure rate 45%. These are synthetic examples, not measurements.

## 5. Final technology stack

| Layer | Technology / scope |
|---|---|
| Backend | Python, FastAPI, Pydantic, HTTPX, SQLAlchemy |
| Database | PostgreSQL (final choice; MySQL was considered but not selected), JSONB, transactions, unique constraints |
| Worker | Simple Python process with PostgreSQL-backed scheduling; no separate broker initially |
| ML | scikit-learn IsolationForest, pandas, NumPy; joblib for trusted local model artifact if needed |
| Frontend | React + Vite, JavaScript, HTML/CSS, fetch or Axios (choose one), simple charts |
| Testing | Pytest, Postman, isolated test database |
| Deployment | Git/GitHub, Docker Compose; local demo first |
| Schema evolution | Alembic recommended once needed; keep initial setup readable |

Basic React suffices for this dashboard: components, props, state, useState, useEffect, event handling, forms, lists and keys, conditional rendering, API requests, JSON, loading/error states, CORS. Do not introduce Redux, Next.js or advanced hooks. Use AI transparently; student must be able to explain and change generated UI. Do not claim React expertise on resume without knowledge. FastAPI is the API implementation framework, not a substitute for REST/HTTP knowledge.

## 6. Functional and quality requirements

- F01: validate a stable event key, event type, source and JSON payload.
- F02: persist before acknowledging; identical repeated submissions return the existing ID; conflicting payload with same key returns conflict.
- F03: claim due work, deliver and record each attempt with latency, HTTP status or exception.
- F04: retry only eligible transient outcomes, with finite attempts, capped exponential backoff and jitter; persist schedule.
- F05: mark exhausted or permanent errors FAILED; expose failure details and permit controlled replay only when safe.
- F06: deduplicate intake and receiver side effects using stable identities and transactions.
- F07: aggregate delivery telemetry into reproducible windows; record model scores, version and anomaly flags.
- F08: display events, attempts, metrics, alerts and recovery history in a React dashboard.
- F09: generate normal traffic and deliberately simulate outage, slow responses, ambiguous timeout and permanent errors.
- F10: retain pending work across process restarts, reclaim expired leases and test duplicate-safe redelivery.

Quality: readable modular code, short database transactions, bounded network timeouts, configurable policies, traceable results, deterministic tests, local deployment and minimal dependencies. Do not log secrets. Measure latency and throughput before making performance claims.

## 7. Data model (proposed, refine during planning)

| Table | Key columns |
|---|---|
| events | id UUID PK, source, event_key, event_type, payload JSONB, payload_hash, status, created_at, updated_at, next_attempt_at, attempt_count, lease_until, last_error |
| delivery_attempts | id PK, event_id FK, attempt_no, started_at, finished_at, duration_ms, http_status nullable, outcome, error_type |
| processed_events (receiver) | source, event_key, payload_hash, processed_at, business_result; unique source + event_key |
| orders (receiver) | order_id unique, event identity, amount, currency, confirmation status |
| metric_windows | window_start, window_end, destination, request_count, error_rate, timeout_rate, p95_latency_ms, retry_rate |
| anomaly_alerts | window identity, model_version, score, flagged, observed metrics / summary |

Unique (source, event_key) on events; unique (event_id, attempt_no) on attempts; index (status, next_attempt_at) for due work and event_id for history. Receiver uses same logical identity on every delivery. Payload hash detects incompatible key reuse (define canonical serialization). Use UTC timestamps. Define destination success contract explicitly. Avoid leaking raw payloads in logs.

State transitions:
```text
PENDING -> IN_PROGRESS -> DELIVERED
IN_PROGRESS -> RETRY_SCHEDULED -> IN_PROGRESS
IN_PROGRESS -> FAILED (permanent or attempts exhausted)
Expired IN_PROGRESS lease -> reclaim / reconcile, then retry if allowed
FAILED -> RETRY_SCHEDULED (controlled replay, if implemented)
```
Keep terminal states and attempt history consistent. Replays preserve event identity and history. A recovered event is delivered after at least one failed attempt, not an extra terminal state. Avoid counting a recovered event twice in totals.

## 8. REST API contract (initial proposal)

| Method and route | Purpose |
|---|---|
| GET /health | Basic service health |
| POST /events | Accept validated event; 202 after commit; identical duplicate returns same ID |
| GET /events | Paginated list, status filter |
| GET /events/{id} | Event and delivery attempts |
| GET /metrics | Aggregate delivery/recovery statistics |
| GET /alerts | Anomaly scores, alert windows and metadata |
| POST /events/{id}/replay | Optional controlled manual retry of eligible failed event |
| POST /demo/receive | Destination's idempotent receiver |
| POST /demo/fault-mode | Local-only simulator configuration |

Example intake body:
```json
{
  "source": "payment-demo",
  "event_key": "EVT101",
  "event_type": "payment.succeeded",
  "payload": {"order_id": "ORD501", "amount": 2000, "currency": "INR", "status": "payment_success"}
}
```
Example accepted response: `{"event_id":"<generated UUID>","status":"PENDING"}`. These are proposed contracts, not implemented endpoints. Use 422 for schema validation, 409 for conflicting duplicate identity, 404 for missing event, and appropriate status codes for replay restrictions. Receiver uses stable Idempotency-Key header (include source namespace if needed). 2xx is success only under agreed receiver semantics; avoid treating accepted asynchronous processing as proof of completed business effects unless contract supports it. Configure CORS for local React origin. Use Swagger/OpenAPI and Postman for manual checks.

## 9. Delivery worker and retry policy

Claim due work in short database transaction, set lease and create attempt record; commit before HTTP I/O. Use a bounded HTTPX timeout. On result, transactionally record outcome and update event state. Reclaim expired leases after worker crashes; stale workers must not overwrite a newer claim (use claim identity or equivalent guard if needed). Account for abandoned attempts and finite attempt budgets. Do not hold DB locks over network calls. For MVP one worker, keep scheduling simple but persist every due time. A short polling interval is acceptable; no long in-memory sleep for individual events.

Example policy (configurable, to approve): retry network/connect/read timeouts and selected transient statuses 429, 502, 503, 504; consider 500 explicitly rather than blindly retrying all 5xx. Permanent validation 400/422 and authorization 401/403 need correction, not repeated automatic attempts. No automatic redirects to untrusted hosts. Honour valid Retry-After for applicable status within safe scheduling policy. Use capped exponential delay `min(cap, base * 2**retry_index)` with randomized jitter; choose and document jitter variant. Example base 1 second, cap 30 seconds, maximum 6 attempts including initial attempt. Delays 1, 2, 4, 8, 16 seconds are nominal, not a production standard. Inject clock/randomness for predictable tests. Stop after budget, mark FAILED and expose error. Optional controlled manual replay is not a way to bypass safety or repeat completed operations.

## 10. Idempotency and duplicate prevention

Idempotency means repeating an operation with the same logical identity does not repeat its business effect. EventGuard prevents duplicate intake using unique source/key; this alone cannot prevent duplicate remote processing. Receiver must atomically insert/claim processed key and create/update order in one transaction. Concurrent requests with same key must be handled via uniqueness and transactional conflict handling rather than unsafe check-then-insert. If key exists and payload matches, return stored business result; if payload differs, reject conflict. Simulate commit-before-timeout and verify one order confirmation remains after repeated delivery. Preserve stable key across retries and safe replay. At-least-once delivery under recovery assumptions, not exactly-once transport; permanent failures remain possible.

## 11. Monitoring and ML

Collect observed attempt duration, status code, outcome, retry indicator and timeouts. Aggregate by fixed time windows (e.g. 60 seconds; shorter demo windows configurable) per destination. Use request_count, error_rate = failed attempts / attempts, timeout_rate = timed-out attempts / attempts, p95_latency_ms, retry_rate = retries / attempts. Average latency, failure count, timeout count and retry count can be dashboard metrics; choose a fixed ML feature order and do not mix definitions between training and inference. Treat empty windows as insufficient data, not fabricated zeros for latency. Consider minimum sample count and traffic volume effects.

Isolation Forest is unsupervised: random trees pick features and split values, unusual points generally isolate in shorter paths. It scores unusual combinations rather than identifying causes. It does not directly collect HTTP metrics; the worker and aggregation pipeline do that. It does not forecast failures with certainty or repair them. Fit on representative normal training windows; use separate validation windows for threshold selection and held-out independent runs or chronological splits for final evaluation. Fault labels are evaluation evidence, not input features. Generate multiple normal and injected-fault runs (outage, gradual slowdowns, timeout bursts, traffic changes). Avoid train/test leakage. Record random_state, n_estimators, max_samples, contamination, feature definitions and model version. scikit-learn decision_function lower scores indicate more abnormal; document exact score convention and threshold. Contamination is not a probability of future failure. Persist only trusted model artifacts; if model not trained or window insufficient, report unavailable rather than invent an alert.

Compare against a fixed latency/error-rate threshold baseline on identical held-out telemetry. Report precision, recall, F1, false positives, missed anomalies and detection delay. ML may not outperform a simpler rule: report honestly and explain trade-offs. Alerts should show observed evidence, not assert an unverified root cause. Recovery rules keep running even if ML unavailable.

## 12. Dashboard and demo

React overview: total accepted unique events, delivered (including recovered), recovered subset, pending/retrying, failed, success rate, latency and error-rate charts. Event history: ID, status, attempts, timestamp, filter, detail and errors. Anomaly screen: time window, metrics, score, threshold/model version and alert flag. Demo controls: local-only fault-mode selector and event generator; optional safe manual retry. Use simple polling with cleanup (or manual refresh first), loading/error/empty states, stable React list keys and readable CSS. No sensitive payload fields. Charts can use a simple library only if justified.

Demo scenarios: normal success; temporary 503 then recovery; permanent 400 then terminal failure; receiver commit then delayed response causing timeout and duplicate-safe retry; repeated intake; abnormal metric windows; restart and reclaim. Show logs, timestamps and receiver order count rather than claiming success from dashboard alone.

## 13. Security and limits

Webhook intake verifies HMAC-SHA256 over the signed timestamp and exact raw body before JSON validation or database use. Senders use a separate file-backed signing key. A valid replay can authenticate within the time window, while intake idempotency still protects against duplicate effects. See [Milestone 17C](docs/milestone-17c-hmac.md) for the protocol and limits.

Local trusted demo only. Configured allowlist of destination URLs, not arbitrary user-supplied destinations (SSRF risk). Bound payload sizes and network timeouts. Credentials through environment variables, .env excluded from Git; provide .env.example without secrets. Validate payloads and avoid storing real personal/payment data. Restrict CORS to intended frontend. Disable or protect fault and replay routes outside demo. Public deployment would require authentication, authorization, TLS, rate limits, secret management and operational monitoring. Do not claim production readiness, universal duplicate prevention or guaranteed recovery. A single worker limits throughput; scaling requires safe claims, lease ownership, concurrency controls and load tests.

## 14. Suggested repository layout

```text
eventguard/
  PROJECT.md
  AGENTS.md
  ROADMAP.md
  README.md
  .env.example
  .gitignore
  backend/
    app/          # FastAPI routes, schemas, models, database, services
    worker/       # claim, delivery, retry policy
    ml/           # features, training, scoring
  source/         # payment event simulator
  receiver/       # order service, idempotency, fault modes
  frontend/src/   # basic React components, pages, API client
  tests/          # unit and integration tests
  migrations/     # when needed
  docker-compose.yml
```
This is a target structure, not a requirement to scaffold every empty folder at the start. Use clear names, minimal classes and straightforward functions. Add dependencies incrementally. OOP composition is preferred where useful; no elaborate design patterns just for appearance.

## 15. Verification and evaluation

| Test | Expected evidence |
|---|---|
| Normal event | 202 after commit; one receiver operation; DELIVERED |
| Duplicate intake | Same ID; no second queued event |
| Conflicting same key | 409; no silent overwrite |
| Temporary 503 | Scheduled retry; delivery after recovery |
| Permanent 400 | Terminal failure, no automatic retry |
| Timeout before receiver commit | Eligible retry, bounded budget |
| Timeout after receiver commit | Same key, one business operation |
| Concurrent duplicate delivery | Unique constraint protects effect |
| Exhausted attempts | FAILED, history retained |
| Worker restart | Durable pending work; expired claim recovered |
| Invalid input | Validation rejection; no queue entry |
| ML normal / anomaly | Evaluate on held-out labelled scenario windows |
| Empty window or no model | No fabricated score or alert |
| Dashboard API errors | Visible error state and refresh works |

Unit-test retry classification, backoff/caps, feature aggregation and model scoring; integration-test PostgreSQL transactions, real local receiver and worker restart. Use fake clock or controlled test intervals. Test actual PostgreSQL semantics rather than relying only on SQLite. Run Postman/Swagger checks and frontend manual verification. Record commands and actual results.

Evaluation experiments: same outage scenarios with no retries vs bounded retries; timeout-after-commit with non-idempotent test receiver vs idempotent receiver; fixed thresholds vs Isolation Forest on held-out windows. Metrics: eligible failed events eventually delivered / eligible failed events (recovery rate), extra business records (duplicate count), median/p95 intake latency, end-to-end delivery latency, throughput, backlog, anomaly precision/recall/F1, alert detection delay. State hardware, sample size, workload, fault settings, timeout, retry policy, split method and dates. No invented accuracy, performance, or recovery scores. Target zero duplicate effects in controlled tests, not a universal guarantee.

## 16. Study-to-implementation mapping

| Topic | Depth | Application |
|---|---|---|
| Python | Intermediate | backend logic, exceptions, async basics |
| Python OOP | Intermediate | modular services, composition, classes where useful |
| HTML/CSS | Basic | dashboard layout |
| JavaScript | Basic | arrays, objects, fetch, async/await |
| React | Basic | components, props, state, effects, forms |
| FastAPI | Intermediate | routes, validation, status codes, dependencies |
| REST APIs | In-depth for project | contracts, webhooks, safe operations |
| HTTP/networking | Intermediate | headers, methods, timeouts, errors |
| SQL/PostgreSQL | Intermediate | joins, indexes, ACID, transactions |
| ML fundamentals | Intermediate | features, splits, precision/recall/F1 |
| Isolation Forest | In-depth | random splits, path length, scores, limits |
| scikit-learn | Basic-intermediate | fit, score, evaluation |
| pandas/NumPy | Basic | metric feature preparation |
| Retry mechanism | In-depth | classify, bound, persist retries |
| Exponential backoff | In-depth | delay, caps, jitter |
| Idempotency | In-depth | stable keys, atomic unique constraints |
| System design | Intermediate | architecture, reliability, trade-offs |
| Postman | Basic | endpoint testing |
| Git/GitHub | Basic | version control |
| Pytest | Basic-intermediate | repeatable tests |
| Docker | Basic | containerization and Compose |

Additional applied skills: SQLAlchemy, Pydantic, HTTPX, CORS, basic authentication concepts, loading/error handling. The student completed the JVL Code FastAPI/PostgreSQL tutorial and reports syllabus completion; practical mastery must be checked as modules are built. Previously used Tamil React fundamentals and CRUD tutorials; do not repeat full courses unless a specific gap appears. Prefer Tamil learning resources, English second, verify coverage when recommending. Earlier learning estimate roughly 80-125 hours was approximate; no time guarantee. The prior 4-6 week MVP and medium complexity estimates were subjective, not commitments.

## 17. Implementation and teaching workflow

See ROADMAP.md for milestone order and AGENTS.md for mandatory mentoring rules. Codex should first inspect the workspace and propose a concrete implementation plan including dependencies, decisions, file changes, tests and learning checkpoints. Do not generate the whole project in one shot. Begin with environment setup only after student approval. At each milestone explain concept, why needed, flow and code; implement a small slice; test it; discuss errors; ask short understanding questions; wait before next milestone. Student is the owner and should be able to run and modify code. Use this document as requirements, not as proof of an existing implementation.

## 18. Placement and interview readiness

Pitch (use only after implementation): EventGuard is a webhook reliability system that durably stores events, safely retries temporary delivery failures, prevents duplicate business effects in an idempotent receiver and detects unusual API metrics with Isolation Forest.

Prepare to explain: why async durable delivery; difference between API/REST/FastAPI; 202 vs destination success; retryable vs permanent failure; exponential backoff and jitter; ambiguous timeout; receiver-side transaction and unique keys; at-least-once vs exactly-once; database choice; worker crash recovery; why Isolation Forest vs threshold; ML limitations and evaluation; React state/effects and API calls; CORS; test evidence; scaling and security limitations. Explain AI assistance truthfully: what was generated, understood, modified and tested. Do not claim knowledge or results not demonstrated. Resume should emphasize backend/ML engineering and actual tested metrics, not list advanced frontend skills.

## 19. Documentation references and decisions

Starting references (not a newly verified literature survey): FastAPI https://fastapi.tiangolo.com/ ; PostgreSQL https://www.postgresql.org/docs/ ; SQLAlchemy https://docs.sqlalchemy.org/ ; HTTPX https://www.python-httpx.org/ ; scikit-learn IsolationForest https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html ; React https://react.dev/learn ; AWS backoff guidance https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/ ; Docker Compose https://docs.docker.com/compose/ . Existing solutions: https://hookdeck.com/ , https://www.svix.com/ , https://github.com/frain-dev/convoy .

Final decisions: PostgreSQL, Python/FastAPI, basic React, Isolation Forest, durable retry worker, idempotent simulated receiver. Suggested defaults (not yet approved implementation details): exact schema, endpoint names, retry budget/delays, metric window length, folder layout, polling interval, migration approach. Codex should propose and justify these before coding, and record changes. No actual project code, test results or performance measurements have been verified yet. This specification consolidates the conversation and the earlier project documentation; repeated discussions and historical tutorial links are not duplicated because they are not implementation requirements.

## 20. Durable destination circuit

Milestone 17D adds the PostgreSQL-backed circuit to the worker's existing event claim. The default policy opens after three qualifying failures, waits 30 seconds, and admits one eligible queued payment as a probe. Signed intake continues during cooldown. Attempt budgets, including manual reservations, and existing model input definitions still apply. The local deployment uses one configured receiver. See the [implementation, migration and verification](docs/milestone-17d-circuit-breaker.md).
