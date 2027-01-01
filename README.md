# <img src="frontend/public/eventguard.svg" width="36" height="36" align="top" alt=""> EventGuard

A payment webhook can disappear during an outage or create a duplicate order when the receiver commits before its acknowledgement reaches the sender. EventGuard persists signed events before acknowledgement and coordinates retries with a transactional, idempotent receiver.

**[Live demo](https://p01--eventguard-web--yj6px6vgv576.code.run/) · [Benchmarks](BENCHMARKS.md) · [Phase 2 report](docs/phase-2-final-report.md) · [Local setup](#run-locally)**

![FastAPI authenticates incoming webhooks, PostgreSQL queues them, workers deliver to an idempotent receiver and React displays telemetry.](docs/delivery-overview.svg)

## Architecture and capabilities

| Component | Implementation |
| --- | --- |
| [Ingress](docs/milestone-17c-hmac.md) | FastAPI verifies timestamped HMAC-SHA256 signatures. Source-scoped keys and payload fingerprints distinguish retransmissions from conflicting payloads (HTTP 409). |
| [Dispatch](docs/milestone-20.md) | PostgreSQL coordinates workers through `FOR UPDATE SKIP LOCKED` and expiring leases. Local workers use `LISTEN/NOTIFY`, indexed scheduling and connection pooling. |
| [Recovery](docs/milestone-17d-circuit-breaker.md) | Six automatic attempts, jittered exponential backoff, `Retry-After` handling and up to two manual retries. Each destination has a circuit breaker with a 30-second cooldown and a single recovery probe. |
| [Idempotency](BENCHMARKS.md) | The receiver commits the receipt and order atomically. Redelivery after a timeout or crash reuses the same key, preventing duplicate orders at the cooperating receiver. |
| [Anomaly detection](docs/milestone-16.md) | A scikit-learn Isolation Forest scores volume, errors, timeouts, retries and P95 latency. Alerts flag slow HTTP 200 responses independently of retry decisions. |
| [Observability](docs/milestone-21.md) | The authenticated React dashboard exposes attempt histories, circuit states and alerts. Shared SSE streams fall back to aggregated polling with jitter and backoff. |
| [Operations](docs/milestone-22.md) | Local worker heartbeats, graceful shutdown, admission limits and bounded request sizes. Four fixed workers locally by default, one on Northflank. |

## Verification

**267 backend tests · 30 frontend tests · [49 browser scenarios across 14 Testing Lab groups](docs/testing-lab.md)**

| Local experiment | Recorded result |
| --- | --- |
| [Worker crash](BENCHMARKS.md) | 500 simulated users ramped gradually to full load. All 1,331 payments matched orders after recovery at 14.79 requests/s and 196.86 ms P95 intake latency. |
| [Combined load](docs/milestone-23-retest.md) | 15,000 payments reconciled in 510.069 s with 15,000 SSE streams sharing one operator account. |
| [Receiver faults](BENCHMARKS.md#receiver-failures) | Of 1,000 events, 996 delivered and four exhausted their retry budget. All were accounted for. |
| [Circuit breaker](docs/milestone-17d-circuit-breaker.md) | Failed attempts fell from 32 to 3 during a simulated outage. Completion took 11.29 s longer. |
| [Model evaluation](ROADMAP.md) | Across 384 synthetic windows, Isolation Forest scored 94.79% F1 and calibrated rules scored 97.42%. |

**Limits.** The local API caps concurrent intake at 16 per process. A faster burst returned 3,579 HTTP 503s in 5,109 calls and required sender retries. The 50-request duplicate test produced one order after retries. Same-millisecond arrival remains unverified. These synthetic tests do not establish production capacity.

## Run locally

With Git, Python and Docker Desktop installed, run these commands in PowerShell.

```powershell
git clone https://github.com/Barath6860/EventGuard.git
cd EventGuard
python -m scripts.setup_docker
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d --build --wait
```

Open `http://127.0.0.1:8080` and sign in as `operator` with the generated password. Keep fault injection local. The [public Testing Lab](https://p01--eventguard-web--yj6px6vgv576.code.run/#lab) uses synthetic demonstrations without operator access.

[Setup and upgrades](docs/direct-local-web.md) · [Security and load tests](docs/milestone-19-test-report/EventGuard-Test-Report.md) · [Raw results](docs/benchmarks/) · [Demo walkthroughs](docs/interview-demos/00_README.md) · [Study guide](docs/phase-2-study-guide.md) · [Project specification](PROJECT.md) · [Roadmap](ROADMAP.md)

---

<p align="center">© 2026 Barath Raj S P · Creator of EventGuard</p>
