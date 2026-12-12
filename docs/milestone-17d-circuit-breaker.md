# Milestone 17D — Durable Circuit Breaker

## Why the worker needs it

The retry policy answers when one payment may try again. The circuit breaker decides whether the worker may send anything to that destination. For example, three completed HTTP 503 failures open the default circuit for 30 seconds. While the receiver is unavailable, signed webhook requests can still be accepted and stored. When the wait expires, one real eligible payment tests recovery.

- **Retries** preserve each event's backoff, jitter, Retry-After restriction, and finite attempt budget.
- **Rate limiting** caps requests over time. The circuit opens in response to observed failures.
- **Isolation Forest** scores completed observations. The breaker uses a fixed failure rule. A paused destination can produce an empty or sparse window, which provides insufficient evidence for an ML score.
- Request authentication and receiver idempotency still apply. An already-admitted request may arrive during an outage, and an ambiguous timeout may happen after the receiver commits.

```mermaid
stateDiagram-v2
    [*] --> CLOSED
    CLOSED --> OPEN: third qualifying failure
    OPEN --> OPEN: cooling down or no eligible payment
    OPEN --> HALF_OPEN: one eligible payment claims the probe
    HALF_OPEN --> CLOSED: verified delivery succeeds
    HALF_OPEN --> OPEN: qualifying failure or abandoned probe
    HALF_OPEN --> HALF_OPEN: neutral outcome releases probe and starts cooldown
```

### What changes the streak

| Outcome | Closed circuit | Active recovery probe |
| --- | --- | --- |
| Valid HTTP 200 order confirmation | Reset to zero | Close and reset to zero |
| HTTP 502, 503, 504, connection error, or delivery timeout | Increment, open at threshold | Increment, reopen for a new cooldown |
| HTTP 400, 409, 422, 429, or 500, unexpected confirmation, other neutral outcome | Keep the previous count | Release the reservation and wait a full cooldown for another probe |
| Worker loses its lease | Preserve the count | Record an abandoned attempt and reopen without adding a failure |

HTTP 500 can be caused by the particular data sent. EventGuard keeps it neutral for the destination even when the existing `--retry-http-500` flag allows an individual event to retry. HTTP 429 indicates that the receiver is throttling requests, and the existing Retry-After handler applies any valid wait. Other circuit breaker designs may treat either status as a destination failure based on their receiver contract. A lost lease gives us no observed HTTP result.

## Database and source walkthrough

Alembic revision `0008_destination_circuits` follows `0007_manual_retry`. The upgrade assigns the existing `order-confirmation` destination to prior events. It preserves prior timestamps, payloads, receipts, and attempt history. The public webhook contract supplies no destination field. The shipped application routes to one configured local receiver.

| Storage | What it contains |
| --- | --- |
| `destination_circuits` | `destination_id` primary key, `state`, `failure_count`, `generation`, `opened_at`, `next_probe_at`, `transitioned_at`, `probe_token`, and `probe_until`. |
| `events.destination_id` | Internal logical destination used by the worker. The queue index also includes state and next attempt time. |
| `delivery_attempts.circuit_generation` and `is_circuit_probe` | Show which circuit generation admitted the attempt and whether it owned a recovery probe. Historical attempts have no generation. Existing attempt `destination` still identifies the metrics route. |

1. [`eligible_events`](../backend/worker/queue.py) tests the original status, schedule, Retry-After and budget. `claim_due_event` locks the circuit row first, checks whether it admits a claim, then locks a due event. If there is nothing due, the circuit waits without reserving a probe.
2. [`reserve_probe`](../backend/worker/circuit.py) uses the event's lease token and expiry. The circuit and event claims commit with the attempt before any HTTP. Workers sharing the same destination row cannot reserve a second probe. Different destination IDs have independent rows in the integration tests.
3. [`finish_claim`](../backend/worker/queue.py) checks the lease, then writes the ordinary attempt and updates the circuit in the same transaction. The generation prevents a response admitted before a transition from changing a newer circuit. A still-valid old event lease can save the event's own result.
4. [`recover_expired_lease`](../backend/worker/queue.py) takes the same lock order, marks the attempt abandoned, and reopens an abandoned probe with a new cooldown. PostgreSQL retains the state across processes. The existing 10-second HTTP deadline remains below the 30-second event lease. The delivery CLI reads the saved confirmation for a delivered event without issuing a second POST.
5. [`list_circuits` and `event_wait_reason`](../backend/app/monitoring.py) expose the state from PostgreSQL to the authenticated dashboard. The counter reports otherwise due events currently held by the gate. The detail drawer shows the event's own Retry-After or backoff first, then circuit waiting or pickup. Ready-for-probe means the next eligible event can compete.
6. [`circuit_demo`](../backend/app/lab_circuit.py) submits signed synthetic requests and reads actual attempts, receipts and state. The destination-wide fault uses the private Lab endpoint and expires unless its owner renews it. A browser cannot manage worker processes or reset a circuit. Lab run orchestration is held in backend memory, so a backend restart can interrupt a run while accepted events and circuit state remain durable.

A manual retry reserves a slot under the event lock. If the circuit is still open, there is no HTTP attempt until both the event schedule and the circuit permit one. Six automatic attempts and two eligible manual reservations remain the limits. Recovery never resets a budget. A deferral creates no attempt or simulated observation. The existing metric definitions, frozen model, and calibrated threshold remain in use.

## Windows startup

From the repository root in PowerShell, prepare the existing credentials and sign with the 17C setup described in [HMAC startup](milestone-17c-hmac.md). The migration is additive. Apply it before starting this worker. Use matching settings in the API and worker terminals if overriding defaults.

```powershell
$env:EVENTGUARD_DB = 'eventguard_dev'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.setup_webhook
```

In separate PowerShell terminals from the repo root:

```powershell
# API and optional local Lab
$env:EVENTGUARD_TESTING_LAB = '1'
$env:EVENTGUARD_LAB_TOKEN_FILE = (Resolve-Path '.env.auth-local/lab-token').Path
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers

# Receiver
$env:EVENTGUARD_DEMO_FAULTS = '1'
$env:EVENTGUARD_LAB_TOKEN_FILE = (Resolve-Path '.env.auth-local/lab-token').Path
.\.venv\Scripts\python.exe -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers

# Worker
.\.venv\Scripts\python.exe -m backend.worker.worker --database eventguard_dev --receiver-port 8001

# Dashboard
npm --prefix frontend run dev
```

## Docker startup

```powershell
# Use the original project namespace and existing private files
.\.venv\Scripts\python.exe -m scripts.setup_docker
$env:EVENTGUARD_TESTING_LAB = '1'
$env:EVENTGUARD_DEMO_FAULTS = '1'
$env:EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD = '3'
$env:EVENTGUARD_CIRCUIT_COOLDOWN_SECONDS = '30'
docker compose -p eventguard-local up -d --build --wait
docker compose -p eventguard-local ps -a
$key = 'circuit-demo-' + [guid]::NewGuid().ToString('N')
.\.venv\Scripts\python.exe -m source.payment --docker $key
```

Use [http://127.0.0.1:8080](http://127.0.0.1:8080) for Docker or port 5173 for native Vite. The Lab and receiver demo flags default to disabled. Demo outage commands should use an isolated project with a unique loopback port and its own volume.

## Standalone lesson

Run this file independently of EventGuard. The input seconds stand in for a clock so the result is reproducible. In the worker, PostgreSQL supplies timezone-aware timestamps, locking and durable state.

```python
class Circuit:
    def __init__(self, threshold=3, cooldown=30):
        self.threshold = threshold
        self.cooldown = cooldown
        self.state = "CLOSED"
        self.failures = 0
        self.ready_at = 0
        self.probe_reserved = False

    def allow(self, now):
        if self.state == "CLOSED":
            return True
        if self.probe_reserved or now < self.ready_at:
            return False
        self.state = "HALF_OPEN"
        self.probe_reserved = True
        return True

    def finish(self, now, outcome):
        if self.state == "CLOSED":
            if outcome == "success":
                self.failures = 0
            elif outcome == "failure":
                self.failures += 1
                if self.failures >= self.threshold:
                    self.state = "OPEN"
                    self.ready_at = now + self.cooldown
            return
        if not self.probe_reserved:
            return
        self.probe_reserved = False
        if outcome == "success":
            self.state = "CLOSED"
            self.failures = 0
        else:
            if outcome == "failure":
                self.state = "OPEN"
                self.failures += 1
            self.ready_at = now + self.cooldown


circuit = Circuit()
for now in (0, 1, 2):
    assert circuit.allow(now)
    circuit.finish(now, "failure")
assert circuit.state == "OPEN"
assert not circuit.allow(31)
assert circuit.allow(32)
assert not circuit.allow(32)
circuit.finish(32, "neutral")
assert not circuit.allow(61)
assert circuit.allow(62)
circuit.finish(62, "success")
assert circuit.state == "CLOSED"
print("Three states and one neutral probe verified.")
```

## Read-only SQL for pgAdmin

```sql
SELECT destination_id, state, failure_count, generation, opened_at,
       next_probe_at, transitioned_at, probe_until
FROM destination_circuits;

SELECT e.source, e.event_key, e.status, e.attempt_count, e.manual_retry_count,
       e.next_attempt_at, e.retry_not_before, a.attempt_no, a.is_circuit_probe,
       a.circuit_generation, a.scheduled_at, a.started_at, a.finished_at,
       a.http_status, a.outcome, a.error_type
FROM events e
LEFT JOIN delivery_attempts a ON a.event_id = e.id
WHERE e.source = 'replace-with-your-lab-source'
ORDER BY e.event_key, a.attempt_no;

SELECT source, event_key, count(*) AS order_count
FROM receiver.orders
WHERE source = 'replace-with-your-lab-source'
GROUP BY source, event_key;
```

## Interview practice

- **Why persist it?** A freshly restarted worker still needs to observe the cooldown and any active probe. Two workers must coordinate on the same row.
- **Why do we use the generation and event lease?** The lease proves ownership of a specific attempt. The generation identifies the version of the shared circuit at the time that attempt was admitted.
- **Why can recovery be slower?** The receiver can return before the cooldown expires. Waiting deliberately trades some delivery latency for fewer requests during the outage.
- **Practice.** In the standalone example change the threshold to two, add a successful delivery between failures, and assert that a neutral probe renews the cooldown without adding a failure.

## Reproduce the verification

Run `pytest` against the dedicated native test database before testing the application at port 8080:

```powershell
$env:EVENTGUARD_DB = 'eventguard_test'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

For Chrome, the verifier uses the Playwright installation described in the [Docker guide](milestone-17.md), an isolated login JSON and an isolated secret directory, and writes JSON plus screenshots. The examples below are for independent test stacks. Create a separate shell for each profile.

```powershell
$env:EVENTGUARD_DOCKER_SECRETS_DIR = '.env.circuit-verification'
.\.venv\Scripts\python.exe -m scripts.setup_docker --generate
$env:EVENTGUARD_LOGIN_FILE = '.env.circuit-verification/local-login.json'
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
$env:EVENTGUARD_TESTING_LAB = '1'
$env:EVENTGUARD_DEMO_FAULTS = '1'
$env:EVENTGUARD_WEB_PORT = '8094'
$env:EVENTGUARD_DASHBOARD_URL = 'http://127.0.0.1:8094/'
$env:EVENTGUARD_ISOLATED_DOCKER_PROJECT = 'eventguard-circuit-default'
$env:EVENTGUARD_LAB_EVIDENCE = 'docs/milestone-17d-evidence/default-local'
$env:EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD = '3'
$env:EVENTGUARD_CIRCUIT_COOLDOWN_SECONDS = '30'
$env:EVENTGUARD_LAB_GROUPS = 'circuit'
$env:EVENTGUARD_LAB_SKIP_LAYOUT = '1'
docker compose -p $env:EVENTGUARD_ISOLATED_DOCKER_PROJECT up -d --build --scale worker=2 --wait
node scripts/verify_testing_lab.mjs
docker compose -p $env:EVENTGUARD_ISOLATED_DOCKER_PROJECT stop
```

For the legacy profile, use a fresh project such as `eventguard-circuit-legacy` with port 8095 and a separate evidence folder. Set `EVENTGUARD_CIRCUIT_FAILURE_THRESHOLD=100` in the isolated shell and `EVENTGUARD_LAB_GROUPS=receiver,idempotency,conflict,automatic,budget,retry_after,rollback,concurrent,healthy,durability,webhook_security`. Run anomaly and eligibility in a separate isolated project to avoid overlapping metric windows. The higher threshold was used only for the original groups. Use a fresh default profile for group 14.

The two-arm comparison used a Git archive of `805b0c0` in a temporary directory and separate Docker image tags. The post-migration arm uses this working tree. Start the two projects with separate ports and volumes, then run:

```powershell
.\.venv\Scripts\python.exe -m scripts.compare_circuit eventguard-circuit-compare-baseline $baselineDir 8097 docs/milestone-17d-evidence/comparison-baseline.json
.\.venv\Scripts\python.exe -m scripts.compare_circuit eventguard-circuit-compare-gated (Get-Location).Path 8098 docs/milestone-17d-evidence/comparison-gated.json --gated
```

Both arms warmed a receiver connection, stopped the receiver, accepted eight unique payments during a 12-second interruption, then restarted the receiver and waited for terminal outcomes. A sample roughly ten seconds after interruption recorded the currently deferred rows. The comparison includes connection failures where the process could send no HTTP response. Request bodies, attempt timestamps and their accounting are in the raw evidence. This single matched run measures local behavior.

| Measurement | 17C baseline | 17D default breaker |
| --- | ---: | ---: |
| Accepted events | 8 | 8 |
| Actual delivery attempts | 40 | 11 |
| Failed attempts | 32 | 3 |
| Circuit-deferred events at the sample | 0 | 8 |
| Delivered after recovery | 8 | 8 |
| Failed or exhausted events | 0 | 0 |
| First success after receiver restart was requested | 5.75 s | 19.95 s |
| Last success after receiver restart was requested | 9.03 s | 20.36 s |
| First acceptance to last success | 21.02 s | 32.31 s |
| Orders / receipts | 8 / 8 | 8 / 8 |
| Duplicate orders / receipts | 0 / 0 | 0 / 0 |

The breaker cut attempts from 40 to 11 and failures from 32 to three while adding 11.29 seconds to batch completion. A fixed cooldown can keep healthy work waiting after the receiver comes back. These numbers reflect this workload, local process startup, jitter and poll timing. See the [baseline rows](milestone-17d-evidence/comparison-baseline.json) and [gated rows](milestone-17d-evidence/comparison-gated.json).

## Actual verification

The complete backend suite passed **199 tests** with one existing Starlette TestClient deprecation warning. The frontend passed **16 tests** and the Vite production build. Both Docker images built successfully on Engine 29.10.1. Native PostgreSQL upgraded to `0008_destination_circuits` with no Alembic drift. The development snapshot matched **10,159** pre-existing row IDs. Native integration tests used real PostgreSQL transactions, loopback receiver sockets and a fresh worker subprocess. The unchanged worker model loaded as `if-v2-d98e52d236ac428c`.

### Chrome Testing Lab

| Group | Profile | Passed |
| --- | --- | ---: |
| Receiver | Isolated threshold 100 | 8/8 |
| Idempotency | Isolated threshold 100 | 2/2 |
| Conflicting intake | Isolated threshold 100 | 1/1 |
| Automatic retries | Isolated threshold 100 | 3/3 |
| Attempt budget | Isolated threshold 100 | 2/2 |
| Retry-After | Isolated threshold 100 | 2/2 |
| Atomic rollback | Isolated threshold 100 | 1/1 |
| Anomaly scenarios | Isolated threshold 100 | 4/4 |
| Worker durability | Isolated threshold 100 | 1/1 |
| Concurrent manual retry | Isolated threshold 100 | 1/1 |
| Healthy delivery while another payment waits | Isolated threshold 100 | 1/1 |
| Metric window eligibility | Isolated threshold 100 | 4/4 |
| HMAC webhook security | Isolated threshold 100 | 9/9 |
| Circuit Breaker | Default threshold 3 | 10/10 |

The breaker was enabled in both profiles. PostgreSQL independently corroborated the ten default cases. Two Docker worker processes competed during the slow successful probe and admitted one probe. In the separate crash case, workers were restarted while OPEN and abruptly stopped after the probe's receipt committed. The replacement recovered the expired lease, recorded ABANDONED and observed a new cooldown before resuming. Every accepted payment that delivered retained one order and one receipt. Tests also let a pre-transition request finish successfully under its valid event lease or return a stale failure while the probe held its reservation. Neither result changed a newer circuit.

The default budget test stored six automatic and two manual HTTP 503 attempts. The ninth reservation returned 409. Attempts four through eight were probes with pauses of **30.60–30.88 seconds**. The original backoff timestamps remained within the approved intervals. Repeated neutral HTTP 400 probes each kept the failure count and started a new cooldown. A later eligible HTTP 200 closed the circuit. The Retry-After trial preserved the receiver hold, and the PostgreSQL test exercised a hold that outlasted the circuit's cooldown.

Chrome verified the real Overview card, drawer wait reason and return to CLOSED. The API returned the same OPEN state, generation and next probe time after a backend restart, while the volatile Lab record returned 404. The payment still delivered.

The early full suite showed shared breaker state between older tests. The test fixture now isolates only the breaker table per test, including the actual subprocess restart case. The first neutral and Retry-After Chrome runs executed correctly but failed one evidence assertion that also counted their preliminary 400/422 or 429 attempts. The corrected assertion scopes the three 503s to their own cohort. Fresh Docker reruns passed both cases. The raw original and corrected logs are retained.

- [Original 31 cases](milestone-17d-evidence/legacy/chrome-results.json) · [Eight anomaly and eligibility cases](milestone-17d-evidence/telemetry/chrome-results.json)
- [Default Circuit Breaker run, including initial assertion failures](milestone-17d-evidence/default/chrome-results.json) · [Corrected reruns](milestone-17d-evidence/default-recheck/chrome-results.json) · [Independent PostgreSQL evidence](milestone-17d-evidence/circuit-sql.json)
- [Overview during OPEN](milestone-17d-evidence/dashboard/overview-open.png) · [Waiting event drawer](milestone-17d-evidence/dashboard/drawer-waiting.png) · [Backend restart evidence](milestone-17d-evidence/dashboard/dashboard.json)
- [Native migration identity comparison](milestone-17d-evidence/native-migration.json)

### Rollout

The original application at port 8080 uses threshold three and 30 seconds. The additive upgrade kept the original PostgreSQL mount and historical event, attempt, order, receipt, metric, score and alert identities. The bytes of existing credentials matched before and after. Docker returned 401 for unsigned malformed JSON and 422 for correctly signed malformed JSON. Anonymous circuit access returned 401. BuildKit and Git checks excluded the private settings and backup files. The receiver was confirmed normal and the isolated audit stacks were stopped with volumes retained. [Rollout evidence](milestone-17d-evidence/owner-rollout.json).
