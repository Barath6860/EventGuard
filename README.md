<div align="center">

# <img src="frontend/public/eventguard.svg" width="40" height="40" align="top" alt=""> EventGuard

When an online shop goes offline, it can miss a payment notification or create a duplicate order when the payment provider retries.
EventGuard saves signed webhooks before replying, retries failed deliveries and uses a stable payment key so the receiver can avoid duplicate orders.

**[Open the live demo](https://p01--eventguard-web--yj6px6vgv576.code.run/) · [View benchmarks](BENCHMARKS.md) · [Run locally](#-quick-start)**

![A sender posts a signed webhook to FastAPI. PostgreSQL stores it. A worker retries delivery to a receiver that saves one order per payment. The dashboard reads delivery status.](docs/delivery-overview.svg)

</div>

**Local crash test** · 500 simulated users added gradually · 14.79 requests/s · 196.86 ms P95 intake time · 1,331 matching orders after recovery. [See overload limits and failed runs](BENCHMARKS.md#locust-results).

[Overview](#-overview) · [Architecture](#-system-architecture) · [Capabilities](#-core-capabilities) · [Dashboard](#-operational-dashboard) · [Quick start](#-quick-start) · [Evidence](#-experimental-validation) · [Documentation](#-documentation)

---

## 🎯 Overview

**EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection**

EventGuard is an integrated, event-driven webhook resilience framework that combines cryptographic ingress authentication, transactional persistence, concurrency-safe asynchronous dispatch, bounded fault recovery and multivariate operational anomaly detection.

It addresses a fundamental distributed-systems challenge: an event may be accepted successfully while its downstream delivery fails, times out, or produces an ambiguous acknowledgement after the receiver has already committed a business operation. Naive retries can amplify outages or duplicate business effects. EventGuard decouples ingress from dispatch, persists delivery state, regulates destination availability and exposes verifiable operational evidence through an authenticated React dashboard.

The reference workload models synthetic payment notifications for e-commerce order confirmation. The design is relevant to webhook-based microservices, payment integrations and operational reliability workflows. It is a reproducible local engineering prototype, not a live payment gateway or a production-hosted service.

| Engineering challenge | EventGuard's mitigation |
| :--- | :--- |
| Forged or modified webhook messages | HMAC-SHA256 authentication over timestamped raw request bytes |
| Lost work after process interruption | Durable PostgreSQL ingestion and lease-based recovery |
| Transient downstream failures | Bounded exponential backoff, jitter and Retry-After-aware scheduling |
| Cascading request amplification | Persistent destination-scoped circuit breaker |
| Duplicate delivery after an ambiguous response | Transactionally atomic receiver-side idempotency |
| Degraded performance despite successful HTTP responses | Isolation Forest-based multivariate anomaly detection |
| Opaque failure and recovery behavior | Real fault injection, delivery timelines and database-backed evidence |

## 🏗 System Architecture

```mermaid
flowchart TD
    S[Simulated payment provider] -->|Signed POST /events| H[HMAC authentication]
    H -->|Valid signature| A[FastAPI intake and validation]
    H -->|Invalid authentication| X[401 rejection]
    A -->|Atomic persistence| DB[(PostgreSQL)]
    A -->|After commit| ACK[202 Accepted]
    DB -->|Eligible event and lease| W[Background worker]
    W --> C{Destination circuit gate}
    C -->|OPEN: defer without attempt| DB
    C -->|CLOSED or reserved probe| R[HTTPX delivery]
    R --> RX[Idempotent order receiver]
    RX -->|Atomic receipt and order| DB
    RX -->|Confirmation or failure| W
    W -->|Persist outcome and retry schedule| DB
    DB --> M[Closed-window telemetry]
    M --> IF[Isolation Forest inference]
    IF -->|Versioned scores and alerts| DB
    DB --> API[Authenticated monitoring APIs]
    API --> UI[React dashboard served by FastAPI]
    UI -->|Controlled local demonstrations| L[Testing Lab]
    L -->|Signed synthetic events| A
    L -.->|Bounded fault control| RX
    classDef ingress fill:#0f766e,color:#fff,stroke:#5eead4
    classDef persist fill:#1d4ed8,color:#fff,stroke:#93c5fd
    classDef resilience fill:#92400e,color:#fff,stroke:#fbbf24
    classDef intelligence fill:#6d28d9,color:#fff,stroke:#c4b5fd
    class H,A,S ingress
    class DB,ACK persist
    class W,C,R,RX resilience
    class M,IF,API,UI,L intelligence
```

> [!IMPORTANT]
> HTTP **202 Accepted** establishes durable ingestion, not successful downstream delivery. A verified receiver confirmation establishes delivery success. The anomaly detector observes outcomes; it does not autonomously control retries or circuit transitions.

## ⚙ Core Capabilities

### 01 · Cryptographic webhook authentication

Incoming requests are authenticated using a versioned **HMAC-SHA256** protocol before JSON validation or database session creation. The signing material consists of an ASCII Unix timestamp, a literal period and the exact HTTP body bytes. Constant-time digest comparison, strict header cardinality and configurable freshness constraints reject unauthorized, malformed, stale or tampered requests without creating delivery records.

- Headers: `X-EventGuard-Timestamp` and `X-EventGuard-Signature` (`v1=` followed by a 64-character hexadecimal digest).
- Default maximum age: **300 seconds**; future clock tolerance: **30 seconds**.
- A randomly generated 32-byte key is provisioned privately, separately from dashboard and control credentials.
- Authenticated duplicates still traverse source-scoped idempotency validation.

[Protocol and security evidence →](docs/milestone-17c-hmac.md)

### 02 · Durable asynchronous ingestion

FastAPI validates the authenticated event envelope and transactionally persists it before returning acceptance. Source-scoped uniqueness and canonical payload fingerprints distinguish legitimate retransmissions from conflicting content. Repeated identical submissions resolve to the existing event identity, whereas incompatible content is rejected with HTTP 409.

The persistence boundary decouples intake throughput from downstream execution and enables recovery after application restarts.

### 03 · Lease-based worker coordination

PostgreSQL-backed scheduling uses row-level locking and `FOR UPDATE SKIP LOCKED` to coordinate eligible event claims. Each delivery is assigned an ownership token, expiry and persisted attempt identity. HTTP communication takes place outside the claim transaction, avoiding long-held database locks during network I/O.

Completion requires valid lease ownership. Expired attempts are recovered as abandoned observations, preventing stale workers from overwriting newer execution state. Receiver idempotency protects against duplicate effects when acknowledgement is ambiguous.

### 04 · Bounded automated fault recovery

The retry engine differentiates eligible transient failures from terminal request errors. It persists retry scheduling rather than sleeping inside an event-specific blocking loop, allowing
other eligible work to progress.

| Mechanism | Configuration |
| :--- | :--- |
| Automatic attempt budget | 6 total, including initial delivery |
| Additional manual attempts | Up to 2 eligible attempts |
| Base backoff | 1, 2, 4, 8, 16 seconds |
| Jitter | 0–25% randomized addition |
| Automatic delay cap | 30 seconds |
| Retry-After | Respected; longer holds persist eligibility restrictions |
| Manual retry coordination | Atomic reservation with expected attempt count |

![Retry scheduling evidence](docs/milestone-16-results/retry-timing.svg)

*Historical controlled retry experiment; the current circuit gate may introduce additional waiting without consuming attempts.*

### 05 · Durable destination-scoped circuit breaker

A PostgreSQL-resident resilience state machine suppresses repeated dispatch during downstream outages. The default configuration opens after **three qualifying failures**, waits **30 seconds**, and admits exactly **one concurrent recovery probe**.

```mermaid
stateDiagram-v2
    [*] --> CLOSED
    CLOSED --> OPEN: Third qualifying failure
    OPEN --> OPEN: Cooldown or no eligible event
    OPEN --> HALF_OPEN: Reserve one eligible probe
    HALF_OPEN --> CLOSED: Verified success
    HALF_OPEN --> OPEN: Failure or abandoned probe
    HALF_OPEN --> HALF_OPEN: Neutral result and renewed cooldown
```

Generation-fenced transitions and transactional probe reservations coordinate competing workers and prevent stale responses from mutating newer circuit state. The breaker preserves event schedules, Retry-After restrictions and retry budgets. Deferred work does not create artificial delivery attempts. HTTP 500 and 429 remain neutral under the project's selected breaker policy; retry classification is independent.

[State machine, concurrency and comparison evidence →](docs/milestone-17d-circuit-breaker.md)

### 06 · Transactionally atomic idempotency

Stable source-scoped delivery keys, payload fingerprints and receiver uniqueness constraints ensure repeat delivery of the same logical event returns the existing business result. Receipt acquisition, order insertion and saved confirmation occur inside one receiver transaction. A conflicting order rolls back the new receipt rather than leaving partial business state.

```mermaid
sequenceDiagram
    participant W as Worker
    participant R as Receiver
    participant D as PostgreSQL
    W->>R: Delivery with stable idempotency key
    R->>D: Atomically insert receipt and order
    D-->>R: Commit
    Note over W,R: Response lost or delayed after commit
    W->>W: Timeout and schedule retry
    W->>R: Redelivery with same key
    R->>D: Retrieve existing receipt and confirmation
    D-->>R: Existing business result
    R-->>W: HTTP 200
    Note over R,D: One order and one receipt
```

> [!NOTE]
> The guarantee is duplicate-safe business processing within the implemented transactional boundary, not exactly-once HTTP delivery.

### 07 · Operational telemetry and unsupervised anomaly detection

Completed delivery observations are aggregated into fixed **60-second UTC windows** using destination-scoped telemetry. The frozen Isolation Forest scores five features: attempt count, error rate, timeout rate, retry rate and nearest-rank P95 latency.

| Detector configuration | Value |
| :--- | :--- |
| Model version | `if-v2-d98e52d236ac428c` |
| Training | 1,000 synthetic normal windows |
| Isolation trees | 128 |
| Samples per tree | 256 |
| Random seed | 42 |
| Decision threshold | `-0.018367479674222253` |
| Minimum observed attempts | 5 per closed window |

Lower decision scores indicate more unusual observations. A score at or below the calibrated cutoff is anomalous. Empty and sparse windows remain unscored; absence of a score is not evidence of health. Abandoned attempts are tracked separately, and circuit deferrals and rejected authentication requests are not fabricated into HTTP metrics.

The detector can identify slow successful responses even when the error rate is zero. It does not predict future outages, identify root causes with certainty or repair downstream services.

### 08 · Authenticated operational control plane

The React dashboard provides paginated event inspection, delivery histories, percentile telemetry, anomaly evidence, circuit state and manual retry reservations. Session expiry, explicit user activity renewal, same-origin requests and private control credentials separate human dashboard access from machine webhook authentication. [Live SSE updates and backup polling](docs/milestone-21.md) preserve the idle session timeout. UTC persistence is preserved when the UI switches between IST and UTC.

## 🖥 Operational Dashboard

<details open>
<summary><b>Overview — operational health and delivery distribution</b></summary>
<br>
<img src="docs/milestone-17d-evidence/dashboard/overview-open.png" alt="Verified EventGuard Overview with an open destination circuit" width="100%">
</details>

<details>
<summary><b>Events — persisted delivery history and event inspection</b></summary>
<br>
<img src="docs/milestone-16-results/live-events.png" alt="Historical live Events dashboard" width="100%">
</details>

<details>
<summary><b>Metrics and anomaly evidence</b></summary>
<br>
<img src="docs/milestone-16-results/live-metrics.png" alt="Live metric window dashboard" width="100%">
<img src="docs/milestone-16-results/live-alert-evidence.png" alt="Stored anomaly score and supporting evidence" width="100%">
</details>

<details>
<summary><b>Circuit waiting — event-level operational visibility</b></summary>
<br>
<img src="docs/milestone-17d-evidence/dashboard/drawer-waiting.png" alt="Event waiting for destination circuit recovery" width="100%">
</details>

*Screenshots are genuine repository verification artifacts from different milestones; historical captures may not show the latest UI additions.*

## 🧪 Integrated Testing Lab

The explicitly enabled local Testing Lab executes signed synthetic webhook submissions, controlled receiver faults and real database-backed verification. It is not a mock dashboard or a simulated success indicator.

<img src="docs/interview-demos/media/00-testing-lab-desktop.png" alt="Historical screenshot of EventGuard Testing Lab" width="100%">

| Group | Demonstration |
| :---: | :--- |
| 01 | Receiver modes and HTTP/transport outcomes |
| 02 | Intake and receiver-side idempotency |
| 03 | Conflicting duplicate content |
| 04 | Automatic retries and recovery |
| 05 | Automatic and manual attempt exhaustion |
| 06 | Retry-After scheduling |
| 07 | Atomic transaction rollback |
| 08 | Anomaly detection across controlled fault patterns |
| 09 | Worker crash and durable recovery |
| 10 | Concurrent manual retry reservations |
| 11 | Healthy traffic during scheduled retry waiting |
| 12 | Empty, sparse and eligible metric windows |
| 13 | HMAC webhook authentication and tamper rejection |
| 14 | Durable circuit breaker and coordinated recovery probes |

**Recruiter Testing Lab.** The public Northflank URL opens **Overview** directly. Select **Testing Lab** in the sidebar or use `/#lab` for interactive playback across all 14 groups and 49 recorded scenarios. Results identify captured EventGuard runs, live calculations on fixed examples, or browser simulations. The operator Lab continues to run the full authenticated workflow. In the capped local verification, Chrome replayed all 49 public scenarios and the public runs left shared delivery and receiver state unchanged. [Public Lab architecture and verification](docs/milestone-19-cloud-deployment.md#public-recruiter-testing-lab)

[Complete practical demonstration guides →](docs/interview-demos/00_README.md)

## 🧰 Technology Stack

| Layer | Technologies | Responsibility |
| :--- | :--- | :--- |
| Ingress | Python, FastAPI, Pydantic, Uvicorn | Authenticated event validation and REST interfaces |
| Persistence | PostgreSQL, SQLAlchemy, Psycopg, Alembic | Transactions, durable queues, locking and schema evolution |
| Dispatch | Python worker, HTTPX | Lease-based scheduling, connection pooling and delivery |
| Intelligence | scikit-learn, Isolation Forest | Versioned unsupervised anomaly scoring |
| Presentation | React, JavaScript, Vite, CSS | Operational visualization and authenticated interaction |
| Infrastructure | Docker Compose, Uvicorn | Local dashboard and API on one port |
| Validation | pytest, frontend test suite, Playwright/Chrome | Regression, concurrency, security and browser verification |

## 🚀 Quick Start

### Prerequisites

- Git and Python on the host for cloning and local credential provisioning.
- Docker Desktop with Linux containers and a running Docker Engine.
- Available local port `8080` (or a configured alternative).

### First-time installation (Windows PowerShell)

```powershell
git clone https://github.com/Barath6860/EventGuard.git
cd EventGuard
docker version
python -m scripts.setup_docker

$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d --build --wait
```

Open `http://127.0.0.1:8080` and sign in as `operator` with the password created during private setup. The two flags enable local demonstrations and fault injection; they are disabled by default. PowerShell variables apply to the current shell. The setup command generates local secret files; never publish them.

### Everyday operation

```powershell
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d
```

| Command | Operation |
| :--- | :--- |
| `docker compose down` | Stop and remove containers and networks; retain named volume |
| `docker compose up -d --build` | Rebuild application images and start |
| `docker compose ps -a` | Inspect service health and migration job |
| `docker compose logs -f` | Follow application logs |
| `docker compose exec backend python -m alembic current` | Inspect applied migration |

> [!CAUTION]
> Do not use `docker compose down -v` for routine shutdown: it can delete persistent database storage.

### Container topology

The local stack runs PostgreSQL, the FastAPI backend, the receiver and the worker service. A one-shot Alembic service applies migrations. The backend serves the compiled React dashboard and API on the same loopback port. PostgreSQL and the receiver remain internal. The named database volume is unchanged.

When upgrading an existing local stack, stop the previous services with the **old** Compose file using `docker compose down` before applying the change. Keep the named volume and secrets. Then rebuild with `docker compose up -d --build --wait`. See [upgrade, checks and rollback](docs/direct-local-web.md). The separate Northflank deployment retains its public and private gateways.

[Docker setup and troubleshooting →](docs/milestone-17.md) · [Signed sender setup →](docs/milestone-17c-hmac.md) · [Native Windows commands →](docs/milestone-17d-circuit-breaker.md#windows-startup)

## 🔌 API and Persistence

| Native endpoint | Purpose |
| :--- | :--- |
| `POST /events` | HMAC-authenticated webhook ingestion |
| `GET /events` | Authenticated paginated event monitoring |
| `GET /events/{event_id}` | Event details and attempt history |
| `POST /events/{event_id}/retry` | Eligible manual retry reservation |
| `GET /metrics` | Aggregated operational telemetry |
| `GET /alerts` | Persisted anomaly alerts |

The local FastAPI web entry point exposes data routes under `/api`, such as `/api/events`. The receiver endpoint is internal. See the implementation and guides for the complete monitoring, authentication and Lab contracts.

PostgreSQL separates orchestration tables in the `public` schema from receiver business tables in the `receiver` schema. The local migration is `0010_worker_health`. See [Milestone 22](docs/milestone-22.md) for worker health, overload limits and safe shutdown. See [Milestone 20](docs/milestone-20.md) for worker settings and measurements.

See [Milestone 23 load tests](docs/milestone-23.md) for measured delivery times, dashboard delays and the failed combined test.

```powershell
docker compose exec postgres psql -U eventguard -d eventguard_docker
```

```sql
SELECT
    (SELECT COUNT(*) FROM public.events) AS events,
    (SELECT COUNT(*) FROM public.delivery_attempts) AS attempts,
    (SELECT COUNT(*) FROM receiver.orders) AS orders,
    (SELECT COUNT(*) FROM receiver.processed_events) AS receipts;
```

Use test-specific source identifiers for rigorous verification when unrelated traffic is present. Native development, native testing and Docker use separate databases.

## 📊 Experimental Validation

<div align="center">

![267 backend tests](https://img.shields.io/badge/267-Backend_tests-16803C?style=for-the-badge)
![30 frontend tests](https://img.shields.io/badge/30-Frontend_tests-16803C?style=for-the-badge)
![49 browser cases](https://img.shields.io/badge/49-Chrome_cases-7C3AED?style=for-the-badge)
![14 groups](https://img.shields.io/badge/14-Lab_groups-0284C7?style=for-the-badge)

</div>

Milestone 17D reports **215 passing automated tests**, successful production builds and 49 passing Chrome cases across 14 groups. The original 39 scenarios were verified with the breaker enabled under an isolated higher-threshold profile; ten circuit scenarios used the default threshold of three. Default-configured attempt exhaustion and two-worker probe coordination were also verified. One existing Starlette deprecation warning remains.

### Circuit breaker: matched local outage experiment

Eight payments were accepted in each arm during a controlled 12-second receiver interruption.

| Measurement | Without breaker | With breaker |
| :--- | ---: | ---: |
| Accepted payments | 8 | 8 |
| Delivery attempts | 40 | **11** |
| Failed attempts | 32 | **3** |
| Delivered after recovery | 8 | 8 |
| Duplicate orders / receipts | 0 / 0 | 0 / 0 |
| First acceptance to last success | 21.02 s | 32.31 s |

The breaker reduced actual attempts by **72.5%** and failed attempts by **90.6%**, but increased batch completion by **11.29 seconds**. This is a deliberate resilience-versus-latency trade-off observed in one matched local experiment, not a production benchmark.

[Raw comparison and concurrency evidence →](docs/milestone-17d-circuit-breaker.md#reproduce-the-verification)

### Connection pooling and throughput

<img src="docs/milestone-16-results/pooling.svg" alt="Historical local connection pooling benchmark" width="100%">

A matched replay of 16 requests per arm reduced median HTTP delivery duration from **416.23 ms to 36.16 ms** using client reuse. Separate 40-payment burst experiments measured intake at 62.61–62.70 events/s and completion at 17.47–18.38 events/s. The observations demonstrate local client-overhead reduction and queueing behavior, not production capacity.

### Anomaly detection: evidence and limitations

| Evaluation | Isolation Forest | Rule-based baseline |
| :--- | ---: | ---: |
| Independent 384-window synthetic comparison (F1) | 94.79% | 97.42% |
| 14 eligible local windows (F1) | 100% | 100% |

The optimized model improved slow-success detection relative to its earlier version, but the recalibrated rules outperformed it on the larger synthetic comparison. Both methods tied on the small live sample. These results do not establish production generalization or ML superiority.

[Performance measurements and experimental methodology →](docs/milestone-16.md) · [Historical model optimization record →](ROADMAP.md)

## 🔒 Security and Engineering Boundaries

- HMAC authenticates message integrity and possession of the shared key; it cannot establish that real money moved. A compromised key enables forged signatures, and replay within the freshness window remains possible.
- Credentials are provisioned locally and scoped through secret files; no private keys should appear in source code, images or published documentation.
- Dashboard authorization, machine authentication and receiver fault control are distinct mechanisms.
- The shipped stack has one configured live receiver. Destination isolation was verified through integration tests, not a multi-destination production deployment.
- Circuit Breaker may delay delivery after early receiver recovery. Sparse windows during suppression do not demonstrate destination health.
- Testing Lab orchestration state is held in RAM. Restarting the backend can remove completed experiment summaries while PostgreSQL retains accepted events and business records.
- Synthetic datasets and local workloads constrain performance and accuracy conclusions. Further independent data, sustained load and distributed deployment are future work.

## 📁 Repository Structure

```text
EventGuard/
├── backend/       # FastAPI, persistence, worker and operational logic
├── receiver/      # Idempotent order receiver and fault simulation
├── source/        # Synthetic payment sender and webhook signing
├── frontend/      # React dashboard and frontend tests
├── docker/        # Container build and runtime configuration
├── scripts/       # Secret provisioning and verification utilities
├── docs/          # Milestone reports, diagrams, evidence and Lab guides
├── compose.yaml   # Local multi-service orchestration
├── PROJECT.md     # Project scope
└── ROADMAP.md     # Engineering history and verification milestones
```

## 📚 Documentation

| Resource | Description |
| :--- | :--- |
| [Phase 2 report](docs/phase-2-final-report.md) | Design choices, failure cases and test results |
| [Study guide](docs/phase-2-study-guide.md) | Walkthroughs and interview questions |
| [Project scope](PROJECT.md) | Objectives and engineering boundaries |
| [Roadmap](ROADMAP.md) | Implementation history and verified milestones |
| [Native setup](docs/milestone-15.md) | Development workflow and dashboard integration |
| [Experimental report](docs/milestone-16.md) | Reliability, throughput, latency and ML measurements |
| [Docker guide](docs/milestone-17.md) | Container architecture and runtime verification |
| [HMAC guide](docs/milestone-17c-hmac.md) | Signing protocol, validation and security evidence |
| [Circuit Breaker guide](docs/milestone-17d-circuit-breaker.md) | Durable state, concurrency, recovery and comparison |
| [Testing Lab](docs/testing-lab.md) | Controlled demonstration architecture |
| [Load and security test report](docs/milestone-19-test-report/EventGuard-Test-Report.md) | Regression, performance, security and live deployment evidence |
| [Practical walkthroughs](docs/interview-demos/00_README.md) | All demonstration groups |
| [Manual verification](docs/manual-testing-guide.md) | HTTP requests and database inspection |

## 🧭 Future Direction

Independent workload evaluation, sustained multi-worker benchmarks, multiple live destinations, per-provider signing keys, persistent experiment metadata and production deployment hardening are natural extensions. An optional read-only AI incident investigation agent could augment operational explanations without taking control of deterministic delivery policies. These are future directions, not implemented claims.

---

<div align="center">

**EventGuard** · Intelligent Webhook Resilience Framework

*Secure ingestion. Durable execution. Measurable recovery.*

Developed as an AI-assisted engineering project with documented implementation, experimental verification and reproducible local infrastructure.

</div>

## Worker configuration

Local worker options and benchmark results are in [Milestone 20.1](docs/milestone-20.1.md).

Local runs start **four fixed workers** by default. The hosted worker stays at one. See the [performance comparison and decision](docs/final-report-performance.md).

To switch an existing local Compose setup back from automatic mode, run in PowerShell

```powershell
$env:EVENTGUARD_AUTOSCALE = "0"
$env:EVENTGUARD_WORKERS = "4"
docker compose up -d --build worker
```

For native runs, stop the previous worker group, set the same environment values and run `python -m backend.worker.worker --workers 4` instead of the Docker command.

## Combined load retest

The [Milestone 23 follow-up](docs/milestone-23-tuning.md) covers the completed combined test, remaining dashboard delays and the before-and-after worker comparison.

---

<p align="center">© 2026 Barath Raj S P · Creator of EventGuard</p>
