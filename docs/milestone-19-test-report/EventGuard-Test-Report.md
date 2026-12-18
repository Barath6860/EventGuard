# EventGuard — Load, security and regression test report

**Official project title:** EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection

**Test date:** 18 December 2026. **Local source:** `df18eff` (main). A README modification already existed before testing. Tests did not change application source, cloud configuration, secrets, existing cloud or development data, or Git history. Isolated test databases were used for synthetic test records.

## Scope and method

- Backend regression against the dedicated test database.
- Frontend regression, production compilation, desktop/mobile browser scenario testing.
- Local paced HTTP reads and a separate production-architecture rehearsal using locally built images with the cloud compute limits. The rehearsal uses a separate synthetic PostgreSQL volume and performs signed ingestion, delivery, security checks and recovery.
- Bounded public HTTPS availability and access-control checks, plus a single recruiter browser session. No cloud stress traffic, deployment, builds or infrastructure changes.
- This is an application-level security assessment and short-duration performance test. It does not establish production capacity, penetration-test certification or long-duration reliability.

## Automated verification

| Suite | Actual outcome |
|---|---|
| Python pytest | 205 passed, 0 failed, 1 warning, 212.64 s |
| Frontend Node tests | 23 passed, 0 failed, 0 skipped, 418.99 ms |
| Vite production build | Passed, 46 modules, 787 ms |
| Local Chrome browser | Passed all 14 groups / 49 scenarios, desktop and mobile |
| npm production dependency audit | 0 reported vulnerabilities |
| Python dependency consistency (`pip check`) | No broken requirements found |
| Python pinned runtime vulnerability audit (OSV) | 34 package/version entries queried, 0 vulnerability records returned, 0 paginated responses |

The Python vulnerability check queried the pinned entries in `docker/requirements.txt` using the [OSV querybatch API](https://google.github.io/osv.dev/post-v1-querybatch/). `pip_audit` was unavailable, so the API was used directly without installing packages. These findings are limited to advisories available for those package versions at query time. The backend warning concerns Starlette TestClient's use of HTTPX. It is not a failed test. Browser assertions covered direct Overview, removed replay panel, virtual retry timing, live calculations, dashboard synchronization, session-tab isolation, reload/reset, and the private sign-in gate.

The regression suite covers HMAC verification before JSON/session handling, missing and invalid authentication, freshness boundaries, invalid JWTs, idle/absolute session timeouts, cross-origin sign-in, PostgreSQL read-only transactions, intake/receiver idempotency, concurrent claims, leases, rollback, attempt budgets, retry policy and Retry-After, circuit state transitions, metrics, and Isolation Forest scoring. Individual test assertions are in the repository's `tests/` and `frontend/test/` directories.

## Paced local read load

Target `http://127.0.0.1:18080`, existing local preview stack. Actual configured limits for this preview: Core 0.5 vCPU / 512 MiB, Web 0.25 vCPU / 256 MiB, PostgreSQL 0.5 vCPU / 512 MiB. These CPU allocations are higher than Northflank. The separate rehearsal below exercises the stricter cloud profile.

A 12-thread executor paced requests across summary, event list, metrics, alerts and circuit endpoints. Each stage scheduled ten seconds of traffic, with a two-second gap. All HTTP response bodies were read. Wall-clock throughput reflects actual scheduled request and completion time. Percentiles include connection and response time on the local machine. The test ran while the separate local rehearsal was active.

| Target requests/s | Requests | Actual requests/s | HTTP 200 | Errors | P50 ms | P95 ms | P99 ms | Max ms |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 1.11 | 10 | 0 | 39.40 | 105.48 | 105.48 | 105.48 |
| 5 | 50 | 5.08 | 50 | 0 | 30.65 | 53.59 | 131.16 | 131.16 |
| 10 | 100 | 10.07 | 100 | 0 | 29.79 | 47.09 | 68.57 | 87.24 |
| 15 | 150 | 15.06 | 150 | 0 | 27.54 | 54.37 | 69.95 | 102.84 |

**Total:** 310 requests, 310 HTTP 200, 0 unexpected errors (100% success), excluding the readiness request. P95 in the smallest stage equals its maximum because the sample contains only ten requests. Raw data: `preview-load.json`. Reproduction: run `preview_load.py` with Python when the local preview is healthy. The script has a fixed loopback URL and only performs GET requests.

## Live availability and security observations

Public URL: https://p01--eventguard-web--yj6px6vgv576.code.run/

| Endpoint / check | Actual outcome |
|---|---|
| HTTPS root | 200, 0.914 s |
| `/frontend-health` | 200, 0.652 s |
| `/eventguard-mode.js` | 200, 0.714 s |
| `/api/dashboard/summary` | 200 JSON, 0.730 s |
| `/api/events` | 200 JSON, 16 records, 0.834 s |
| `/api/metrics` | 200 JSON, 2 records, 0.764 s |
| `/api/alerts` | 200 JSON, 2 records, 0.650 s |
| `/api/dashboard/circuits` | 200 JSON, 0.666 s |
| `/api/auth/session` | 404, 0.692 s |
| `/api/lab` | 404, 0.581 s |
| `/api/_recruiter/events` | 404, 0.706 s |
| `/docs`, `/openapi.json` | 200 HTML containing the SPA root, no API schema returned |
| Plain HTTP | 301 redirect to HTTPS |
| HSTS | present: max-age=31536000; includeSubDomains |

The single root response did not include Content-Security-Policy, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Permissions-Policy or Cache-Control in the header check. This is a hardening review item, not evidence of a successful exploit. No active exploit or password guessing was attempted.

## Billing before testing

Northflank CLI reported December month-to-date metered usage total USD 0.00, 42.596 vCPU-hours, 101.921 GiB memory-hours, 553.663 GiB storage-hours and 229 build seconds. The invoice list returned zero entries. Core plan `nf-compute-20` and Web plan `nf-compute-10` both reported successful builds and completed deployments. These are observed metered amounts; they do not establish a guarantee against future or delayed billing. No cloud load test or build was initiated.

## Reproduction commands (PowerShell)

From the EventGuard repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend audit --omit=dev --json
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m scripts.verify_northflank_local --recruiter-lab --extended --openssl 'C:\Program Files\Git\usr\bin\openssl.exe' --output (Join-Path $env:TEMP 'eventguard-dec18-runtime-audit.json')
$env:EVENTGUARD_PLAYWRIGHT=Join-Path $env:TEMP 'eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_recruiter_lab_browser.mjs http://127.0.0.1:18080 http://127.0.0.1:18081
```

## Hosted Chrome and final cloud checks

The hosted browser test passed all 14 groups and 49 scenarios, direct Overview, desktop and mobile resizing, live calculation, virtual timing, dashboard synchronization, tab isolation and reload/reset. Hosted operator sign-in was not exercised with credentials during this audit. The public browser test asserted that application API requests were GET-only and did not call operator authentication or Lab endpoints.

Both service configurations report `disabledCI=true`, branch `main`, successful build state and completed deployment state. Core port 8000 is private, Web port 8080 is public and private operator port 8081 is not public. The current deployed source hashes were not independently extracted in this audit.

Final billing reading at 2026-12-18 12:32:39 UTC: USD 0.00 metered (same as before), 229 recorded build seconds (unchanged). No cloud service configuration was changed. This measurement does not rule out later billing adjustments.

## Production-architecture rehearsal at the actual cloud limits

**Result: PASS.** Ran `scripts.verify_northflank_local` with `--recruiter-lab --extended`. It created fresh synthetic test containers with PostgreSQL TLS enabled and an isolated database volume; no existing application database or cloud service was changed. The test used existing local cloud images; this audit did not rebuild Docker images.

| Workload / measure | Observed result |
|---|---|
| Concurrent visitors | 3 |
| Concurrent monitoring reads | 750 |
| Successful reads | 750 HTTP 200, 0 unexpected errors |
| Duration | 145.92 s |
| Average throughput | 5.14 requests/s |
| P95 latency | 297.62 ms |
| Maximum latency | 790.22 ms |
| Signed synthetic events while reads continued | 16, with 15 delivered and 1 expected terminal failure |
| Observed metric windows | 6 and 13 observed attempts; P95 latency values 2601 and 2109 ms; both anomaly classifications true |
| Public rate limit burst | 24 requests: 3 HTTP 200, 21 HTTP 429 |
| Rate limit recovery | Passed |
| Largest calculation response | 247 bytes |
| Maximum calculation request time | 37.78 ms |
| Public writes and anonymous operator access | Rejected |
| Spoofed proxy proof and public private-route access | Rejected |
| Authenticated private Lab | Passed using a temporary synthetic test operator |
| Public Lab isolation | Database and receiver state unchanged by public Lab calculations |
| PostgreSQL TLS | Verified encrypted connection |
| Wrong certificate hostname | Rejected |
| Untrusted CA | Rejected |
| Public alert persistence | Verified |
| Worker interruption and automatic Core restart | Passed (one restart) |
| Persisted events after worker restart | All 16 IDs remained |

The HTTP 429 responses in the intentional burst are expected security behavior. The single failed delivery was intentionally generated to exercise failure handling. Neither represents an unexpected load-test failure.

| Component | CPU allocation | RAM limit | Measured peak RAM | Used at peak | OOM kills |
|---|---:|---:|---:|---:|---:|
| Core (API + receiver + worker) | 0.2 vCPU | 512 MiB | 327.71 MiB | 64.0% | 0 |
| Web (Nginx + React) | 0.1 vCPU | 256 MiB | 7.97 MiB | 3.1% | 0 |
| PostgreSQL | 0.2 vCPU | 512 MiB | 108.04 MiB | 21.1% | 0 |

Core cold-start peak: 281.12 MiB. One resource sample during delivery showed Core CPU 10.30% (of a single logical CPU), Web 0.67%, PostgreSQL 1.97%. The cgroup counters at the end of the workload showed CPU throttling in Core on 1736 of 2900 scheduling periods (59.86%), Web 44 of 1096 and PostgreSQL 197 of 1994. The cold start was also throttled. This is an important capacity limitation even though this workload passed without memory exhaustion. CPU quota periods are not the proportion of wall time at saturation.

Raw evidence: `cloud-profile-runtime.json`. The rehearsal's generated test volume was retained by the existing script (`eventguard-nf-check-63362c42-data`). Temporary containers and network were cleaned up automatically. Existing application volumes were preserved.

## Overall assessment and follow-up

- 228 automated tests passed (205 backend, 23 frontend). The browser tests and both local load exercises passed.
- 1,060 monitoring reads across the two distinct load profiles returned HTTP 200; all 21 HTTP 429 responses from the separate deliberate limiter burst were expected.
- The constrained rehearsal passed the security boundaries, TLS checks, synthetic delivery, alert persistence, worker restart and isolation assertions. The deployed service passed a real recruiter workflow, HTTPS and private route denial checks.
- Review security response headers on the public gateway and the Starlette TestClient deprecation warning; code changes were outside this testing task.
- The free Core CPU quota is a bottleneck during startup and concurrent processing. This is evidence for monitoring queue latency and resource usage, rather than a recommendation to purchase resources. Short local tests provide no verified large-user or long-duration hosted capacity guarantee.
- Scope limitations: no sustained cloud stress, no unauthenticated attack attempts beyond bounded access-control checks, no full infrastructure penetration test, no OS/base-image CVE scan, and no private cloud operator credential login in this audit. The local synthetic operator authentication and public/private boundary tests passed.
- No commits, pushes, cloud builds or redeployments were initiated. The benchmark script and evidence are included alongside this report.
