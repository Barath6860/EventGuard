# EventGuard implementation roadmap

**EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**

Milestones 1–17D have recorded verification, including the local Docker runtime and Durable Circuit Breaker. Each milestone requires an explanation, implementation, verification evidence, and student approval before advancing. The approved implementation plan contains the refined design and teaching checkpoints.

| # | Milestone | Acceptance / learning checkpoint |
|---|---|---|
| 1 | Environment setup and folder structure | Verify Python, Node/npm, PostgreSQL, Git; create venv and minimal folders; explain each tool. |
| 2 | FastAPI backend skeleton | Health endpoint works, Swagger opens; explain request/response and validation. |
| 3 | PostgreSQL and SQLAlchemy | Persist event schema with unique constraints; verify database connection and commit. |
| 4 | Source and event intake | Simulate payment notification; validate and return 202 only after durable insert; deduplicate intake. |
| 5 | Receiver and basic delivery | One successful local end-to-end event through HTTPX; explain stable key and receiver contract. |
| 6 | Worker, scheduling and logging | Persist attempts, due times and leases; test pending work and restart behaviour. |
| 7 | Fault simulator | Normal, temporary 503, permanent 400, slow response and commit-before-timeout modes. |
| 8 | Retry mechanism | Classify outcomes; enforce finite attempt budget; show recovery and terminal failure. |
| 9 | Exponential backoff and jitter | Persist next attempt time; test nominal delay, cap, jitter and Retry-After policy. |
| 10 | Receiver idempotency | Atomic unique key and business transaction; ambiguous timeout and concurrent duplicate tests. Ensure safe receiver behaviour before enabling repeated side effects in demos. |
| 11 | Metric aggregation and dataset | Fixed windows, correct denominators, normal and injected fault runs, separate evaluation labels. |
| 12 | Isolation Forest | Train, validate, score held-out windows; record threshold/version and compare fixed rules. |
| 13 | Model optimization, monitoring APIs and manual retry | Phase A compares the models and integrates the frozen Isolation Forest. Phase B exposes persisted evidence and schedules eligible manual retries. |
| 14 | Basic React dashboard | Components, state, fetch, effects, tables, loading/error states, simple charts. |
| 15 | Frontend-backend integration | Configure CORS, test polling, filters and local demo controls; optional safe manual replay. |
| 16 | Integration testing and experiments | Verify full scenarios, recovery rate, duplicates, latency, throughput, ML precision/recall/F1 and detection delay. |
| 17 | Docker Compose and reproducible setup | Local services start from documented commands with test credentials and persistent database. |
| 18 | Documentation and viva | README, architecture, actual results, limitations, demo script and interview questions; student can explain and change code. |

Suggested grouping: week 1 environment/intake; week 2 persistence/delivery; week 3 recovery/idempotency; week 4 metrics/ML; week 5 dashboard; week 6 evaluation/deployment. This is an indicative schedule only, not a deadline. Prioritize correctness and understanding over speed.

## Milestone log template
- Milestone and date:
- Status (not started / in progress / verified):
- Files changed and why:
- Commands and actual test results:
- Design decisions / assumptions:
- Student understanding questions and practice task:
- Blockers and next step:
- Student approval to continue:

## Milestone 1 — Environment setup and folder structure

- **Date and status.** 9 December 2026. Verified.
- **Workspace setup.** Copied `PROJECT.md`, `AGENTS.md`, and this roadmap into the repository. Added `.gitignore`, created `.venv/`, and used `.gitkeep` to preserve the empty `backend/app/` and `tests/` directories in Git.
- **Tool checks.** The venv interpreter reported Python 3.13.14. Node reported 24.13.0, npm 11.6.2, Git 2.53.0, and the PostgreSQL client 18.3. `git check-ignore -v -- .venv/Scripts/python.exe .env .env.local pgpass.conf` matched all four paths. `.env.example` remained eligible for tracking.
- **Python compatibility.** Installed Windows wheels into the venv. `python -m pip check` reported `No broken requirements found.` The interpreter imported FastAPI 0.166.0, Uvicorn 0.56.0, Pydantic 2.14.4, SQLAlchemy 2.1.10, Psycopg 3.3.10 with its binary wheel, HTTPX 0.29.0, Alembic 1.20.1, pytest 9.2.0, scikit-learn 1.9.1, pandas 3.1.2, and NumPy 2.5.5.
- **Database checks.** Used the approved local PostgreSQL 18.3 instance on port 5432. Created only `eventguard_dev` and `eventguard_test` after confirming both were absent. The query `SELECT 1, current_database(), inet_server_port()` returned `1|eventguard_dev|5432` and `1|eventguard_test|5432` through psql. Psycopg returned the same values through the project venv. The report contains no credentials.
- **Relocation check.** Continued from the repository at Downloads/Desktop/EventGuard. Rebuilt the copied virtual environment because its pip launcher referenced the old folder. Verified the new interpreter path, all 39 package versions from pip freeze, all 11 planned imports, and pip check. Both databases returned their expected names on port 5432 through psql and Psycopg.
- **Learning checkpoint.** The student reviewed the milestone and confirmed their understanding.
- **Approval.** The student approved this milestone and the revised plan. Milestone 2 requires separate explicit approval.

## Milestone 2 — FastAPI backend skeleton

- **Date and status.** 9 December 2026. Verified.
- **Implementation.** Created the FastAPI app and GET /health handler in backend/app/main.py. The Pydantic HealthResponse model defines one field with the value "ok". This endpoint verifies the API request path and documents its response in OpenAPI.
- **Tests.** Ran .venv/Scripts/python.exe -m pytest -q and got 1 passed in 0.45s. The test uses HTTPX ASGITransport to send a request to the app in process. This uses the installed HTTPX package without the warning emitted by Starlette's TestClient integration.
- **Live verification.** Ran Uvicorn on loopback. GET /health returned 200 and {"status":"ok"}. GET /docs returned 200 and Swagger UI HTML. GET /openapi.json returned 200 and documented HealthResponse for GET /health.
- **Learning checkpoint.** Explain how a request reaches the route function, how the model becomes JSON, and what this health check verifies. Practice by adding a service field and updating the test.
- **Approval.** The student approved Milestone 2. Milestone 3 requires separate explicit approval.

## Milestone 3 — PostgreSQL and SQLAlchemy

- **Date and status.** 9 December 2026. Verified. The student also confirmed their Milestone 2 Swagger check, and Milestone 2 was committed locally as 18f26a0.
- **Implementation.** Added the local SQLAlchemy connection, Event model, Alembic configuration and migration 0001_create_events, and PostgreSQL integration tests. The connection uses local pgpass authentication and accepts only eventguard_dev or eventguard_test.
- **Schema.** The events table has a UUID primary key, source, event key, event type, JSONB payload, payload hash, PENDING default status, and timezone-aware creation and update timestamps. The SQLAlchemy connection returns UTC timestamps. PostgreSQL enforces a unique source and event key pair. Worker fields will be added with the worker milestones.
- **Migration evidence.** Ran .venv/Scripts/python.exe -m alembic upgrade head, current, and check with EVENTGUARD_DB set separately to eventguard_dev and eventguard_test. Both databases reported 0001_create_events at head, and Alembic found no pending schema differences. Direct psql inspection confirmed the columns and both constraints.
- **Test evidence.** Ran .venv/Scripts/python.exe -m pytest -q. Four tests passed in 1.44 seconds. The checks covered the health endpoint, commit and read from a new session, JSONB and UTC values, duplicate-key rejection with rollback, and rejection of an unrelated database name. The fixture removed its own rows. Direct verification found zero development events and zero rows from the test fixture.
- **Learning checkpoint.** Explain models, migrations, sessions, and the composite unique constraint. Explore public.events and public.alembic_version in pgAdmin.
- **Approval.** The student approved Milestone 3. Milestone 4 requires separate explicit approval.

## Milestone 4 — Event intake and payment source

- **Date and status.** 9 December 2026. Verified. Milestone 3 was committed locally as e19c6c9 after reviewing the staged file list and scanning its contents for credentials.
- **Implementation.** Added POST /events, a one-session-per-request dependency, the request and response models, and the loopback payment simulator in source/payment.py. The intake accepts a JSON object with nonblank event labels of up to 128 characters and caps the normalized payload at 64 KiB.
- **Deduplication.** Hash sorted-key UTF-8 JSON with SHA-256. PostgreSQL uses its existing unique source and event key constraint to resolve concurrent inserts. A repeated type and payload returns the original ID and current status. A different type or payload returns 409 and keeps the original row. The insert branch commits before returning 202.
- **Test evidence.** Ran .venv/Scripts/python.exe -m pytest -q. Fourteen tests passed in 1.68 seconds. Covered accepted intake, invalid fields and payloads, reordered JSON keys, conflicting payloads and types, concurrent duplicate submissions, and rollback after a simulated commit failure. Verified the test fixture left zero Milestone 4 rows.
- **Live evidence.** Verified Swagger and OpenAPI on loopback. The simulator sent and resent key EG-M4-fb34a5bc. Both requests returned 202 with ID b13ea5e4-88cb-4add-b076-2779810bb52a. A changed amount returned 409 and a blank event key returned 422. One synthetic row remains in eventguard_dev for inspection with status PENDING and amount 2000 INR.
- **Learning checkpoint.** Explain why the commit precedes the HTTP response, how the database resolves concurrent duplicates, and why the payload hash uses sorted object keys. Practice resending and then changing the payload under the same key.
- **Approval.** The student approved Milestone 4. Milestone 5 requires separate explicit approval.

## Milestone 5 — Safe receiver and basic event delivery

- **Date and status.** 9 December 2026. Verified. The student confirmed Milestone 4 through Swagger, Postman, and pgAdmin. Its nine reviewed files were scanned and committed locally as 6239358.
- **Implementation.** Added POST /demo/receive on a separate loopback FastAPI service, receiver schema models and migration 0002_receiver_orders, shared payload fingerprinting, and a one-event command at backend.worker.delivery. The command holds no database transaction during HTTP. It updates PENDING to DELIVERED after HTTP 200 with a valid confirmation for the expected order.
- **Receiver data.** receiver.processed_events stores a unique source and event key pair, event type, payload hash, processing time, and saved result. receiver.orders stores the confirmed order, amount, currency, and a reference to its processed event. One transaction commits the claim, order, and result. A matching repeat returns the saved result. A different payload under the same key or an independently claimed order returns 409.
- **Delivery boundary.** A stable ASCII Idempotency-Key is derived from the source and event key. The destination is loopback with configurable port. HTTPX disables redirects and environment proxies. A 10-second end-to-end deadline covers connection, send, receive, and validation, with per-phase timeouts and a 4 KiB response cap. A failed attempt leaves the event state unchanged. This milestone uses a one-event command for the smoke test.
- **Test evidence.** Alembic upgrade, current, and check passed in both EventGuard databases at revision 0002_receiver_orders. Running .venv/Scripts/python.exe -m pytest -q gave 19 passed in 11.80 seconds. The new tests covered delivery and repeat, payload conflict, rollback of a new key after an order conflict, the delivery deadline, and a mismatched confirmation. The delivery fixtures left zero test rows.
- **Live evidence.** Intake returned 202 and PENDING for EG-M5-f94963de, ID 460080fc-812f-45be-bfe2-e4df86f411aa. Two runs of .venv/Scripts/python.exe -m backend.worker.delivery returned the same confirmation for ORD-M5-f94963de. Direct repeat returned HTTP 200 and changing only the amount returned HTTP 409. A PostgreSQL join returned one DELIVERED event, processed receipt, and CONFIRMED order for 2000 INR. The synthetic row remains in eventguard_dev for inspection.
- **Learning checkpoint.** Trace the two transactions and the HTTP boundary. Resend the same event with its original idempotency key, then change the amount under that key and inspect the original order.
- **Approval.** The student approved Milestone 5. Milestone 6 requires separate explicit approval.

## Milestone 6 — Durable worker and attempt history

- **Date and status.** 9 December 2026. Verified. Milestone 5 was reviewed for sensitive and unrelated files and committed locally as d276a63.
- **Implementation.** Added a one-second idle poll in backend.worker.worker. The queue code picks one due pending event in a short PostgreSQL transaction using FOR UPDATE SKIP LOCKED. It commits the new lease and STARTED attempt before calling the existing HTTPX transport. Finalization checks the event ID, attempt number, lease token, and database time under a row lock before writing the attempt and event result.
- **Schema.** Migration 0003_worker_attempts added next_attempt_at, attempt_count, lease_token, lease_until, last_error, due-work and expiry indexes, and delivery_attempts. Each attempt has a unique event ID and attempt number, start and finish times, duration, HTTP status, outcome, and error type. Existing pending events were backfilled from created_at. The previous delivered event and its receiver order were preserved.
- **Lifecycle.** The existing loopback receiver, stable source-scoped idempotency key, HTTP phase limits, 10-second overall deadline, and 4 KiB response cap are preserved. The worker leases an event for 30 seconds. Observed failures are terminal for this milestone. An expired claim records ABANDONED with unknown HTTP status and duration, and requeues the event only while there is room in its six-attempt budget.
- **One-event command.** A pending event sent by the previous milestone's command now uses the same lease and attempt history as the worker. An observed failure therefore records FAILED. The one-event command can still check the receiver's saved result for an already delivered event as a diagnostic, separate from the scheduled queue history.
- **Test evidence.** Alembic upgrade, current, and check passed in both EventGuard databases at revision 0003_worker_attempts. Running .venv/Scripts/python.exe -m pytest -q gave 25 passed in 10.27 seconds. Tests verified due times, row-lock skipping, a committed attempt and released lock before HTTP, stale completion rejection, abandonment, budget exhaustion, recorded HTTP failure, and a total deadline that covers a streaming response.
- **Live evidence.** In eventguard_test, a separate sender process exited after the receiver confirmed an order and before recording the result. A fresh worker running without an event ID delivered an independent pending event, then waited for the full 30-second lease to expire and recovered the interrupted event. Its history was ABANDONED then DELIVERED, with one receiver order for that payment. Both test events and their related records were removed after verification.
- **Learning checkpoint.** Explain the row lock, lease token, commit before HTTP, and why a receiver-side confirmation can exist when an attempt is abandoned.
- **Approval.** The student approved Milestone 6. Milestone 7 requires separate explicit approval.

## Milestone 7 — Local fault simulator

- **Date and status.** 10 December 2026. Verified. Milestone 6 was committed locally as 2ac01c3 after reviewing the eight staged files and checking for credentials and unrelated content.
- **Implementation.** receiver/faults.py provides one active, in-memory configuration. The receiver registers POST /demo/fault-mode only with EVENTGUARD_DEMO_FAULTS=1. The endpoint accepts loopback clients and each active fault targets a specific source and event key. POST with mode normal resets it. A receiver restart also resets it.
- **Modes.** normal confirms normally. unavailable returns HTTP 503 and bad_request returns HTTP 400. rate_limit returns HTTP 429 and defaults to Retry-After 5. The 429 and 503 modes accept explicit nonnegative seconds up to 86400 or an HTTP date. slow waits two seconds before confirmation. timeout waits six seconds and leaves the order unconfirmed. post_commit_timeout commits confirmation and then waits six seconds on the first successful receipt, while matching duplicates return the saved confirmation promptly.
- **Safety and scope.** Sleeps happen outside the receiver transaction. It still commits the key, order, and saved result atomically. The worker keeps its existing timeouts, lease, and outcomes. It records the observed status, duration, outcome, and error type in delivery_attempts and a readable error in events.last_error. No schema migration was needed. Both databases remain at 0003_worker_attempts.
- **Automated evidence.** Ran .venv/Scripts/python.exe -m pytest -q. All 37 tests passed in 67.74 seconds. Verified all seven modes through PostgreSQL and loopback HTTP, attempt history, reset and targeting, seconds and HTTP-date Retry-After, default-off and remote access checks, and a successful duplicate receipt after a post-commit timeout.
- **Live evidence.** Against the receiver and worker in eventguard_test, normal recorded DELIVERED, HTTP 200, 253 ms, one order. Outage recorded FAILED, HTTP 503, 280 ms, zero orders. Slow recorded DELIVERED, HTTP 200, 3129 ms, one order. Pre-commit timeout recorded FAILED, no HTTP status, 6491 ms, zero orders. Post-commit timeout recorded FAILED, no HTTP status, 6156 ms, one order after a successful direct repeat. Verification rows were cleaned up.
- **Learning checkpoint.** Compare the two timeout cases in pgAdmin. Set rate_limit for a fresh payment, inspect Retry-After on a direct receiver request, reset normal, and compare a new payment.
- **Approval.** The student approved Milestone 7. Milestone 8 requires separate explicit approval.

## Milestone 8 — Retry classification and attempt budget

- **Date and status.** 10 December 2026. Verified. The student manually verified Milestone 7. Its six reviewed files were checked for credentials and unrelated content and committed locally as d0468fc.
- **Implementation.** backend/worker/retry_policy.py classifies observed HTTP codes and transport errors. HTTP 429, 502, 503, and 504, connection failures, and timeouts are eligible. Other HTTP failures such as 400 and 409 are terminal. HTTP 500 is terminal by default, with --retry-http-500 as an explicit worker startup option. The simulator's mode does not enter the classification.
- **Scheduling and budget.** The worker uses a fixed two-second delay for this milestone. With a valid lease, it records the failed attempt and atomically sets RETRY_SCHEDULED with next_attempt_at based on PostgreSQL time. The queue picks it up after the due time. The first attempt and abandoned claims count toward the same six-attempt limit. Success, a terminal failure, or exhaustion clears the schedule. All sends reuse the original source-scoped idempotency key. Existing fields and tables support the change, so both databases remain at 0003_worker_attempts.
- **Automated evidence.** Ran .venv/Scripts/python.exe -m pytest -q. All 59 tests passed in 64.27 seconds. Covered the allowlist, HTTPX connection and timeout errors, the HTTP 500 command-line option, durable schedule, HTTP 400 terminal handling, lease and abandoned-attempt budget, and a duplicate-safe resend after timeout.
- **Live evidence.** With real loopback HTTP and unmodified two-second due times in eventguard_test, a cleared 503 outage yielded 503 then 200 and one order. HTTP 400 ended after one attempt. Persistent HTTP 503 ended after exactly six attempts with no scheduled time. A post-commit timeout yielded no first HTTP status then 200, with one processed receipt and one order. The receiver observed the same Idempotency-Key on every send for each event. Test rows were cleaned up.
- **Learning checkpoint.** Compare the event's RETRY_SCHEDULED state with the attempt's FAILED outcome. Explain why the same key and a finite attempt budget both matter. Retry-After scheduling, jitter, and exponential backoff remain the next milestone.
- **Approval.** The student approved Milestone 8. Milestone 9 requires separate explicit approval.

## Milestone 9 — Exponential backoff, jitter, and Retry-After

- **Date and status.** 10 December 2026. Verified. The pre-commit rerun for Milestone 8 reported 59 passed in 66.10 seconds. Nine staged files were checked for credentials and unrelated content and committed locally as 1b47dc6.
- **Policy.** Calculate base delays of 1, 2, 4, 8, and 16 seconds for failures on the first five attempts. Add uniform positive jitter between zero and 25 percent of the base. Cap the calculated delay at 30 seconds. On an eligible response the later of the calculated due time and a valid Retry-After wins. Accept decimal seconds or an HTTP date. Missing, invalid, or expired date hints use the calculated delay. A numeric wait outside the timestamp range fails closed at the latest representable UTC timestamp.
- **Persistence.** Migration 0004_retry_not_before added the nullable events.retry_not_before timestamp and preserved existing records. Finalization writes attempt history and the schedule in one valid-lease transaction using PostgreSQL time. A Retry-After above 30 seconds records FAILED, clears next_attempt_at, preserves retry_not_before, and records the reason. Valid hints are retained when the six-attempt budget is exhausted. The worker continues to claim other due rows.
- **Automated evidence.** Alembic upgrade, current, and check passed in both EventGuard databases at revision 0004_retry_not_before. Running .venv/Scripts/python.exe -m pytest -q gave 87 passed in 72.96 seconds. Verified jitter endpoints, the cap, header parsing and fallback, stale-lease rejection, preserving an exhausted-budget hint, duplicate-safe recovery, and progress on other eligible events.
- **Live evidence.** In eventguard_test a persistent loopback HTTP 503 scheduled waits of 1.117993, 2.246717, 4.186432, 9.747953, and 16.664305 seconds. All five sends started at or after their saved time. The event stopped after attempt six. A 30-second Retry-After was saved as exactly 30 seconds and another event delivered while it waited. A 45-second hint stopped automatic sends with a 45-second manual hold. The verification rows were cleaned up.
- **Learning checkpoint.** Compare stored due times with observed attempt start times. Test Retry-After at 30 and 45 seconds and explain why the automatic cap cannot shorten a server's requested wait.
- **Approval.** The student approved Milestone 9. Milestone 10 requires separate explicit approval.

## Milestone 10 — Receiver-side idempotency and duplicate correctness

- **Date and status.** 10 December 2026. Verified. The student manually verified Milestone 9. The nine reviewed files were checked for credentials and unrelated content and committed locally as 3715ad4.
- **Implementation review.** The existing receiver claims the unique source and event key, inserts the unique order ID, and saves the response in the same transaction. A matching duplicate returns the saved result, and a different payload or event type under that identity returns HTTP 409. The production receiver, retry policy, and schema passed the added regression coverage.
- **Concurrency and rollback evidence.** Real loopback requests overlapped on separate PostgreSQL connections. pg_blocking_pids proved the duplicate waited for the first transaction. A third connection saw neither uncommitted row. After commit both responses were HTTP 200 with the same result, and there was one receipt and one order. A forced failure after the writes returned 503 and rolled everything back. Resending that identity then confirmed it once.
- **Identity and restart evidence.** Distinct source-scoped events confirmed independently. Reusing an existing order ID with a new event key returned 409 without retaining a second receipt. A post-commit timeout followed by a fresh receiver instance and a new worker process produced two attempt rows and one confirmed order. Both HTTP requests carried the same Idempotency-Key. Separately, two distinct receiver OS processes returned the previously stored Milestone 5 confirmation with the same processed_at and one order.
- **Automated evidence.** Ran .venv/Scripts/python.exe -m pytest -q. All 94 tests passed in 97.19 seconds, including seven new receiver cases and the full existing retry and lease suite. The initial Windows test subprocess needed a larger harness timeout. The worker and receiver timeouts were unchanged in production. The test fixture cleaned up the synthetic Milestone 10 rows. Both databases remain at 0004_retry_not_before.
- **Learning checkpoint.** Verify a duplicate, conflict, post-commit timeout, and restart from the API tools and PostgreSQL. Count delivery attempts, processed receipts, and confirmed orders separately.
- **Approval.** The student approved Milestone 10. Milestone 11 requires separate explicit approval.

## Milestone 11 — Metric aggregation and dataset preparation

- **Date and status.** 10 December 2026. Verified. Milestone 10 was checked for credentials and unrelated content and committed locally as 457ced7.
- **Schema and scheduling.** Migration 0005_metric_windows added metric_windows, delivery_attempts.destination, and delivery_attempts.metrics_recorded. Each window is unique by destination, start, and end. New transport attempts record the configured receiver URL. Earlier attempts with an unknown destination aggregate under legacy-unknown. The worker checks for closed windows every five seconds when idle or between deliveries and processes at most ten per tick.
- **Metric rules.** Group finished observations by destination and UTC interval [start, end). Use attempt count, failed attempts divided by observed attempts, timeouts divided by observed attempts, nearest-rank P95 duration, and attempts numbered above one divided by observed attempts. Count abandoned attempts separately. Empty windows store missing rates and P95. Sparse windows with fewer than five observations store rates and leave P95 missing. An upsert refreshes the same row if a completed attempt arrives late.
- **Dataset evidence.** Ran .venv/Scripts/python.exe -m source.generate_dataset --seed 42. It generated 72 normal training windows, 180 validation windows, and 180 held-out test windows under datasets/generated. Runs and random streams are separate by split. The validation and test splits cover normal, high-latency success, failure spikes, timeout spikes, and combined behaviour. Labels are separate from the five ordered features and join by run_id and window_start. Repeating the seed produced byte-identical exports in tests.
- **Automated evidence.** Alembic upgrade and schema checks passed in both EventGuard databases at 0005_metric_windows. Running .venv/Scripts/python.exe -m pytest -q gave 101 passed in 80.39 seconds. Tests checked hand-calculated formulas, timezone and minute boundaries, empty and sparse windows, late arrivals, no duplicate windows, bounded catch-up, the worker tick, and dataset separation.
- **Live periodic evidence.** Seeded known completed attempts in eventguard_test and ran the worker's usual periodic loop. Its first tick published four five-attempt windows. Normal recorded 0 percent errors and P95 250 ms. Failure spike recorded 60 percent errors, 20 percent retries, and P95 350 ms. Slow success recorded 0 percent errors and P95 2600 ms. Timeout spike recorded 40 percent errors, 40 percent timeouts, and P95 5300 ms. Test data was cleaned up.
- **Learning checkpoint.** Compare observed and abandoned attempts, explain half-open windows, and inspect the feature and label files. Isolation Forest remains Milestone 12.
- **Approval.** The student approved Milestone 11. Milestone 12 requires separate explicit approval.

## Milestone 12 — Isolation Forest and baseline evaluation

- **Date and status.** 10 December 2026. Verified. Milestone 11 was reviewed for credentials and unrelated files and committed locally as 07f1250.
- **Model and evaluation.** Isolation Forest fits once at worker startup in the background using the 72 seed-42 normal windows. It uses all five features in their fixed order. The 180 validation windows select the cutoff and baseline thresholds by maximum F1, with fewer false positives winning ties. The 180 held-out windows from 15 independent runs, including 108 anomalous windows, are used for final evaluation. Alerting uses the Isolation Forest score. The baseline is evaluated separately.
- **Configuration.** scikit-learn 1.9.1 and NumPy 2.5.5, 100 trees, max_samples auto (all 72 training rows), all five features, contamination auto, random_state 42, one fitting job. The decision score is score_samples minus the sklearn offset. Lower means more unusual. The validation cutoff is -0.03911712719232241, inclusive. Version if-3eed57f24e1005ca hashes the feature contract, dataset digests, model settings, libraries, and cutoff.
- **Storage and worker.** Migration 0006_anomaly_scores added metric_windows.revision, anomaly_scores, and anomaly_alerts. Only closed windows with at least five observed attempts and all features present are scored. A bounded batch of at most ten runs on the existing five-second telemetry tick. A failed model load or scoring error leaves delivery and aggregation available. The database keeps one score per window and model version and one alert per score. Changed features trigger a rescore on the existing row. A refreshed normal result deactivates its old alert and retains the first detection timestamp.
- **Automated evidence.** Alembic upgrade and schema checks succeeded in eventguard_dev and eventguard_test. Ran .venv/Scripts/python.exe -m pytest -q. All 110 tests passed in 107.50 seconds. Verified feature order, reproducibility, validation-only policy selection, open and sparse windows, refresh and deduplication, and model-unavailable operation. A real idle worker scored five seeded closed windows and skipped the four-attempt window. On restart the same version scored zero new rows and retained the original score IDs and alert times. The test records were cleaned up.
- **Held-out evidence.** Isolation Forest precision 0.836538, recall 0.805556, F1 0.820755, 87 true positives, 17 false positives, 21 missed windows. Baseline precision 0.990826, recall 1.0, F1 0.995392, 108 true positives, one false positive, zero missed windows. The baseline flags P95 at least 300 ms, error rate at least 30 percent, or timeout rate at least 30 percent. Both detected all 12 abnormal runs. Offline median detection delay was 60 seconds for both, with a 60 to 300 second range for Isolation Forest and 60 seconds for every baseline detection. The baseline performed better on this synthetic dataset. Isolation Forest detected six of 27 slow-success windows and all 27 in each of the other three fault categories. Reproduce with .venv/Scripts/python.exe -m backend.ml.evaluate. The generated report includes per-scenario results.
- **Live score example.** Normal -0.002887 and slow success 0.026731 were classified normal. Failure spike -0.120010, timeout spike -0.240075, and combined -0.250603 created active alerts. These are seeded synthetic window examples. Live delay can include time until the telemetry tick and model readiness.
- **Verification handoff.** Automated verification is complete. The pre-commit rerun passed all 110 tests in 97.38 seconds. Student-side manual verification is pending.
- **Approval.** The student approved Milestone 12. Milestone 13 requires separate explicit approval.

## Notes to carry into the Milestone 18 interview guide

### Delivery, duplicates and recovery

- Intake validates the source, event key, event type, and JSON payload. It commits the event before returning 202. A repeated source and key with matching content gets the existing ID. Changed type or payload gets 409. The SHA-256 payload fingerprint uses sorted JSON keys.
- The worker claims due work with a short PostgreSQL row lock and commits a STARTED attempt before sending HTTP. The 30-second lease has a unique token. Finalization checks the token, attempt number, and database time. The 10-second overall delivery deadline covers connect, send, read, and response validation, with 2-second connect and pool timeouts and 5-second read and write timeouts. An abandoned attempt counts toward the six-attempt budget and carries no observed HTTP outcome.
- Automatic retries apply to 429, 502, 503, 504, connection failures, and timeouts. HTTP 500 requires an opt-in. HTTP 400 and 409 are terminal. The six slots include the initial attempt and abandoned claims. Nominal waits are 1, 2, 4, 8, and 16 seconds, with uniform positive jitter up to 25 percent and a 30-second automatic cap. Use the later of the calculated wait and a valid Retry-After. A 45-second header stops automatic retries and preserves the manual not-before time. The database schedule survives restarts and leaves the worker free to deliver other due events.
- Receiver idempotency protects the business effect. The same source-scoped key travels on every send. A unique processed-event identity and unique order ID arbitrate concurrent writes. One transaction claims the key, writes the order, and saves the confirmation. A late failure rolls all three back. A timeout after commit can be followed by a second HTTP request and a single confirmed order.
- For a practical retry check, target a fresh payment with unavailable, then reset normal before the next attempt. Expect 503 then 200. Keep the outage active to see six attempts. Compare Retry-After values 30 and 45 in next_attempt_at and retry_not_before. For a duplicate check, send the same body and Idempotency-Key twice to /demo/receive, change only amount for a conflict, then restart the receiver and verify the original processed_at. For the combined recovery check, use post_commit_timeout on a fresh event and verify a timeout then 200 plus one order.

### Feature windows, model and evaluation

- Use half-open 60-second UTC windows by completion time and destination. The worker checks every five seconds when idle or between sends and limits aggregation and scoring to ten rows each per tick. Increment the revision only if the persisted window metrics change.
- The five ordered features are attempt count, error rate, timeout rate, P95 latency in milliseconds, and retry rate. With 20 observed attempts, four failures give 20 percent errors, two timeouts give 10 percent, and five attempts numbered above one give 25 percent retries. Sort durations and take rank ceil(0.95 times 20) = 19 for P95. If the nineteenth duration is 1900 ms, P95 is 1900 ms. Abandoned attempts have their own count. Empty windows have unavailable rates and P95. Fewer than five observed attempts gives no P95 or model score.
- Train on normal windows using only the five features. Select the threshold with separate labeled validation runs. Evaluate once with independent held-out runs. Precision is TP divided by TP plus FP, recall is TP divided by TP plus FN, and F1 is two times TP divided by two times TP plus FP plus FN. Measure offline delay from fault onset to the end of the first correctly flagged window. Report missed runs separately.
- Interview example for version if-3eed57f24e1005ca. A score of -0.12 is at or below -0.039117 and raises an alert. A score of -0.0029 stays normal. An alert marks an unusual observed window. A simpler rule performed better on this synthetic dataset.

### Manual scoring cases and inspection SQL

Start the intake and receiver on loopback ports 8000 and 8001, with EVENTGUARD_DEMO_FAULTS=1 on the receiver. Start the worker with .venv/Scripts/python.exe -m backend.worker.worker. Use Swagger or Postman to submit synthetic payments to POST /events. Set POST /demo/fault-mode before each targeted payment. Use fresh event keys and order IDs, keep scenarios in separate UTC minutes, and wait for each minute to close and the worker tick. Aim for at least five observed attempts per window.

| Case | Fault mode and signals to inspect |
| --- | --- |
| Normal | Reset normal and submit successful payments. Inspect low error and timeout rates and the classification. |
| Slow successful | Target payments with slow. P95 rises while error and timeout rates stay low. The forest may miss this pattern. |
| High errors | Target payments with bad_request. HTTP 400 raises the error rate. |
| Timeouts | Target payments with timeout. Timeouts count in both rates. Retries can land in a later window. |

Reset normal after the demonstration. Use eventguard_dev in pgAdmin and replace the sample UUID in the following queries.

~~~sql
SELECT status, attempt_count, next_attempt_at, retry_not_before, last_error
FROM public.events WHERE id = '<event_id>';

SELECT attempt_no, outcome, http_status, error_type,
       extract(epoch FROM (
           lead(started_at) OVER (ORDER BY attempt_no) - finished_at
       )) AS seconds_until_next_attempt
FROM public.delivery_attempts WHERE event_id = '<event_id>'
ORDER BY attempt_no;

SELECT
  (SELECT count(*) FROM public.delivery_attempts a WHERE a.event_id = e.id) AS attempts,
  (SELECT count(*) FROM receiver.processed_events p
   WHERE (p.source, p.event_key) = (e.source, e.event_key)) AS receipts,
  (SELECT count(*) FROM receiver.orders o
   WHERE (o.source, o.event_key) = (e.source, e.event_key)
     AND o.status = 'CONFIRMED') AS confirmed_orders
FROM public.events e WHERE e.id = '<event_id>';

SELECT w.window_start AT TIME ZONE 'UTC' AS utc_start, w.attempt_count,
       w.error_rate, w.timeout_rate, w.p95_latency_ms, w.retry_rate,
       w.abandoned_count, s.score, s.threshold, s.is_anomaly, s.model_version,
       s.evidence, a.active, a.first_detected_at
FROM public.metric_windows w
LEFT JOIN public.anomaly_scores s
  ON s.window_id = w.id AND s.window_revision = w.revision
LEFT JOIN public.anomaly_alerts a ON a.score_id = s.id
WHERE w.destination = 'http://127.0.0.1:8001/demo/receive'
ORDER BY w.window_start DESC
LIMIT 20;
~~~

## Milestone 13 — Phase 13A · Isolation Forest optimization

- **Verified on 11 December 2026.** The Milestone 12 suite passed 110 tests before local commit 51bbb95. Student-side Milestone 12 manual confirmation is pending. The complete Phase 13A suite passed 114 tests in 110.74 seconds. The additional tests check split independence, deterministic inputs and scoring, validation-only selection, the original cutoff and persistence across model versions.
- **What changed.** source/optimization_dataset.py implements independent synthetic traffic runs. backend/ml/optimization.py calibrates model candidates and evaluates a frozen selection. backend/ml/optimized_model.py and optimized_selection.json reconstruct and identify the chosen model. anomaly_model.py shares preprocessing across offline and live scoring. evaluate.py supports baseline calibration on a separate grid while retaining the original benchmark. worker.py loads the frozen Isolation Forest through the existing five-second telemetry loop. There is no schema migration or dependency change.
- **Selected model.** if-v2-d98e52d236ac428c uses 1000 normal windows, 128 trees, 256 samples per tree, all five features, identity preprocessing, seed 42 and cutoff -0.018367479674222253. The 72 validation fits compare three training sizes, four tree layouts, two preprocessing choices and three seeds. The selected family's validation F1 ranged from 92.61% to 93.56%. The original threshold was -0.03911712719232241.
- **Fresh holdout.** All detectors saw the same 384 windows from 32 independent synthetic runs. There were 192 anomalous windows. Timing covers generating the training matrix and fitting the model, then scoring 384 windows separately. Rule baselines have zero fit time. Their offline threshold search is separate.

| Detector | Accuracy | Precision | Recall | F1 | TP | TN | FP | FN | Median / max delay | Train / score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Original forest | 76.30% | 77.01% | 75.00% | 75.99% | 144 | 149 | 43 | 48 | 60 / 60 s | 0.285 s / 19.15 ms |
| Optimized forest | 94.53% | 90.52% | 99.48% | 94.79% | 191 | 172 | 20 | 1 | 60 / 60 s | 0.642 s / 27.07 ms |
| Original rules | 64.84% | 59.28% | 94.79% | 72.95% | 182 | 67 | 125 | 10 | 60 / 60 s | 0 / 0.190 ms |
| Recalibrated rules | 97.40% | 96.43% | 98.44% | 97.42% | 189 | 185 | 7 | 3 | 60 / 120 s | 0 / 0.153 ms |

Confusion matrices in [[TN, FP], [FN, TP]] order were [[149, 43], [48, 144]], [[172, 20], [1, 191]], [[67, 125], [10, 182]], and [[185, 7], [3, 189]] in row order. Offline delay covers detected runs only. The original forest missed six runs, original rules missed one, and both newly calibrated methods detected all 24 anomaly runs.

| Detector | Slow success | Failure spikes | Timeout spikes | Combined |
| --- | ---: | ---: | ---: | ---: |
| Original forest | 0 / 48 | 48 / 48 | 48 / 48 | 48 / 48 |
| Optimized forest | 47 / 48 | 48 / 48 | 48 / 48 | 48 / 48 |
| Original rules | 48 / 48 | 38 / 48 | 48 / 48 | 48 / 48 |
| Recalibrated rules | 48 / 48 | 47 / 48 | 46 / 48 | 48 / 48 |

- **Verdict.** The selected forest gained 18.80 F1 percentage points over the original forest, with 47 fewer misses and 23 fewer false positives. It exceeded the original fixed rules by 21.84 F1 points and remained 2.63 points below the recalibrated rules, outside the two-point near-baseline band. Against recalibrated rules it missed two fewer anomaly windows, produced 13 more false positives and cut maximum observed offline delay from 120 to 60 seconds. Synthetic runs from one generator cannot establish production accuracy. Future experiments can use independently collected local receiver traces and calibrate toward an explicit false-alert target on a new validation split.
- **Live worker verification.** A real worker process in eventguard_test scored five closed synthetic metric rows and skipped a sparse row and an empty row. The healthy row scored +0.087952 and produced no alert. Slow, failure, timeout and combined rows scored -0.064405, -0.208218, -0.325410 and -0.260480, each with an active alert. The combined row used [30, 0.20, 0.10, 2500, 0.10] in the feature order above. A fresh worker scored zero additional rows and preserved the same score and alert records, including the original-version history. The verification cleaned up its scoped fixtures.
- **Milestone 18 material.** [Phase 13A experiment, tree math, local demo and interview exercises](docs/milestone-13a.md) supplements the previous notes above. Phase 13B was approved and is now paused. Its read APIs will serve persisted event, attempt, metric and anomaly evidence. The planned manual retry API has a separate two-attempt allowance beyond the six automatic attempts, preserves the stable key and history, and must atomically enforce eligibility and retry_not_before.

## Milestone 13 — Phase 13B paused during worker recovery

- The monitoring endpoints, local manual retry endpoint, attempt metadata migration and API tests are in the working tree. Phase 13B completion and its manual walkthrough are pending.
- On 11 December 2026, PostgreSQL logged undefined-column errors for events.manual_retry_count during polling and delivery_attempts.is_manual during aggregation. The worker was running code that expected the new schema before eventguard_dev reached 0007_manual_retry. The additive migration resolved the mismatch. A worker using this checkout now stops with migration guidance on an undefined table or column and continues polling after transient database failures. Upgrade the target EventGuard database before starting a worker with newly migrated models.
- The existing ml-v2-normal batch finished at 01:20 IST. All 20 events had one successful HTTP 200 attempt, one receiver receipt and one confirmed order each. The repaired worker completed aggregation and scoring. PostgreSQL stored a 20-attempt metric window with zero errors and timeouts and P95 of 932 ms. Model if-v2-d98e52d236ac428c assigned -0.074362 against -0.018367 and stored an active alert. This normal demo batch is a false positive. Five active alerts for this model version had consistent scores and evidence.
- The full regression rerun passed 131 tests in 90.99 seconds. New regressions cover undefined-column failures during delivery, aggregation and scoring, and continued polling after a transient PostgreSQL connection failure.

## Milestone 13 — Phase 13A live verification completed

- **11 December 2026 IST.** Used the actual local intake, receiver, worker and eventguard_dev. Submitted 60 new synthetic payments through HTTP and verified 69 recorded attempts. Inspected the 20 prior normal and five prior slow payments. All existing records were preserved. Phase 13B remains paused.
- **Results.** The six fresh slow payments returned HTTP 200 and produced an alert at P95 2747 ms. Seven HTTP 400 attempts failed with zero retries and produced an alert. The timeout window had seven timeouts and five successful retries, 58.33% timeout rate, and an alert. The combined window had 50% errors, 25% timeouts and an alert. Exponential schedules of 1.080, 2.166 and 4.474 seconds were verified on the first timed-out payment. All nine timed-out sends that were retried respected their due time.
- **Model findings.** Four of four eligible abnormal windows were true positives. All three repeated normal windows were false positives, as was the prior normal window. The original five slow attempts spanned two windows with two and three observations. Both windows were ineligible. Live normal windows had P95 of 774–932 ms, above the 518.05 ms training 95th percentile. The frozen threshold and model were retained.
- **Restart.** Two fresh worker runs wrote zero additional scores and preserved the eight eligible windows' score and alert identities and timestamps. The receiver was reset to normal. [Practical verification, results, SQL and interview notes](docs/milestone-13a-live.md).

## Milestone 13 — Phase 13B Part 1 live calibration and deployment decision

- **11 December 2026 IST.** Profiled the existing delivery path. Fresh HTTPX client setup had a 336.95 ms median, versus 21.55 ms for a fresh-client replay POST after setup and 5.10 ms for warmed confirmation SQL and rollback. The healthy local P95 shift is established for the current path. The available measurements do not locate every source of its latency.
- **Independent experiment.** Collected six normal training runs, seven validation runs and seven fresh test runs through the real API, worker and receiver in eventguard_dev. PostgreSQL recorded 280 payments and 297 attempts, including 261 delivered payments with one receipt and confirmed order each. Every run had at least five observed attempts in its own closed minute. Archived one frozen candidate after 22 unique fits. No candidate met all validation safeguards.
- **Deployment decision.** Experimental if-v3-bc765b03f68bd9db used 1,000 synthetic windows and six repeated live windows (1,144 training rows), 64 trees, 64 samples per tree and cutoff -0.07979554929737498. On the same live holdout it improved F1 from 72.73% to 85.71% and eliminated three false positives, while recall fell from 100% to 75% and it missed the slow-success run. Synthetic F1 fell from 94.32% to 83.43%, with zero of 48 synthetic slow successes detected. The fairly calibrated baseline reached 100% live F1 and 94.96% synthetic F1. The worker retains if-v2-d98e52d236ac428c at -0.018367479674222253. The schema remains at 0007_manual_retry and the receiver was reset to normal.
- **Milestone 18 material.** [Calibration commands, results, profiling, and interview notes](docs/milestone-13b-calibration.md) and [frozen candidate](docs/milestone-13b-candidate.json). Part 2 monitoring and manual retry completion awaits explicit approval. Milestone 14 is pending.
- **Regression and live persistence.** The full suite passed 135 tests in 124.12 seconds, with one Starlette test-client deprecation warning. The worker still loads Phase 13A, and the 20 new metric windows each have one score under that version. No candidate scores or alerts were written.

## Milestone 13 — Verified complete

- **11 December 2026 IST.** Replaced per-attempt HTTPX construction in the worker with one lazily initialized client and one persistent async event loop. The measured delivery timer still includes cold client setup, pool acquisition, network and response handling. The bounded deadlines, lease handling, retry policy, idempotency and loopback security remain in effect. A real-socket regression verified reuse, timeout recovery, cookie isolation and shutdown cleanup.
- **Paired performance check.** Eight replay requests created eight clients before and one after, with median delivery 693.15 to 19.16 ms. Independent matched payment cohorts each submitted 91 events and recorded 99 attempts. Normal HTTP 200 median fell from 723 to 24 ms and the three normal P95s fell from 761–816 to 27–36 ms. The 979 ms cold first attempt remained recorded.
- **Frozen Isolation Forest.** Kept if-v2-d98e52d236ac428c and cutoff -0.018367479674222253. Normal false positives fell from three to zero in the paired live sample. All four fault scenarios remained detected, including the seven slow successes at 2066 ms P95. F1 rose from 72.73% to 100% and recall stayed at 100%. These results cover seven local windows in each cohort. The rejected candidate and Phase 13A historical evidence were preserved.
- **Monitoring and manual retry.** Verified the four read endpoints and local manual retry against actual services. Seven new metric windows, four active benchmark alerts and 30 historical Phase 13A alerts were visible. A 35-second Retry-After hold returned 409. Concurrent manual retry requests produced 202 and 409; the manual send succeeded after the hold and a receiver replay left one order. The separate persistent failure stopped after six automatic and two manual attempts and rejected a ninth. Both databases report 0007_manual_retry and no Alembic drift. The receiver was reset to normal.
- **Regression and handoff.** The full suite passed 136 tests in 126.29 seconds with one Starlette test-client deprecation warning. [Milestone 13 measurements, API walkthrough, SQL and interview practice](docs/milestone-13-completion.md) preserve the evidence for Milestone 18. Milestone 14 awaits approval.

## Milestone 14 — Premium React monitoring dashboard verified

- **11 December 2026 IST.** Reviewed the 34-file Milestone 13 change set for secrets and scope, reran the backend suite, and committed it locally as 7d2661c. The dashboard adds a standalone React / Vite frontend. Backend code, PostgreSQL schema, model, retry engine and response contracts retain the committed baseline.
- **Delivery.** Implemented Overview, Events, Metrics and Anomaly Alerts with independent mock data, stateful filters, paging, event and anomaly drawers, synthetic payload preview, timeline, mock retry confirmation and accessible notifications. All five metric charts keep null observations as gaps and label timestamps in UTC. The model card labels historical evaluation and the small live sample.
- **Visual behavior.** Added the EventGuard shield favicon, responsive sidebar and mobile drawer, navy tokens, SVG charts and the emerald Canvas cursor. The cursor follows a fine pointer, responds to interactions, stops drawing when idle, restores native pointer behavior where appropriate and honors reduced motion.
- **Verification.** Five frontend tests passed. Vite production build succeeded (267.44 kB JS, 83.20 kB gzip). Real Chrome passed desktop, tablet and phone checks with zero console warnings or errors and zero requests to FastAPI. Chrome frame-interval P95 was 16.8 ms with the cursor off and 17.4 ms on, using 110 frames per condition. The final backend run passed 136 tests in 136.51 seconds with one existing Starlette deprecation warning.
- **Handoff.** [Implementation and verification guide](docs/milestone-14.md) links ten screenshots and a short Chrome recording, records the component hierarchy and future FastAPI seam, and preserves interview questions and a practice task. Milestone 15 awaits explicit approval.
- **Visual refinement.** After reviewing the supplied reference, enlarged the Overview header, added EventGuard's own shield-centered topology and persistent workspace dots, and replaced pointer-following particles with distance-faded links to fixed SVG nodes. Six frontend tests and the production build passed. Chrome verified real node endpoints as the cursor moved and refreshed all ten screenshots and the recording. This work stays within Milestone 14.
- **Alert interaction refinement.** Made each mock alert card a full keyboard-accessible control for its own evidence drawer. Chrome verified all six alerts, exact timestamps and model values, keyboard focus, interactive scale and phone behavior, plus the existing dashboard interactions. Six frontend tests and the build passed. Milestone 15 remains pending approval.

- **Compact layout and interaction refinement.** Removed the Overview hero and moved the current UTC date to the shared topbar, with the mock label in the sidebar. Event table rows and recent items open their matching drawers. Event ID copy remains independent, and ineligible mock retries show a muted control with the specific reason. Fixed phone overflow caused by the table's visually hidden heading escaping its scroll container.
- **Verification.** Six frontend tests and the Vite production build passed. Chrome passed 14 check groups covering all four pages, all six alert drawers, all three Overview alerts, row clicks, keyboard activation, selection, copy, retry, cursor overlays and responsive layouts. The touch checks covered both detail drawers and 320 px topbar alignment. Updated screenshots and [verification notes](docs/milestone-14.md#compact-layout-and-interaction-verification) are available for Milestone 18. Monitoring and retry still use mock data. Milestone 15 awaits explicit approval.
- **Trailing cursor refinement.** Replaced the connected cursor with a small sage dot and thin trailing ring on the dashboard and sign-in. The background particle drift remains independent. Five frontend tests and the production build passed. Chrome passed all 14 check groups, including ring movement, absence of lines, button clicks and reduced motion.

- **Sign-in navigation.** Fresh sign-in replaces the current route with Overview and mounts a fresh dashboard with a short fade-in. Refresh during a valid session restores the existing route. Five frontend tests, five authentication tests, the Vite build and 14 Chrome check groups passed. Chrome exercised protected deep links, logout, the expiry timer with an open retry modal and re-login. [Details and commands](docs/milestone-14.md#sign-in-navigation).

- **Authentication and account refinement.** Added a one-hour idle deadline and eight-hour absolute limit to the local JWT session, with throttled renewal, distinct two-minute warnings and an Admin account card. The model, worker and database were outside this change. Verified 144 backend tests, five frontend tests, the production build and all 15 Chrome check groups against actual APIs. The controlled run exercised Continue before the absolute cap, expired renewal rejection, browser refresh and account tooltip/mobile behavior. [Session design, verification and captures](docs/milestone-14.md#idle-and-absolute-session-expiry). Milestone 15 awaits approval.


## Milestone 15 — Live frontend and backend integration verified

- The student manually verified the FastAPI endpoints, wired the Vite proxies, wrote the initial Fetch service, and fetched filtered events from React. Milestone 14 was separately audited and committed as 83d936d. The three partial integration paths were excluded.
- The dashboard now reads real PostgreSQL events, attempt details, metric windows, alerts and summary counts through authenticated FastAPI endpoints. A live retry sends the expected attempt count and follows actual worker execution. Metric series use the configured receiver and preserve missing observations. The payment source can still submit without a dashboard session.
- Chrome and PostgreSQL verified 11 fresh synthetic events and 20 delivery attempts. Automatic recovery recorded 503 then 200. A persistent failure stopped after six automatic attempts and two additional manual attempts. Concurrent retries returned 202 and 409. A Retry-After hold blocked early retry and the later manual delivery succeeded. Duplicate replay preserved one order.
- The real slow-success window contained six HTTP 200 attempts at 2055 ms P95. The frozen model scored it -0.09094238677658162 and stored an active alert 4.096 seconds after window closure. The worker, deployed model and retry policy were outside the code changes.
- The complete backend suite passed 145 tests with the existing Starlette warning. The frontend passed ten tests and the production build. Chrome passed all ten live scenario groups and the four-route desktop, tablet and phone smoke checks. The receiver was reset to normal. [Commands, screenshots, evidence and interview practice](docs/milestone-15.md). Milestone 16 awaits explicit approval.


## Milestone 16 — Integration, reliability and performance verified

- Milestone 15 was audited and committed as 15a8a6c. This milestone added isolated verification runners, a repeatable local workload and SVG analysis, with no application, schema, or detector changes.
- The fresh development experiment accepted 183 payments, completed 165 deliveries and stored 18 expected terminal failures across 197 attempts. All 132 normal workload payments delivered on their first attempt. Both 40-payment bursts peaked at 40 outstanding events, while a mixed test delivered 20 healthy payments before a waiting 429 retry was due.
- Isolated PostgreSQL and HTTP verification exercised automatic recovery, the six-attempt cap, jitter and both Retry-After formats, concurrent manual retry, atomic rollback, duplicate replay and post-commit worker restart. Recovery wrote an abandoned attempt and retained one business effect. An isolated restart retained the same anomaly score and alert IDs.
- The frozen forest and threshold rules tied on 14 eligible live windows (8 TP, 6 TN, zero FP/FN). One sparse window stayed unscored. Observed forest alert delay was 2.431 seconds median after closure and 61.247 seconds median after fault onset. In the separate matched pooling benchmark, delivery median was 416.23 ms fresh versus 36.16 ms pooled.
- The complete suites passed 145 backend and 10 frontend tests, and Vite built. Chrome passed ten live scenario groups, responsive and session-clock checks, a physical FastAPI restart and an exact SQL/API/Overview count comparison. Both databases are at Alembic head. The receiver was reset to normal and only the scoped isolated records were removed. [Guide, raw results, charts and reproduction](docs/milestone-16.md). Milestone 17 awaits explicit approval.


## Milestone 17 — Pre-installation configuration checkpoint

- Milestone 16 was audited and committed locally as 2d44674. Added local Compose with a shared Python image, multi-stage Nginx frontend, one-time Alembic service, private receiver and PostgreSQL, and a dedicated eventguard_docker named volume. Only the frontend is configured to publish 127.0.0.1:8080. The native Windows workflow remains available.
- Standalone Compose v2.40.3 accepted the configuration. The Linux Python dependency pins resolved, the four base tags were verified, the model metadata stayed frozen, and the scripts passed syntax checks. Native verification passed 149 backend tests, ten frontend tests, both Vite builds and an actual Chrome walkthrough. Both native databases remain at Alembic head.
- Docker Desktop and the Engine are unavailable on this host. Compose build and inventory reported a missing Engine pipe. Container build, startup, model and worker runtime, end-to-end browser, volume persistence and resource verification are pending. The [Docker guide](docs/milestone-17.md) records the manual Windows prerequisite and the container verification runner. Milestone 18 has not started.

- **Dashboard timezone display.** Added an IST-default UTC/IST selector across Overview, Events, Metrics and Anomaly Alerts. The complete frontend suite passed 14 tests. Chrome passed the four-page desktop, tablet and phone checks in native development and production preview, including persistence, zero switch-triggered requests and stable countdowns. Both production build configurations passed. [Implementation, test commands and screenshots](docs/timezone.md). Docker runtime verification remains pending.

- **Manual verification guide.** Preserved the original receiver HTTP 422 as a terminal example and verified that the persisted payment payload lacked its required status. A corrected live event delivered on its first attempt and stored one order and receipt. Six additional slow HTTP 200 deliveries in one eligible window produced a 2098 ms P95 and an active alert. All 91 targeted tests passed, and all eight guide queries ran read-only. [Twelve Swagger scenarios, PowerShell, pgAdmin queries and interview notes](docs/manual-testing-guide.md). Docker runtime remains pending.

## Milestone 17B — Testing Lab verified locally

- Added an explicitly enabled fifth dashboard page with twelve demonstration groups. The authenticated runner submits real synthetic payments through existing intake and observes PostgreSQL, worker, receiver, retry, metrics, and anomaly evidence. Receiver faults apply to one identity with short ownership and expiry. Cancellation releases the owned fault and preserves accepted events.
- Chrome verified all **30 subtests** and all five pages at desktop, tablet, and phone widths. This includes 202/409 concurrent reservations, the six plus two attempt budget and rejected ninth request, real rollback, healthy traffic during a stored retry wait, and all four model-window eligibility cases. The isolated external worker interruption recorded an abandoned attempt, then HTTP 200 with one order and one receipt. The website has no process-control access.
- A six-payment timeout preflight ran out of time before submitting its sixth payment. The verified five-payment default produced an eligible window with 11 observed attempts and a real alert. All four controlled anomaly patterns scored anomalous. The eligible healthy window scored normal and empty/sparse windows stayed unscored. Reconciled **64 terminal events and eight stored windows** with read-only SQL. The original HTTP 422 record was unchanged and the receiver was restored to normal.
- The full backend suite passed **159 tests** with the existing Starlette warning. The final focused backend suite passed **10 tests**, the frontend passed **16 tests**, and both Vite production build configurations succeeded. Chrome also verified local authentication, simulated API outage and refresh, controlled session expiry, and the timezone display.
- [Architecture, startup, and evidence](docs/testing-lab.md) · [Twelve interview walkthroughs and media](docs/interview-demos/00_README.md). Docker proxy and secret scope received static checks. Actual Docker Desktop and Engine execution remains pending. Milestone 18 has not started.

- **Generated event cards.** Separated the payment key, status and drawer action from delivery facts. Moved full identifiers into an expandable row. Chrome verified the correct drawer, keyboard controls, full IDs and timeline at 1440 px and 320 px. All 16 frontend tests and the production build passed.

## Milestone 17 — Docker runtime verified and complete

- Verified Docker Desktop 4.102.0, Engine 29.10.1, Compose v5.8.1, linux/amd64 and the desktop-linux context. The owner’s localhost stack had five healthy services and Alembic 0007_manual_retry. Read-only checks matched the historical HTTP 503 to 200 recovery, post-commit timeout with one order and one receipt, and the slow-success alert with 2028 ms P95 and 1291.869 ms detection delay.
- Actual Chrome on isolated Docker projects passed all 12 Testing Lab groups and all 30 subtests. Independently verified login and 401/403 rejection, five dashboard pages, IST/UTC, physical backend outage and recovery, worker crash recovery and exact database identity preservation across down/up. The replay kept 10 events, 13 attempts, 10 orders, 10 receipts and the original window and alert. The audit projects were stopped and their volumes retained.
- Refresh already fetched data and advanced its timestamp. Added explicit loading, success and failure feedback and wired Lab into that lifecycle. Verified in Docker and native Chrome, and loaded the rebuilt frontend at 8080. The local receiver is normal. The lab’s run summary is temporary memory and can display Interrupted for a completed run after restart. A new run clears the warning, while PostgreSQL records remain visible.
- The final backend suite passed 159 tests with one existing deprecation warning after isolating scoring fixtures from preserved test history. The frontend passed 16 tests. Native and Docker frontend production builds passed. Git and actual build-context exclusions for local credentials and standard backups passed.
- [Docker commands, verification, resource measurements, screenshots and interview notes](docs/milestone-17.md#windows-docker-runtime-audit--12-december-2026). Milestone 18 awaits explicit approval.

## Milestone 17C — HMAC webhook signature verification complete

- Milestone 17 was audited and committed separately as 87a61b7 after restoring the Testing Lab route registration. Milestone 17C was recorded in its own local commit with the HMAC implementation and verification evidence. Milestone 17D awaits plan approval.
- Intake now verifies a single timestamp header and single versioned HMAC-SHA256 header over the exact raw bytes before FastAPI validation or PostgreSQL session creation. The default inclusive window is 300 seconds old and 30 seconds ahead. Missing, ambiguous, expired and modified requests return 401. Existing authenticated envelope validation, durable intake, duplicate handling and conflict semantics still apply.
- The entire backend passed 184 tests with one existing Starlette warning. The frontend passed 16 tests and production build. Docker built both images. Chrome verified all 13 groups and all 39 subtests, including worker crash recovery, existing anomaly windows and nine HMAC cases. Read-only SQL verified zero rows for rejected security cases and one event, attempt, order and receipt for the accepted identities.
- The actual Docker gateway rejected duplicate signature and timestamp headers and returned 401 for unsigned or incorrectly signed malformed JSON. Correctly signed malformed JSON returned the existing 422 in native Uvicorn and Docker. The owner stack on 8080 uses HMAC and retained the original volume and all sampled identities. Signing keys and backups passed Git and BuildKit exclusions. Existing credentials were preserved, receivers reported normal, and the isolated audit volumes were retained.
- [Protocol, startup, tests and interview explanation](docs/milestone-17c-hmac.md) · [Testing Lab group 13 and SQL evidence](docs/interview-demos/13_webhook_security.md). Milestone 18 awaits explicit approval.

## Milestone 17D — Durable Circuit Breaker verified

- PostgreSQL now persists destination-level circuit state. The running application uses three qualifying failures, a 30-second cooldown and one recovery probe. The gate runs before creating an attempt, preserves retry schedules and budgets, and fences stale circuit updates by generation. No production dependencies or public destination settings were added.
- The complete backend suite passed **199 tests** with one existing warning. The frontend passed **16 tests** and the production build. Both Docker images built. Chrome passed **49 cases across all 14 Testing Lab groups** across the default and explicitly isolated legacy profiles. Two corrected evidence assertions passed on fresh reruns after the original checks counted preliminary neutral outcomes in their outage cohort.
- Two real workers made one half-open probe. The default profile recorded six automatic and two manual attempts with cooldown pauses of 30.60–30.88 seconds, then rejected the ninth reservation. An abandoned probe recovered without duplicate business effects. An actual backend restart preserved OPEN state and the next probe time while the in-memory Lab run became unavailable.
- The paired Docker comparison measured 40 versus 11 attempts, 32 versus three failures, and eight deliveries in both arms. The gated batch finished 11.29 seconds later. The frozen ML model and the five metrics continue to use observed delivery attempts.
- Native and original Docker databases were upgraded additively to `0008_destination_circuits`. Existing records, secrets and named volumes were preserved. The original stack on port 8080 runs the default settings and the receiver is normal. Milestone 17D awaits explicit commit approval. Milestone 18 has not started.
- [Architecture, startup, comparison, and SQL evidence](docs/milestone-17d-circuit-breaker.md) · [Interview demo 14](docs/interview-demos/14_circuit_breaker.md).

## Milestone 19 — Northflank implementation verified locally

- Added a cloud-only two-service deployment path and separate read-only recruiter routes. Existing native and local Compose workflows remain available.
- Verified 201 backend tests, 16 frontend tests, both cloud Docker builds and the local Chrome recruiter flow. The capped TLS PostgreSQL preview proved seeded anomaly evidence and preserved event IDs after Docker restarted the supervised core.
- Northflank account-level cost and application plan verification, release approval, and external HTTPS verification are pending. [Deployment guide and local evidence](docs/milestone-19-cloud-deployment.md).
- The extended capped rehearsal returned HTTP 200 for 587 concurrent-client recruiter reads, rejected invalid PostgreSQL TLS identity, and preserved 16 event IDs across restart. [Extended local evidence](docs/milestone-19-extended-check.json).
- A repeat rehearsal at 0.1 vCPU and 256 MiB for the web service passed 490 recruiter reads. Its peak memory was 7.80 MiB. No hard zero-charge Sandbox policy was verified from public documentation, so provisioning remains blocked pending billing confirmation and explicit release approval. [Smaller web plan evidence](docs/milestone-19-small-web-check.json).

## Milestone 19 — Public Recruiter Testing Lab verified locally

- Added no-login Lab navigation and all 14 groups with 49 recorded scenarios. Recruiter calculations reuse retry, metrics and HMAC code with fixed examples. Virtual retry timing stays in the browser. The shared operator Lab remains authenticated.
- Verified 204 backend tests, 20 frontend tests, both cloud Docker builds, Vite, and Chrome desktop and mobile. The capped public gateway rejected excess traffic and protected writes. Public scenarios left the audit database and receiver state unchanged. Private operator Lab access passed.
- Across the capped rehearsal, core peaked at 326.62 MiB and web at 7.88 MiB with zero OOM kills. Docker restarted the supervised core and all 16 signed synthetic event IDs remained. The live enhancement awaits release approval and hosted verification.
- [Deployment guide and exact release steps](docs/milestone-19-cloud-deployment.md#public-recruiter-testing-lab) · [Raw audit measurements](docs/milestone-19-recruiter-lab-check.json).

## Milestone 19 — Public Testing Lab direct evidence and dashboard synchronization verified locally

- **15 December 2026 IST.** Removed the `Recorded EventGuard run` replay-step panel and step controls from `RecruiterLab.jsx` and `recruiter-lab.js`; public scenario executions now display the final `Scenario execution result`, `Run totals`, `Generated events`, `Destination metric window`, `Expected versus observed` checks, and `HTTP evidence` immediately while preserving archived, simulated, and live calculation distinctions.
- **Session-isolated dashboard integration.** Added `frontend/src/data/demo-session.js` and lifted bounded session state (`MAX_SESSION_RUNS = 40`) into `App.jsx` so public Testing Lab runs dynamically synchronize across `Overview`, `Events` (including `EventDetail` timeline, destination, failure reason, and technical evidence), `Metrics` (honoring `MIN_ATTEMPTS = 5`, sparse/empty windows, and `ABANDONED` rules), and `Anomaly Alerts` (displaying Isolation Forest alerts only when stored model conditions are met, with associated execution evidence). Added `Reset session demo` without touching PostgreSQL.
- **Security and cloud cost boundary.** Public routes remain read-only (`GET` + `/api/lab-calculation/*` only); no backend write routes, private operator endpoints, or extra cloud processes/dependencies were added.
- **Local verification.** Verified 23 frontend tests, Vite production build, 204 backend tests, local `northflank-core` and `northflank-web` Docker builds, and `scripts.verify_northflank_local --recruiter-lab --extended` (all 14 groups and 49 scenarios in Chrome desktop and 390 px mobile, dynamic dashboard sync, tab isolation, reload reset, 697 concurrent public reads at 310.36 ms P95, 4/20 burst rate-limit checks, TLS verification, private operator login, and worker restart preserving 16 seeded events). Local deployment only; Northflank rollout remains held pending user approval.

## Milestone 19 — Load, security and live verification (18 December 2026)

- **Passed:** 205 backend tests, 23 frontend tests, production build, all 14 Testing Lab groups and 49 scenarios in local and hosted Chrome.
- **Cloud-sized local rehearsal:** 750 concurrent monitoring reads, all HTTP 200; P95 297.62 ms. Core peaked at 327.71 MiB out of 512 MiB, with no OOM kills. All 16 synthetic event IDs persisted after worker restart. Public write rejection, TLS verification and rate-limit recovery passed.
- **Additional local preview:** 310 HTTP 200 monitoring reads across 1, 5, 10 and 15 requests per second, with zero unexpected errors. This preview uses higher CPU allowances than the cloud services.
- **Security and cost:** npm production audit and 34 pinned Python package queries returned no known vulnerability records. Hosted HTTPS and private endpoint boundaries passed. Northflank reported USD 0.00 metered usage before and after checks; no cloud load, builds or configuration changes were made. Public response-header hardening and CPU throttling are follow-up findings.
- [Full report and reproducible evidence](docs/milestone-19-test-report/EventGuard-Test-Report.md).

## Milestone 19 — Optional recruiter visitor analytics (local verification)

- Added an optional runtime-configured GoatCounter integration for HTTPS recruiter sessions. The public site code is validated before it reaches the browser; private operator sessions and unconfigured local sessions do not load the analytics script.
- Verified 25 frontend tests, Vite production build, local Web Docker build, and three capped gateway startup checks (configured, missing and invalid site code). Hosted activation remains pending the account's public site code and the Web-only rollout billing check.
- [Analytics activation and privacy details](docs/milestone-19-cloud-deployment.md#optional-public-visitor-analytics).
- **Hosted activation verified:** 18 December 2026. Web release `9c98c86` deployed from successful build `bold-geese-124`; actual Chrome received HTTP 200 from the GoatCounter script and counting endpoint. Private listener remained tracking-disabled. Core and database were preserved, and final metered spend was USD 0.00 (meter refresh delay applies). [Activation evidence](docs/milestone-19-cloud-deployment.md#hosted-analytics-activation--18-december-2026).

## Milestone 19 — Cloudflare visitor analytics replacement (local verification)

- GoatCounter was removed from the planned frontend release after the operator saw zero recorded visits and preferred a clearer dashboard. The replacement has optional Cloudflare Web Analytics configuration, public HTTPS recruiter-only tracking, and no additional Northflank resources.
- Verified 25 frontend tests, isolated production Web build and all three gateway configuration/health checks. Hosted activation remains pending the public beacon site token and billing review. [Deployment documentation](docs/milestone-19-cloud-deployment.md#replacement-with-cloudflare-web-analytics--local-verification).

## Milestone 20 — Local webhook processing

- Added configurable local workers, transaction-aware PostgreSQL wake-ups, an ordered due-work index and bounded worker pools. Single-worker default retained.
- With four workers, 1,000 signed events completed in 15.00 s and 5,000 in 75.35 s. All expected orders were present once. Original single-worker runs took 54.47 s and 289.31 s.
- [Method, results and limitations](docs/milestone-20.md). 209 Python tests passed. One legacy ML version test failed identically on the starting commit. No cloud rollout. Awaiting review.

## Milestone 20.1 — Local automatic workers

- Optional 1–4 workers with a smaller configurable maximum, resource and receiver checks, gradual startup and cooperative retirement after lower demand.
- Signed local batches delivered 1,000 in 18.01 s and 5,000 in 76.48 s with one matching order per event. Observed four workers returning to one. See [results and controls](docs/milestone-20.1.md).
- All 49 focused tests passed. Full Python suite had 226 passes and the existing legacy model version mismatch. No hosted deployment. Awaiting review.

### Important final report decision • Milestone 20.1

Use four fixed workers locally for faster batch completion. Keep automatic scaling optional and the cloud limit at one. Include [both performance tables and the resource trade-off](docs/final-report-performance.md) in the final report.

Verified four default worker starts and five signed deliveries with five matching orders on local PostgreSQL. The Python suite passed 230 tests with one known legacy ML version failure. No hosted changes.

## Milestone 21 — Live operator dashboard

- Added authenticated SSE, shared snapshots by operator and view, reconnection and fallback polling. Verified automatic delivery updates, recovery and a normal Lab run in local Chromium.
- All 100, 500 and 1,000 local streams received a simulated change in separate single-session trials. [Performance evidence and constraints](docs/milestone-21.md).
- 235 Python tests passed with the known legacy ML version failure. All 27 frontend tests and the build passed. Local only. Awaiting review.
- [Final report — live dashboard](docs/final-report-performance.md#how-the-dashboard-receives-live-updates) includes the payment sequence, shared reads, recovery and local SSE measurements.

## Milestone 22 — System stability and overload protection

- Kept four fixed local workers. Added worker health reporting, graceful shutdown, separate request limits, bounded webhook uploads and proxy settings for live streams.
- Verified overload and retry, one slow delivery during shutdown and 1,000 shared dashboard connections through local Nginx. [Evidence and limitations](docs/milestone-22.md).
- All 12 new stability checks passed. Backend total 247 passed and one known legacy model version failure. All 27 frontend tests and build passed. Docker and 15,000-user capacity remain unverified. Local only. Awaiting review.

### Post-Milestone 22 — Local dashboard simplification

Removed the local Nginx service and kept the isolated Northflank setup. Verified login, live updates, duplicate handling and four workers on native PostgreSQL. All 1,000 shared streams received a simulated change. Docker verification and the legacy ML version mismatch remain open. [Details and rollback](docs/direct-local-web.md).

### Milestone 23 — Local load testing completed with a failed capacity target

- Verified 15,000 payments with one viewer and 1,000 payments with 1,000 shared streams. All 15,000 streams saw one payment, with a delay.
- Combined 15,000 × 15,000 stopped on two HTTP read errors. Investigation remains open. All 23 focused checks passed. [Evidence](docs/milestone-23.md). Awaiting review.

### Milestone 23 follow-up — Combined retest completed locally

- Four fixed workers. Sequential 1,000-event tests averaged 38% less delivery time. All 144 targeted checks passed.
- The 15,000 × 15,000 shared-stream test finished once. The remaining 488 long stream gaps and real browser fallback need further validation. [Retest report](docs/milestone-23-tuning.md). Awaiting review.

### Milestone 23 validation — Local testing complete, production readiness open

- Second 15,000 × 15,000 shared overview run completed. Verified one Chromium fallback/reconnect scenario and a worker crash after receiver commit.
- High fallback pressure left incomplete dashboard reads. 260 Python checks passed, one historical model check failed. 27 frontend checks and build passed. [Evidence](docs/milestone-23-validation.md). No live deployment.

### Milestone 23 follow-up — Dashboard fallback and ML reproducibility

- Implemented randomized polling and capped exponential backoff. In two local tests all 258 simulated overviews recovered within three rounds. The five-second fixed control recovered 210 within six. Chromium confirmed increasing delays, reset after success and automatic return to Live.
- Stabilized the historical model ID for tiny rounding differences without changing scoring. All 262 Python and 29 frontend tests passed. The frontend build passed.
- Still open after one minute of continuous fallback. 36/258 never refreshed and 63/258 succeeded on their last attempt. All 100 webhooks were delivered. [Evidence](docs/milestone-23-polling.md). No deployment.

### Milestone 23 follow-up — Private overview aggregation

- Replaced five private overview requests with one, sharing overlapping reads within an account and destination. Both one-minute outage tests finished with 258/258 successful last refreshes, up from 63/258. Temporary HTTP 503 responses occurred in one run. All 100 payments per run were delivered.
- Chromium confirmed fallback, recovery and backoff. [Evidence and remaining limits](docs/milestone-23-aggregation.md). Local only. Independent accounts and production capacity remain unverified.

### Milestone 23 — Local 15,000-request validation

- 265 Python and 30 frontend tests passed. The frontend build and browser recovery passed. One viewer and the isolated shared-view repeat each observed 15,000 delivered payments with matching orders and receipts. The first combined attempt timed out before intake. In the repeat, 4,650 shared connections had gaps over 20 seconds.
- The distinct-view and fallback targets failed. 64 of 15,000 different filters received live data. Only 221 dashboards had a successful final read in the one-minute distinct-filter outage, and 88 when payment intake started at the same time. Actual independent accounts are unsupported. [Evidence and limitations](docs/milestone-23-scale.md). No production code, hosting or service limits changed.

### Milestone 23 — Local retest after sharing overview data

- All 15,000 filtered streams opened. All 15,000 shared viewers saw the final count without gaps over 20 seconds. All three payment runs matched 15,000 orders and receipts each. 267 Python tests, 30 frontend tests, the build and browser recovery passed.
- Fallback reads still queued for up to a 19.772-second 95th percentile under combined load. Keep production readiness open. [Retest and scope](docs/milestone-23-retest.md).

### Milestone 24 — Failure simulation and load testing

- [Local benchmark results](BENCHMARKS.md) include full-ramp crash recovery, duplicate races, 1,000 flaky deliveries, database and circuit recovery, and two 30-minute Locust runs. Test scripts only. No change to the four-worker default.
- The gradual 500-user profile matched 1,331 orders at 14.79 requests/s. The faster 500-user repeat rejected 3,579 of 5,109 requests initially. All matched after the sender retried. Exact single-millisecond arrival and production readiness remain unverified. Review the difference between accepted events and rejected requests before presenting these numbers.
