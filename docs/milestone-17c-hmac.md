# Milestone 17C — HMAC webhook authentication

EventGuard intake accepts synthetic payment notifications over HTTP. Before this milestone, anyone able to reach intake could send JSON that looked like a successful payment. Intake now verifies a shared-key signature before FastAPI parses the JSON or obtains a database session.

## Where it fits

```text
Trusted sender → serializes payload once → signs timestamp + "." + raw bytes
              → POST /events or Docker POST /api/events
              → check exactly one of each auth header, validate time, compare HMAC
              → existing FastAPI JSON/schema validation
              → existing PostgreSQL insert or idempotency check → HTTP 202
              → existing worker, receiver, retries, metrics and anomaly scoring
```

The dashboard session cookie still protects dashboard reads and operator controls. The intake route uses the separate webhook key. The Testing Lab creates signatures on its authenticated backend and sends each test through intake. React receives the outcome and scoped counts. The code has no endpoint that will sign a caller-provided message.

## Signing contract

| Item | Wire value |
| --- | --- |
| `X-EventGuard-Timestamp` | Unix time in whole seconds as ASCII decimal digits |
| `X-EventGuard-Signature` | `v1=` followed by 64 lowercase hexadecimal digits |
| Message to sign | ASCII timestamp, one `.` byte, then the exact HTTP body bytes |
| Digest | HMAC-SHA256 using the 32-byte key decoded from the local 64-character hex file |
| Content type for JSON | `application/json` |

Use exactly one timestamp and one signature header. Repeated headers and comma-joined values are rejected. Raw bytes include spaces, newlines and UTF-8 encoding. A body can represent the same JSON object with different formatting, but the signature must be recalculated for the bytes actually sent. FastAPI validation and the existing JSON fingerprint then apply their own rules after authentication.

The default time check is inclusive. Assume the intake server says **12:00:00** and both examples use the same date:

- Signed at **11:55:00** (300 seconds old) can pass. **11:54:59** (301 seconds old) is rejected.
- Signed at **12:00:30** (30 seconds ahead) can pass. **12:00:31** is rejected.
- **Clock skew** means the sender's clock and the server's clock disagree. Keep both synchronized. Configure `EVENTGUARD_WEBHOOK_MAX_AGE` and `EVENTGUARD_WEBHOOK_FUTURE_TOLERANCE` in seconds when the deployment needs different allowances. The display timezone has no effect on Unix timestamps.

| Result | Meaning |
| --- | --- |
| **401** | Missing, ambiguous, malformed, stale, future beyond tolerance or incorrect authentication, or altered signed bytes |
| **422** | Signature accepted and the original FastAPI validation rejects the body |
| **409** | Signature accepted, valid envelope, but changed content under an existing source and event key |
| **202** | New event committed, or an authenticated duplicate resolves to the original ID |
| **503** | The key or timestamp policy is unavailable, or existing intake storage failure handling applies |

An authentication rejection occurs before a delivery attempt, so it contributes no attempt latency, failure rate, or Isolation Forest input. Track authentication rejections separately from delivery telemetry if adding security monitoring later.

## Native Windows startup

Run commands from the EventGuard repository. Keep the existing local PostgreSQL, dashboard operator configuration and Lab token. To create the webhook key once:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.setup_webhook
~~~

The default path is `.env.auth-local/webhook-signing-key`. Use `EVENTGUARD_WEBHOOK_KEY_FILE` to choose a private alternative path for both the sender and the backend. Start each service in its own PowerShell terminal:

~~~powershell
# API
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_LAB_TOKEN_FILE = (Resolve-Path '.env.auth-local/lab-token').Path
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers

# Receiver
$env:EVENTGUARD_DEMO_FAULTS = "1"
$env:EVENTGUARD_LAB_TOKEN_FILE = (Resolve-Path '.env.auth-local/lab-token').Path
.\.venv\Scripts\python.exe -m uvicorn receiver.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers

# Worker
.\.venv\Scripts\python.exe -m backend.worker.worker --database eventguard_dev --receiver-port 8001

# Dashboard
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
~~~

[Existing Testing Lab token setup and native commands](testing-lab.md).

## Docker startup and signed smoke check

Start Docker Desktop, then run from the project directory:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.setup_docker
$env:EVENTGUARD_TESTING_LAB = "1"
$env:EVENTGUARD_DEMO_FAULTS = "1"
docker compose up -d --build
docker compose ps -a
$key = 'hmac-demo-' + [guid]::NewGuid().ToString('N').Substring(0,12)
.\.venv\Scripts\python.exe -m source.payment --docker $key
~~~

The setup command creates a missing webhook key alongside the existing Docker secrets. It preserves the operator and database credentials and the other token files. Compose mounts the key only in the backend. The sender uses the host copy, while the browser never sees either copy. Use [the Docker dashboard](http://127.0.0.1:8080/) to observe the worker. Routine shutdown is `docker compose down`. Adding `-v` would remove the named database volume.

## Manual Python signing example

Run this example from the project root after starting native EventGuard. Save it as a local script without adding credentials to it. To use Docker, set `key_path = Path(".env.docker-local/webhook-signing-key")` and `endpoint = "http://127.0.0.1:8080/api/events"`.

~~~python
import hashlib
import hmac
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx

key_path = Path(".env.auth-local/webhook-signing-key")
endpoint = "http://127.0.0.1:8000/events"
event_key = "hmac-" + uuid4().hex
payment = {
    "source": "interview-demo",
    "event_key": event_key,
    "event_type": "payment.succeeded",
    "payload": {
        "order_id": "ORD-" + event_key,
        "amount": 1500,
        "currency": "INR",
        "status": "payment_success",
    },
}
key = bytes.fromhex(key_path.read_text(encoding="ascii").strip())
body = json.dumps(payment, separators=(",", ":")).encode("utf-8")
timestamp = str(int(time.time()))
message = timestamp.encode("ascii") + b"." + body
digest = hmac.new(key, message, hashlib.sha256).hexdigest()
response = httpx.post(
    endpoint,
    content=body,
    headers={
        "Content-Type": "application/json",
        "X-EventGuard-Timestamp": timestamp,
        "X-EventGuard-Signature": "v1=" + digest,
    },
    timeout=5,
    trust_env=False,
)
print(response.status_code, response.text)
~~~

`content=body` sends the signed bytes unchanged. If you use `json=payment` afterward, the HTTP client may serialize differently. Further submissions should reuse the event key and order ID when replaying a payment. A provider can generate a fresh timestamp and signature for that same payment when the old signature expires.

## Important code blocks

The signing and comparison functions in `source/webhook.py` share one protocol:

~~~python
def signature(key, timestamp, body):
    message = timestamp.encode("ascii") + b"." + body
    return "v1=" + hmac.new(key, message, hashlib.sha256).hexdigest()


def signature_matches(key, timestamp, body, supplied):
    return hmac.compare_digest(signature(key, timestamp, body), supplied)
~~~

`SignedWebhookRoute.get_route_handler()` wraps only intake. The wrapper checks singleton headers, format, key and freshness first. After it reads the raw body, the final handoff is:

~~~python
body = await request.body()
if not webhook.signature_matches(key, timestamp, body, supplied):
    raise authentication_error()
return await handle(request)
~~~

`request.body()` caches the bytes so FastAPI can later parse them through its normal handler. `compare_digest()` compares the expected and supplied strings without stopping on the first differing character, reducing timing information from the comparison itself. The dispatcher also returns one generic 401 detail for authentication failures. Tests prove that malformed JSON with missing or invalid authentication never runs the normal body parser or database dependency.

## Concepts and limits

- **Hashing** creates a fingerprint. Anyone can hash a body they modify. **HMAC** ties that fingerprint to a shared key. **Encryption** addresses confidentiality. The JSON is still readable on this loopback HTTP demo. HTTPS would protect traffic in transit in a networked deployment.
- **HMAC**, **freshness**, and **idempotency** solve different problems. A correct captured request can still authenticate within the time allowance. The stored source and event key protect repeated business processing. An expired request fails even if its HMAC matches. This design uses no nonce store and provides no exactly-once network guarantee.
- **Dashboard sign-in** authenticates an operator. **Webhook verification** authenticates possession of a provider key. An operator session does not authorize unsigned intake, and a signed webhook does not grant dashboard access.
- **A signature cannot prove a payment occurred.** Someone holding the key can sign a newly invented event, including any claimed source. A single key does not establish separate provider identities. Per-provider credentials and payment reconciliation are future improvements.
- **Key compromise** lets the holder sign new messages with fresh timestamps. Replace the compromised key in a coordinated switch with the provider, investigate accepted events and rotate or recreate the Docker backend mount if replacing the file by rename. There is one active key. Old signatures fail after the switch, and providers use the new key to re-sign known pending events. Keep both secret copies protected and avoid logging signature headers, which may be replayable during their freshness window.

## File map

| File | Role |
| --- | --- |
| `source/webhook.py` | Key lookup, wire formatting, timestamp policy, signing and digest comparison |
| `backend/app/webhook_auth.py` and `backend/app/events.py` | Route-scoped raw-body gate followed by existing validation and durable acceptance |
| `source/payment.py` | Local signed synthetic payment or exact JSON-file sender |
| `scripts/setup_webhook.py`, `scripts/setup_docker.py`, `compose.yaml`, ignore files | One-time private provisioning, environment settings and build/Git exclusions |
| `backend/app/lab_runner.py`, `lab_webhook.py`, `lab_settings.py`, `lab_scenarios.py`, and `frontend/src/data/lab.js` | Signed existing demonstrations and the nine HMAC subtests |
| `tests/test_webhook_auth.py` and existing intake fixtures | Request-ordering, format, timing, secure comparison, no-row and acceptance regression tests |
| `scripts/webhook_request.mjs` and the updated live runners | Signature generation in trusted local verification processes |

## Interview practice

1. **Why do we sign the exact bytes?** Otherwise the verifier could accept a reserialized message that differs from the transmitted bytes. Equivalent JSON is still allowed when its own byte representation was signed.
2. **Why do old signatures expire?** The signed timestamp bounds how long a captured valid request can be reused. The receiver separately deduplicates authenticated replays by event identity.
3. **How do we know a rejected request did not reach the database?** The malformed-body tests would fail if FastAPI reached JSON validation or invoked the database dependency. Candidate identities are also queried in PostgreSQL.
4. **What does HTTP 202 certify?** EventGuard durably accepted the envelope or found its authenticated duplicate. Successful delivery and proof of a real-world payment are separate facts.

Practice by signing a compact JSON body, appending one newline without re-signing, and comparing the two responses. Re-sign the newline variant to demonstrate why the stored identity can still deduplicate a change in formatting.

## Actual verification

### Backend, frontend, and native HTTP

- The complete backend suite passed **184 tests**, with one existing Starlette TestClient deprecation warning. The complete frontend suite passed **16 tests** and the production build passed.
- Native Uvicorn returned 401 for unsigned malformed JSON and 422 for the same malformed JSON with a valid signature. The isolated tests cover the protocol vector, constant-time comparison API, header ambiguity, exact bytes, timestamps and dependency ordering.
- Docker built both images. Git exclusions and an actual BuildKit context mount excluded signing keys and their backups. Only the backend container mounted the key. Existing operator and other secret files matched their pre-setup hashes.

### Docker Chrome and gateway

All **39 subtests across 13 groups** passed against actual Docker services. Three isolated Compose projects separated the timed telemetry runs. Chrome verified the existing Lab flows, dashboard authentication and the nine HMAC cases. The worker-crash case interrupted only the isolated worker after its receiver committed a receipt. The replacement recorded the abandoned attempt and delivered with one order and one receipt.

| Group | Passed |
| --- | ---: |
| receiver | 8/8 |
| idempotency | 2/2 |
| conflict | 1/1 |
| automatic | 3/3 |
| budget | 2/2 |
| retry after | 2/2 |
| rollback | 1/1 |
| concurrent | 1/1 |
| healthy | 1/1 |
| anomaly | 4/4 |
| webhook security | 9/9 |
| eligibility | 4/4 |
| durability | 1/1 |

The Docker gateway returned 401 for unsigned, incorrect, modified and duplicate-header requests, including malformed JSON without valid authentication. Correctly signed malformed JSON returned 422. The unauthenticated test identity left no event, attempt, order or receipt.

| Case | Intake HTTP | Events | Attempts | Orders | Receipts |
| --- | --- | ---: | ---: | ---: | ---: |
| valid | 202 | 1 | 1 | 1 | 1 |
| missing | 401 | 0 | 0 | 0 | 0 |
| invalid signature | 401 | 0 | 0 | 0 | 0 |
| tampered | 401 | 0 | 0 | 0 | 0 |
| expired | 401 | 0 | 0 | 0 | 0 |
| future | 401 | 0 | 0 | 0 | 0 |
| duplicate | 202, 202, 202 | 1 | 1 | 1 | 1 |
| invalid payload | 422 | 0 | 0 | 0 | 0 |
| conflict | 202, 409 | 1 | 1 | 1 | 1 |

[Raw gateway checks](milestone-17c-evidence/gateway-auth.json) · [Scoped SQL](milestone-17c-evidence/security-sql.json) · [Security Lab run and eligibility](milestone-17c-evidence/security/chrome-results.json) · [Existing Lab scenarios](milestone-17c-evidence/core/chrome-results.json) · [Anomaly windows](milestone-17c-evidence/anomalies/chrome-results.json) · [Worker crash recovery](milestone-17c-evidence/core/worker-recovery.json) · [Native HTTP check](milestone-17c-evidence/native-auth.json)

### Rollout and preservation

The first container smoke check found the Lab router registration missing from the candidate Milestone 17 baseline. The approved local baseline was corrected using only the existing two registration lines and the rebuilt container passed. The verification suite now checks that Testing Lab is mounted on the actual app.

The payment CLI returned 202 through the real Docker gateway. The rebuilt backend and frontend are live on port 8080. A read-only before/after comparison matched the 16 existing event IDs, 28 attempts, 14 orders, 14 receipts, migration revision, and historical anomaly alert. The receiver stayed in normal mode. Audit containers were stopped with volumes retained. [Owner rollout evidence](milestone-17c-evidence/owner-rollout.json).
