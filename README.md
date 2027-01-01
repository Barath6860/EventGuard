<div align="center">

<h1><img src="eventguard-title.svg" alt="EventGuard"></h1>

### A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

**Authenticated ingress · Transactional idempotency · Fault isolation · Anomaly detection · Live telemetry**

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-00796B?style=for-the-badge&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-345A80?style=for-the-badge&logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-102637?style=for-the-badge&logo=react&logoColor=61DAFB)
![scikit-learn](https://img.shields.io/badge/scikit--learn-B65514?style=for-the-badge&logo=scikitlearn&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-1263B5?style=for-the-badge&logo=docker&logoColor=white)

![Authentication](https://img.shields.io/badge/Authentication-HMAC--SHA256-2563EB?style=flat-square)
![Recovery](https://img.shields.io/badge/Recovery-Leases-16803C?style=flat-square)
![Telemetry](https://img.shields.io/badge/Telemetry-SSE-7C3AED?style=flat-square)
![Deployment](https://img.shields.io/badge/Deployment-Northflank-0284C7?style=flat-square)

[1. Overview](#overview) · [2. Architecture](#system-architecture) · [3. Capabilities](#core-capabilities) · [4. Dashboard](#dashboard-and-testing-lab) · [5. Security](#security) · [6. Stack](#technology-stack)<br>
[7. Setup](#quick-start) · [8. API and persistence](#api-and-persistence) · [9. Tests](#verification-and-benchmarks) · [10. Repository](#repository-structure) · [11. Documentation](#documentation)

**[🚀 Live demo on Northflank](https://p01--eventguard-web--yj6px6vgv576.code.run/) · [Benchmark report](BENCHMARKS.md) · [Phase 2 engineering report](docs/phase-2-final-report.md)**

</div>

---

<a name="overview"></a>

## 1. Overview

A payment service can commit an order and lose its acknowledgement, leaving the sender unable to distinguish success from failure. EventGuard persists each authenticated webhook before acknowledging it, then coordinates redelivery with a receiver that can recognise a previously committed payment.

The central problem is **ambiguous completion**. Suppose an order service commits a ₹500 payment just before the connection times out. Abandoning the event risks a missing order if the transaction actually failed. Blindly repeating it risks a second order if the transaction succeeded. EventGuard preserves the payment identity across attempts so the receiver can resolve either outcome transactionally.

<a name="system-architecture"></a>

## 2. System architecture

![Signed webhook flow from sender through FastAPI, PostgreSQL and delivery workers to the receiver, with a React monitoring dashboard](docs/delivery-flow.svg)

| Stage | Responsibility | Durable evidence |
| --- | --- | --- |
| 01 · Ingress | FastAPI authenticates the raw request, validates its schema and checks source-scoped uniqueness. | Event identity and payload fingerprint |
| 02 · Scheduling | PostgreSQL identifies eligible work by destination, due time and lease ownership. | Status, retry schedule and lease expiry |
| 03 · Dispatch | A worker commits its claim before making the outbound HTTPX request. | Attempt history and delivery outcome |
| 04 · Reconciliation | The receiver commits the idempotency receipt and order in one transaction. | A receipt associated with the original order |
| 05 · Observation | FastAPI publishes dashboard snapshots to React through Server-Sent Events (SSE). | Delivery metrics, circuit transitions and alerts |

**Two acknowledgements matter.** An intake response of HTTP 202 confirms that EventGuard recognises the event. A validated receiver confirmation allows the worker to record delivery. These milestones can be seconds or minutes apart during an outage.

<a name="failure-and-recovery-paths"></a>

### 2.1 Failure and recovery paths

![Webhook delivery outcomes. Confirmed deliveries complete, transient failures retry when due while attempts remain, permanent or exhausted failures require review, and expired leases allow recovery.](docs/recovery-flow.svg)

<a name="core-capabilities"></a>

## 3. Core capabilities

<a name="01--transactional-idempotency"></a>

### 3.1 Transactional idempotency

The combination of **source and event key** identifies a submission. Repeating the same content returns the existing event ID. Reusing that key for different content produces HTTP 409, preserving the original record for investigation.

The receiver independently enforces uniqueness. If it crashes before commit, both database writes roll back. If the response disappears after commit, a subsequent attempt can recover the original confirmation. This provides **at-least-once delivery semantics with bounded retries**. Preventing duplicate business effects depends on a cooperating receiver.

<a name="02--concurrent-dispatch-and-crash-recovery"></a>

### 3.2 Concurrent dispatch and crash recovery

Workers acquire eligible rows with PostgreSQL `FOR UPDATE SKIP LOCKED`. A locked row does not block another worker from claiming unrelated work. Short transactions keep database locks out of network calls, while expiring leases allow another worker to recover interrupted deliveries.

An index supports the destination and scheduling predicates. PostgreSQL `LISTEN/NOTIFY` wakes idle workers, and periodic checks recover work after missed notifications. The persisted schedule remains authoritative across restarts. Connection pooling reduces repeated connection establishment.

<a name="03--retry-classification-and-congestion-control"></a>

### 3.3 Retry classification and congestion control

Connection failures, timeouts and HTTP 429, 502, 503 and 504 responses qualify for automatic retry by default. The worker evaluates `Retry-After` and applies exponential backoff with up to 25% random jitter. Persisting the next attempt time frees the worker to process another payment.

Six automatic attempts exhaust the normal budget. An eligible failed event can receive up to two manual retries. The [receiver fault experiment](BENCHMARKS.md#receiver-failures) explicitly enabled HTTP 500 retries with `--retry-http-500`. That distinction matters when reproducing the results.

<a name="04--destination-specific-circuit-breakers"></a>

### 3.4 Destination-specific circuit breakers

Three qualifying failures open a destination's circuit. Workers suspend dispatch to that receiver for 30 seconds while unrelated destinations remain eligible. A single recovery probe then tests availability. A valid confirmation restores normal dispatch, while another qualifying failure restarts the cooldown.

Retry eligibility and circuit health answer different questions. HTTP 429 defers an individual request without incrementing the outage counter. In the [controlled outage comparison](docs/milestone-17d-circuit-breaker.md), the circuit reduced failed attempts from **32 to 3** at the cost of 11.29 additional seconds to completion.

<a name="05--multivariate-anomaly-detection"></a>

### 3.5 Multivariate anomaly detection

An Isolation Forest evaluates delivery volume, error frequency, timeouts, retries and 95th-percentile latency across metric windows. A receiver may still return HTTP 200 while its responses become unusually slow. Operators can inspect that degradation alongside delivery evidence before explicit failures accumulate.

The model produces advisory alerts. Deterministic policies retain control of retries, leases and circuit transitions. Across 384 synthetic evaluation windows, calibrated rules achieved **97.42% F1** and Isolation Forest achieved **94.79% F1**. The [evaluation record](ROADMAP.md) preserves the stronger baseline alongside the model result.

<a name="dashboard-and-testing-lab"></a>

## 4. Dashboard and Testing Lab

| [Delivery overview](https://p01--eventguard-web--yj6px6vgv576.code.run/) | [Testing Lab](https://p01--eventguard-web--yj6px6vgv576.code.run/#lab) |
| :---: | :---: |
| [![EventGuard dashboard showing delivery latency, event distribution and circuit state](docs/eventguard-overview.jpg)](docs/eventguard-overview.jpg) | [![Normal payment replay showing one delivery, one order and one receipt](docs/eventguard-lab-result.jpg)](docs/eventguard-lab-result.jpg) |
| Delivery health and anomaly trends | Archived synthetic payment replay |

| View | Investigation |
| --- | --- |
| Overview | Compare pending work, recent deliveries, active alerts and worker health. |
| Events | Trace a payment from intake through individual attempts, response codes and retry schedules. |
| Metrics | Inspect destination-level throughput, failure patterns and latency over time. |
| Alerts | Correlate anomalous windows with receiver behaviour and circuit activity. |
| [Testing Lab](https://p01--eventguard-web--yj6px6vgv576.code.run/#lab) | Explore synthetic scenarios. Authenticated local operators can exercise controlled failures. |

React opens an authenticated GET stream. FastAPI shares the overview snapshot for one second within the operator's scope and selects the requested destination's metrics. Slow subscribers retain the newest update. A heartbeat helps clients detect silent connections.

If streaming fails, each browser waits a random interval before requesting **one aggregated overview** containing the summary, recent events, alerts, metric windows and circuit states. Exponential backoff spreads subsequent failures over time. This mitigates synchronised polling when many browsers disconnect together. Hidden tabs pause live connections.

[Live update sequence](docs/sse-payment.svg) · [Testing Lab guide](docs/testing-lab.md) · [Guided demonstrations](docs/interview-demos/00_README.md)

<a name="security"></a>

## 5. Security

| Boundary | Enforcement |
| --- | --- |
| Webhook authenticity | HMAC-SHA256 covers the timestamp, a literal period and the exact request bytes. Verification precedes JSON parsing and database access. |
| Replay resistance | Freshness checks reject stale or excessively future-dated signatures. Source-scoped deduplication handles valid retransmissions inside the acceptance window. |
| Operator authentication | Salted scrypt password hashes, expiring sessions, HTTP-only cookies, strict SameSite handling and secure cookies over HTTPS protect local operator access. |
| Administrative actions | Same-origin checks restrict mutations. Retry eligibility is revalidated against the current event state. |
| Resource exhaustion | Local intake enforces a 1 MiB upload limit, a 10-second upload deadline and 16 concurrent submissions per API process. Saturated intake returns HTTP 503 with `Retry-After`. |
| Deployment isolation | Local secret files hold credentials and signing material. The public Northflank demonstration exposes synthetic data and read-only demonstrations. |

A sender supplies exactly one `X-EventGuard-Timestamp` and one `X-EventGuard-Signature` header. Serialise the JSON once and send the bytes that were signed. Even a whitespace change alters the signature. Keep signing keys on the server and use HTTPS for transport confidentiality.

[Signature specification](docs/milestone-17c-hmac.md) · [Request limits](backend/app/limits.py) · [Security test report](docs/milestone-19-test-report/EventGuard-Test-Report.md)

<a name="technology-stack"></a>

## 6. Technology stack

| Layer | Technologies |
| --- | --- |
| Ingress and delivery | Python, FastAPI, HTTPX |
| Persistence and coordination | PostgreSQL, SQLAlchemy, Alembic |
| Anomaly scoring | scikit-learn, Isolation Forest |
| Operator interface | React, Vite, EventSource, Fetch |
| Verification and deployment | pytest, Node.js test runner, Locust, Docker Compose, Northflank |

<a name="quick-start"></a>

## 7. Quick start

Install Git, Python and Docker Desktop with Compose. Start Docker Desktop, then run these commands in Windows PowerShell.

```powershell
git clone https://github.com/Barath6860/EventGuard.git
cd EventGuard
python -m scripts.setup_docker
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d --build --wait
docker compose ps
Invoke-RestMethod http://127.0.0.1:8080/api/health
```

Choose an operator password when prompted. Open `http://127.0.0.1:8080` and sign in as `operator`. Keep both demonstration flags confined to a private local environment.

1. Run a successful synthetic payment in Testing Lab and locate its event in **Events**.
2. Simulate a lost acknowledgement after commit. Compare the delivery attempts with the number of unique orders.
3. Inspect the circuit and metric history during a receiver outage. Check whether delivery resumes after the recovery probe.
4. Stop the stack with `docker compose down`. Retain the database volume and secret files for subsequent sessions.

The current [local web configuration](docs/direct-local-web.md) serves React and the API through FastAPI on one port. The [Northflank deployment](docs/milestone-19-cloud-deployment.md) separates the public interface from private operations. Local benchmarks use four fixed workers. The hosted demonstration uses one.

<a name="api-and-persistence"></a>

## 8. API and persistence

The following routes use the local Docker entry point. Signed machine requests and authenticated browser sessions have separate access requirements.

| Method and path | Contract |
| --- | --- |
| `POST /api/events` | Accept a signed event or return its existing identity. Resolve HTTP 409 conflicts before resubmitting. |
| `GET /api/events/{event_id}` | Inspect persisted status and delivery attempts. |
| `POST /api/events/{event_id}/retry` | Schedule an eligible manual retry under operator authorisation. |
| `GET /api/dashboard/stream?view=overview` | Subscribe to the live overview using SSE. |
| `GET /api/dashboard/overview` | Retrieve an aggregated snapshot during stream interruption. |
| `GET /api/metrics` · `GET /api/alerts` | Inspect telemetry and anomaly evidence. |
| `GET /api/health` | Check API availability independently of delivery completion. |

PostgreSQL stores queue state and reporting data together. This avoids a separate database-to-broker handoff, but delivery and dashboard queries compete for resources. The [schema migrations](migrations/) and [worker implementation](backend/worker/) show how persistence, scheduling and recovery interact.

<a name="verification-and-benchmarks"></a>

## 9. Verification and benchmarks

**Recorded regression results** · 267 backend tests passed · 30 frontend tests passed · Vite build passed. A separate [browser verification](docs/milestone-19-test-report/EventGuard-Test-Report.md) covered 49 scenarios across 14 Testing Lab groups.

<a name="dispatch-performance"></a>

### 9.1 Dispatch performance

| Synthetic batch | Original single worker | Four fixed workers | Autoscaling, 1–4 workers |
| --- | ---: | ---: | ---: |
| 1,000 events | 54.47 s | **15.29 s** | 18.01 s |
| 5,000 events | 289.31 s | **75.35 s** | 76.48 s |

Four fixed workers completed both batches sooner and remain the local default. Autoscaling can release idle workers, but starting them adds delay during short bursts. The original single-worker comparison also includes scheduling changes, so it cannot isolate the benefit of worker count alone.

<a name="load-fault-injection-and-reconciliation"></a>

### 9.2 Load, fault injection and reconciliation

| Local experiment | Recorded outcome |
| --- | --- |
| 15,000 payments, one dashboard | 15,000 matching orders and receipts in 467.926 s. Throughput reached 32.06 deliveries/s with 214.16 ms P95 intake latency. |
| 15,000 payments, 15,000 shared SSE streams | All payments reconciled in 510.069 s at 29.41 deliveries/s. P95 intake latency was 499.56 ms. |
| 500 Locust users, gradual ramp and forced worker exit | 1,331 submissions matched 1,331 orders at 14.79 requests/s and 196.86 ms P95 intake latency. |
| 1,000 payments, intermittent HTTP 500 responses and timeouts | 1,659 attempts produced 996 confirmed deliveries and four terminal failures. All events were accounted for. |
| 50 concurrent submissions with one key | 28 immediate acknowledgements and 22 initial HTTP 503 responses. After retries, one event, one attempt, one receipt and one order remained. |
| 30-minute endurance run with fresh connections | 8,970 calls, zero reported failures and 187.97 ms P95 latency. The connection-reuse run recorded seven failures. |

<a name="capacity-limits-and-interpretation"></a>

### 9.3 Capacity limits and interpretation

- **Admission pressure.** A faster 500-user run received 3,579 HTTP 503 responses across 5,109 calls. Reconciliation required the sender to retry rejected submissions with their original keys.
- **Concurrency precision.** The 50 HTTPX calls started across 93.076 ms. The experiment demonstrates concurrent deduplication. Exact same-millisecond arrival remains unverified.
- **Dashboard cardinality.** The 15,000 streams shared one authorised account. Distinct-filter experiments used synthetic destinations without populated metric histories. Independent accounts remain untested.
- **Fallback latency.** During concurrent intake, 11,998 of 45,897 polling requests completed after the one-minute scheduling window. All dashboards eventually obtained a final response, but the delay remains significant.

These measurements describe controlled local workloads. They establish neither production capacity nor a hosted service-level guarantee. [BENCHMARKS.md](BENCHMARKS.md) includes the workload profiles, incomplete runs and reconciliation methodology.

<a name="repository-structure"></a>

## 10. Repository structure

| Directory | Contents |
| --- | --- |
| [backend/app](backend/app/) · [backend/worker](backend/worker/) | API contracts, authentication, streaming, lease management and recovery policies |
| [source](source/) · [receiver](receiver/) | Synthetic payment generation and transactional order processing |
| [backend/ml](backend/ml/) · [frontend](frontend/) | Anomaly scoring and the React dashboard |
| [tests](tests/) · [scripts](scripts/) | Regression suites, setup utilities, load generators and fault injection |
| [docker](docker/) · [Compose configuration](compose.yaml) | Container builds and local service topology |

<a name="documentation"></a>

## 11. Documentation

| Topic | Guides and supporting evidence |
| --- | --- |
| Design and decisions | [Specification](PROJECT.md) · [Roadmap](ROADMAP.md) · [Phase 2 final report](docs/phase-2-final-report.md) · [Study guide](docs/phase-2-study-guide.md) |
| Model development | [Live scoring](docs/milestone-13a-live.md) · [Calibration](docs/milestone-13b-calibration.md) · [Evaluation](docs/milestone-13-completion.md) |
| Operator experience | [Dashboard](docs/milestone-14.md) · [Frontend integration](docs/milestone-15.md) · [Time zones](docs/timezone.md) · [Manual testing](docs/manual-testing-guide.md) |
| Reliability | [Experiments](docs/milestone-16.md) · [Circuit breakers](docs/milestone-17d-circuit-breaker.md) · [Worker optimisation](docs/milestone-20.md) · [Autoscaling](docs/milestone-20.1.md) |
| Operations | [Containerisation](docs/milestone-17.md) · [SSE](docs/milestone-21.md) · [Shutdown and limits](docs/milestone-22.md) · [Current local deployment](docs/direct-local-web.md) |
| Dashboard resilience | [Polling](docs/milestone-23-polling.md) · [Aggregation](docs/milestone-23-aggregation.md) · [Scale testing](docs/milestone-23-scale.md) · [Retest](docs/milestone-23-retest.md) |
| Performance history | [Initial load](docs/milestone-23.md) · [Tuning](docs/milestone-23-tuning.md) · [Validation](docs/milestone-23-validation.md) · [Comparative report](docs/final-report-performance.md) |
| Reproducibility | [Raw results and screenshots](docs/benchmarks/) · [Reconciliation audit](docs/benchmarks/audit.json) · [Complete documentation directory](docs/) |

---

<p align="center">© 2026 Barath Raj S P · Creator of EventGuard</p>
